"""Build the static site into _site/.

    python build.py                  all texts
    python build.py fyrtoeiet ...    only these texts, for a quick look

Reads site.toml (the pages) and local.toml (where the sources are).
opm turns the TEI files into HTML; this script adds the pages around them.
The source folders are only read, never written to.
"""

import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from string import Template
from urllib.parse import quote, unquote

import texts as tei
import weekly
from ebook import write_epub

HERE = Path(__file__).parent
WORK, SITE = HERE / ".build", HERE / "_site"
WRITTEN = {".html", ".css", ".svg", ".webp", ".json", ".epub", ".pdf", ".js", ".txt", ".xml", ""}
# The edition's own rules (sv.odd) are laid on top of works.odd from andersen-data,
# which extends the teipublisher.odd that comes with opm. Both data sets share that base.
ODD_FILES = {"odd": ("sv.odd", "sv-custom.css"), "manuscripts_odd": ("works.odd",)}
# The only rule the edition needs that neither of them has
ADDRESS = '<elementSpec ident="address" mode="add"><model behaviour="block"/></elementSpec>\n</schemaSpec>'
OLD_BASE, NEW_BASE = 'source="teipublisher.odd"', 'source="works.odd"'
SLOW_LOOKUP = "$get(.)/ancestor::TEI//table[@rend='textcomments']//row[@xml:id=$n]"
CORRECTED = "following-sibling::rdg ||"
NOTE_CELL = "/cell[@type='data-definition']\"/>"
# Paper cuts by Andersen, shown beside works that have no picture of their own (from the old site)
PAPERCUTS = sorted(p.name for p in (HERE / "assets/papercuts").glob("*.svg"))
LONG = 24_000  # works with more words than this get one page per chapter

VERSIONS = {
    "da": {"originalDanish": "Originalsprog", "modernDanish": "Moderne dansk", "britishEnglish": "English"},
    "en": {"originalDanish": "Danish original", "modernDanish": "Modern Danish", "britishEnglish": "English"},
}
GENRES = {  # the taxonomy in the TEI headers
    "tale": ("Eventyr og historier", "Fairy tales and stories"),
    "novel": ("Romaner", "Novels"),
    "travelAccount": ("Rejseberetninger", "Travel accounts"),
    "autobiography": ("Selvbiografier", "Autobiographies"),
    "poem": ("Digte", "Poems"),
    "play": ("Skuespil", "Plays"),
    "mix": ("Blandinger", "Genre mixes"),
}
THEMES = {  # the keywords in the TEI headers, and older names found in some files and links
    "barnelogik": ("Barnelogik", "Childhood", "childhood"),
    "fortiden": ("Fortiden", "History", "history"),
    "humor": ("Humor", "Humour", "humour"),
    "kaerlighed": ("Kærlighed", "Love", "love"),
    "kunst": ("Kunst", "Art", "art kunsten"),
    "livsforloeb": ("Livsforløb", "Life stories", "life-stories livsforløb livsforlob"),
    "natur": ("Natur", "Nature", "nature"),
    "remser": ("Remser", "Rhymes", "rhymes"),
    "samfundsforhold": ("Samfundsforhold", "Society", "society"),
    "steder": ("Steder", "Places", "places"),
    "teknik": ("Teknik", "Technology", "technology teknik-og-fremskridt"),
    "tingseventyr": ("Tingseventyr", "It-narratives", "it-narratives"),
    "tro": ("Tro", "Faith", "faith"),
    "trylleeventyr": ("Trylleeventyr", "Magic", "magic"),
    "uhygge": ("Uhygge", "Spooky", "spooky"),
}
WORDS = {
    "da": {"minutes": "min. læsning", "contents": "Indhold", "cite": "Henvis til værket", "licence": "Tekstens licens",
           "epub": "Hent som e-bog (EPUB)", "pdf": "Hent som PDF", "versions": "Vælg sprog", "previous": "Forrige", "next": "Næste",
           "chapters": "Kapitler", "image": "Illustration til", "works": "værker",
           "search": "Søg i titler og eventyrenes første linjer", "genre": "Genre", "all_genres": "Alle genrer",
           "theme": "Tema (kun eventyr)", "all_themes": "Alle temaer", "sort": "Sortér efter", "by_title": "Titel",
           "by_year": "År", "by_popularity": "Popularitet", "reset": "Nulstil",
           "view": "Visning", "grid": "Kort", "list": "Liste",
           "some": "Viser %1 af %2 værker", "none": "Ingen værker passer til dit valg"},
    "en": {"minutes": "min. read", "contents": "Contents", "cite": "Cite this work", "licence": "Licence of the text",
           "epub": "Download as e-book (EPUB)", "pdf": "Download as PDF", "versions": "Choose language", "previous": "Previous", "next": "Next",
           "chapters": "Chapters", "image": "Illustration for", "works": "works",
           "search": "Search in titles and first lines", "genre": "Genre", "all_genres": "All genres",
           "theme": "Theme", "all_themes": "All themes", "sort": "Sort by", "by_title": "Title",
           "by_year": "Year", "by_popularity": "Popularity", "reset": "Reset",
           "view": "View", "grid": "Cards", "list": "List",
           "some": "Showing %1 of %2 tales", "none": "No tales match your choice"},
}
# Old links such as /vaerker/o-t/#div0055 go on to the chapter that has the anchor
FORWARD = """<script>
(function () {
  var pages = %s, ids = %s, paragraphs = %s, old = %s;
  function go() {
    var id = decodeURIComponent(location.hash.slice(1));
    if (!(id in ids)) id = old[id] || id.split("#").pop();
    var n = /^p_(\\d+)$/.exec(id), page = ids[id];
    if (n) paragraphs.forEach(function (run) { if (run[0] <= +n[1]) page = run[1]; });
    if (page !== undefined) location.replace(pages[page] + "/#" + encodeURIComponent(id));
  }
  addEventListener("hashchange", go);
  go();
})();
</script>"""

# Sections of the old site had other names. Most end in the present one: #digte-1830/#moderen-med-barnet
RENAMED = """<script>
(function () {
  var old = %s;
  function go() {
    var id = decodeURIComponent(location.hash.slice(1));
    if (!id || document.getElementById(id)) return;
    id = old[id] || id.split("#").pop();
    if (document.getElementById(id)) location.replace("#" + encodeURIComponent(id));
  }
  addEventListener("hashchange", go);
  go();
})();
</script>"""

esc = html.escape


def script_data(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def language(text):
    return "en" if text["kind"] == "britishEnglish" else "da"


def load(name):
    path = HERE / name
    if not path.exists():
        sys.exit(f"{name} is missing. Copy local.example.toml and fill it in.")
    return tomllib.loads(path.read_text(encoding="utf-8"))


def alphabetical(text):
    """Danish order: æ, ø and å come last, and aa counts as å."""
    title = re.sub(r"[^\w ]", "", text["title"].lower()).strip().replace("aa", "å")
    return title.translate({ord("æ"): "{", ord("ä"): "{", ord("ø"): "|", ord("ö"): "|", ord("å"): "}"})


def add_other_titles(texts, also_known_as):
    """Give Danish texts the other titles of their work: modern spelling and later titles.

    other_titles is for searching and holds both. shown_titles is what the pages
    display: only later titles. Modern spelling is never shown, only searched."""
    if unknown := set(also_known_as) - set(texts):
        sys.exit(f"also_known_as in site.toml names unknown texts: {', '.join(unknown)}")

    def plain(title):
        return re.sub(r"-\d{4}$|[^\w ]", "", title.lower())

    for text in texts.values():
        text["other_titles"] = []
        text["shown_titles"] = []
        if text["kind"] != "britishEnglish":
            original, modern = (text["versions"].get(k) for k in ("originalDanish", "modernDanish"))
            later = also_known_as.get(original, "")
            titles = [texts[s]["title"] for s in (original, modern) if s] + [later]
            for title in titles:
                if title and plain(title) not in map(plain, [text["title"], *text["other_titles"]]):
                    text["other_titles"].append(title)
                    if title == later:
                        text["shown_titles"].append(title)


def add_themes(texts):
    """Use one name for each theme. A text without themes gets those of its other versions."""
    names = {n: theme for theme, (*_, others) in THEMES.items() for n in (theme, *others.split())}
    found = {slug: sorted({names.get(t.replace(" ", "-"), "") for t in text["themes"]}) for slug, text in texts.items()}
    if unknown := [slug for slug, themes in found.items() if "" in themes]:
        sys.exit(f"Unknown theme in {', '.join(unknown)}. Add it to THEMES in build.py.")
    for slug, text in texts.items():
        text["themes"] = found[slug] or next((found[s] for s in text["versions"].values() if found[s]), [])


def shorten(texts, short):
    """Give texts with long file names their short web address. Returns the texts by address."""
    if unknown := set(short) - set(texts):
        sys.exit(f"short_addresses in site.toml names unknown texts: {', '.join(unknown)}")
    out = {}
    for name, text in texts.items():
        slug = short.get(name, name)
        if len(slug) > 60 or not re.fullmatch(r"[\w-]+", slug):
            sys.exit(f"{name} needs an address of at most 60 characters under short_addresses in site.toml")
        if slug.lower() in map(str.lower, set(texts) - {name}) or slug in out:
            sys.exit(f"Two texts have the address {slug}")
        out[slug] = text | {"file": name, "slug": slug, "versions": {k: short.get(s, s) for k, s in text["versions"].items()}}
    return out


# --- Images -----------------------------------------------------------------

class Images:
    """Finds images in folders and zip files and writes resized WebP copies."""

    def __init__(self, sources):
        self.sources = [Path(s) for s in sources]
        self.zips = {}
        for s in self.sources:
            if s.suffix == ".zip":
                z = zipfile.ZipFile(s)
                self.zips[s] = z, {n.rsplit("/", 1)[-1]: n for n in z.namelist()}
        self.done, self.missing = {}, set()
        for d in (WORK / "images", SITE / "billeder"):
            d.mkdir(parents=True, exist_ok=True)

    def read(self, name):
        if "." not in name:
            name += ".jpg"
        for s in self.sources:
            if s in self.zips:
                z, names = self.zips[s]
                if name in names:
                    return z.read(names[name])
            elif (s / name).is_file():
                return (s / name).read_bytes()

    # Each size is made twice: for ordinary screens and for sharp ones (srcset 2x). Never enlarged.
    SIZES = {"thumb": (("-mini", "400x300^>"), ("-mini-2x", "800x600^>")),
             True: (("-lille", "480x480>"), ("-lille-2x", "960x960>")),
             False: (("", "1120x1400>"), ("-2x", "2240x2800>"))}

    def convert(self, data, size):
        """The image in one size, as WebP: (file in .build, width, height). Kept between builds."""
        kept = WORK / "images" / f"{hashlib.sha1(data + size.encode()).hexdigest()}.webp"
        if not kept.exists():
            part = kept.with_suffix(".part.webp")
            subprocess.run(["magick", "-", "-auto-orient", "-resize", size, "-strip", "-quality", "80", str(part)],
                           input=data, capture_output=True, check=True)
            part.replace(kept)
        w, h = subprocess.run(["magick", "identify", "-format", "%w %h", str(kept)],
                              capture_output=True, check=True).stdout.split()
        return kept, int(w), int(h)

    def tag(self, name, root, alt="", lazy=True, small=False, thumb=False):
        """Return an <img> for the image, or None if no source has it."""
        small = "thumb" if thumb else small
        if (name, small) not in self.done:
            data = self.read(name)
            if data is None:
                self.missing.add(name)
                return None
            made = []
            for suffix, size in self.SIZES[small]:
                kept, w, h = self.convert(data, size)
                if made and (w, h) == made[0][1:]:
                    break  # the original is too small for a sharper copy
                out = f"billeder/{Path(name).stem}{suffix}.webp"
                shutil.copyfile(kept, SITE / out)
                made.append((out, w, h))
            self.done[name, small] = made
        (out, w, h), *sharp = self.done[name, small]
        srcset = f' srcset="{root}{out} 1x, {root}{sharp[0][0]} 2x"' if sharp else ""
        loading = ' loading="lazy"' if lazy else ""
        return f'<img src="{root}{out}"{srcset} alt="{esc(alt)}" width="{w}" height="{h}"{loading}>'


# --- The site ---------------------------------------------------------------

class Site:
    def __init__(self, config, texts, rendered, images):
        self.config, self.texts, self.images = config, texts, images
        sections = json.loads((HERE / "old_sections.json").read_text(encoding="utf-8"))
        self.old_sections = {slug: {old: new for old, new in names.items() if old.split("#")[-1] != new}
                             for slug, names in sections.items()}
        self.pages = config["pages"]
        self.layout = {lang: Template((HERE / "templates" / name).read_text(encoding="utf-8"))
                       for lang, name in (("da", "page.html"), ("en", "page.en.html"))}
        # Address of each chapter, and which chapter holds which anchor
        self.chapters, self.anchors = {}, {}
        for slug, pages in rendered.items():
            if len(pages) > 1:
                names = [re.sub(r"[^\w-]", "", p[0]) for p in pages]
                found = {}
                for i, p in enumerate(pages):
                    found[p[0]] = i
                for i, p in enumerate(pages):
                    for a in re.findall(r'\bid="([^"]+)"', p[3]):
                        found.setdefault(html.unescape(a), i)
                self.chapters[slug], self.anchors[slug] = names, found
        self.addresses = []
        self.built = {"/", "/vaerker/", "/alle-vaerker/", "/artikler/", "/en/", "/en/works/", "/en/all-works/", "/en/articles/"}
        self.built |= {f"/{p['slug']}/" for p in self.pages} | {f"/vaerker/{s}/" for s in texts}

    def write(self, path, title, description, body, lang="da"):
        """Write one page. In body, {root} stands for the way back to the front page."""
        test, file = self.config["test"], SITE / path / "index.html"
        address = self.config["live"] + (f"/{path}/" if path else "/")
        root = "../" * len([p for p in path.split("/") if p])
        if path == "404.html":  # shown at any address, so its links cannot be relative
            root, file, address = self.config["test_path"] if test else "/", SITE / path, None
        else:
            self.addresses.append(address)
        file.parent.mkdir(parents=True, exist_ok=True)
        canonical = f'<link rel="canonical" href="{address}">\n' if address else ""
        page = self.layout[lang].substitute(
            title=esc(title), description=esc(description), main=body.replace("{root}", root or "./"), root=root or "./",
            head='<meta name="robots" content="noindex">\n' if test or not address else canonical,
            notice=f'<p class="notice">{self.config["notice"][lang]}</p>\n' if test else "",
        )
        file.write_text(page, encoding="utf-8", newline="\n")

    def redirect(self, path, target):
        """A page that only sends the reader on to another address on the site, and to the same place in it."""
        url = "../" * len(path.split("/")) + target
        place = "" if "#" in target else " + location.hash"
        head = f'<link rel="canonical" href="{self.config["live"]}/{target.partition("#")[0]}">'
        if self.config["test"]:
            head = '<meta name="robots" content="noindex">'
        (SITE / path).mkdir(parents=True, exist_ok=True)
        (SITE / path / "index.html").write_text(
            f'<!DOCTYPE html>\n<meta charset="utf-8">\n<title>hcandersen.dk</title>\n{head}\n'
            f'<script>location.replace("{url}"{place})</script>\n'
            f'<noscript><meta http-equiv="refresh" content="0; url={url}"></noscript>\n<a href="{url}">hcandersen.dk/{target}</a>\n',
            encoding="utf-8", newline="\n")

    def content(self, name):
        """An editorial fragment with its links and images resolved."""
        body = (HERE / "content" / f"{name}.html").read_text(encoding="utf-8")

        def link(m):
            path, rest = m[1], m[2]
            slug = path.removeprefix("/vaerker/").strip("/")
            if slug in self.config["short_addresses"]:
                slug = self.config["short_addresses"][slug]
                path = f"/vaerker/{slug}/"
            if slug in self.anchors and rest[1:] in self.anchors[slug]:
                chapter = self.chapters[slug][self.anchors[slug][rest[1:]]]
                return f'href="{{root}}vaerker/{slug}/{chapter}/{rest}"'
            if path.startswith("/wp-content/uploads/") and (data := self.images.read(path.rsplit("/", 1)[-1])):
                (SITE / path[1:]).parent.mkdir(parents=True, exist_ok=True)
                (SITE / path[1:]).write_bytes(data)
            elif path not in self.built:
                return f'href="{self.config["live"]}{path}{rest}"'
            return f'href="{{root}}{path[1:]}{rest}"'

        body = re.sub(r'href="(/[^"#?]*)([^"]*)"', link, body)
        body = re.sub(r'<img src="/billeder/([^"]+)"(?: alt="([^"]*)")?>',
                      lambda m: self.images.tag(m[1], "{root}", html.unescape(m[2] or ""), lazy=False) or "MISSING", body)
        body = re.sub(r"<figure>MISSING.*?</figure>\n?", "", body, flags=re.S)
        return body.replace("MISSING", "")

    def link(self, slug, anchor=""):
        """The address of a text, or of a section in it, also when the work is divided into chapters."""
        if anchor and anchor in self.anchors.get(slug, {}):
            chapter = self.chapters[slug][self.anchors[slug][anchor]]
            return f"{{root}}vaerker/{slug}/{chapter}/" + ("" if chapter == anchor else f"#{anchor}")
        return f"{{root}}vaerker/{slug}/" + (f"#{anchor}" if anchor else "")

    # Texts

    def finish(self, body, text, words, chapter=None):
        """Adapt opm's output: plain container, local images, reachable comments."""
        body = re.sub(r"<body[^>]*>|</body>", "", body)
        slug = text["slug"]

        def illustration(m):
            names = unquote(html.unescape(re.search(r'src="([^"]+)"', m[0])[1])).rsplit("/", 1)[-1].split()
            credit = re.search(r'title="([^"]*)"', m[0])
            tags = [t for n in names if (t := self.images.tag(n, "{root}", f"{words['image']} {text['title']}"))]
            credit = f"<small>{credit[1]}</small>" if credit and credit[1] else ""
            return f'<span class="illustration">{"".join(tags)}{credit}</span>' if tags else ""

        def to_chapter(m):
            page = self.anchors[slug].get(html.unescape(m[1]), chapter)
            return m[0] if page == chapter else f'href="../{self.chapters[slug][page]}/#{m[1]}"'

        body = re.sub(r"<img [^>]*>", illustration, body)
        if chapter is not None:
            body = re.sub(r'href="#([^"]+)"', to_chapter, body)
        # One main heading on a page, and no id twice: links go to the first in any case
        first, mark, rest = body.partition("</h1>")
        body = first + mark + re.sub(r"(</?)h1\b", r"\1h2", rest)
        seen = set()
        body = re.sub(r' id="([^"]*)"', lambda m: "" if m[1] in seen else seen.add(m[1]) or m[0], body)
        # Word comments open on hover; tabindex makes them work by tap and keyboard
        return re.sub(r'(<span class="[^"]*\balternate\b[^"]*")', r'\1 tabindex="0"', body)

    def work(self, slug, pages):
        """Write the page or pages of one text."""
        text = self.texts[slug]
        lang = language(text)
        words, path = WORDS[lang], f"vaerker/{slug}"
        title, description = f"{text['title']} – H.C. Andersen", text["incipit"] or text["title"]
        tabs = "".join(
            f'<a href="{{root}}vaerker/{s}/"{" aria-current=\"page\"" if s == slug else ""}>{VERSIONS[lang][k]}</a>'
            for k, s in text["versions"].items() if s in self.texts)
        name, url = text["licence"]
        other = f'<p>Også kendt som: {esc(" / ".join(text["shown_titles"]))}</p>\n' if text["shown_titles"] else ""

        def frame(body):
            return f"""<div class="work">
<nav class="versions" aria-label="{words["versions"]}">{tabs}</nav>
{body}
<aside class="about">
{other}<div>{text["about"]}</div>
<details><summary>{words["cite"]}</summary><div>{text["cite"]}</div></details>
<p><a href="{{root}}{path}/{slug}.epub" download>{words["epub"]}</a></p>
<p><a href="{{root}}{path}/{slug}.pdf">{words["pdf"]}</a></p>
<p>{words["licence"]}: <a href="{esc(url)}">{esc(name)}</a></p>
</aside>
</div>"""

        if len(pages) == 1:
            body = self.finish(pages[0][3], text, words)
            script = "\n" + RENAMED % script_data(self.old_sections[slug]) if slug in self.old_sections else ""
            self.write(path, title, description, frame(f'<article class="text">\n{body}\n</article>') + script, lang)
            return

        names, rows, open_part = self.chapters[slug], [], ""
        for n, (_, part, heading, *_) in zip(names, pages):
            if part != open_part:
                rows.append("</ol></li>" * bool(open_part) + f"<li>{esc(part)}\n<ol>" * bool(part))
                open_part = part
            rows.append(f'<li><a href="{n}/">{esc(heading)}</a></li>')
        rows.append("</ol></li>" * bool(open_part))
        runs = []
        for number, page in sorted((int(a[2:]), p) for a, p in self.anchors[slug].items() if re.fullmatch(r"p_\d+", a)):
            if not runs or runs[-1][1] != page:
                runs.append([number, page])
        ids = {a: p for a, p in self.anchors[slug].items() if not re.match(r"p_\d+$|fn|opm", a)}
        data = map(script_data, (names, ids, runs, self.old_sections.get(slug, {})))
        contents = "\n".join(r for r in rows if r)
        self.write(path, title, description, frame(f"""<div class="contents">
<h1>{esc(text["title"])}</h1>
<p class="facts">{esc(self.facts(text, lang))}</p>
<h2>{words["contents"]}</h2>
<ol>
{contents}
</ol>
</div>""") + "\n" + FORWARD % tuple(data), lang)

        for i, (n, (_, part, heading, body, _)) in enumerate(zip(names, pages)):
            steps = [f'<a href="../">{esc(text["title"])}: {words["contents"].lower()}</a>']
            if i:
                steps.insert(0, f'<a rel="prev" href="../{names[i - 1]}/">← {words["previous"]}</a>')
            if i + 1 < len(names):
                steps.append(f'<a rel="next" href="../{names[i + 1]}/">{words["next"]} →</a>')
            steps = f'<nav class="steps" aria-label="{words["chapters"]}">{"".join(steps)}</nav>'
            place = ", ".join(p for p in (part, heading) if p)
            self.write(f"{path}/{n}", f"{place} – {title}", f"{text['title']}: {place}", frame(
                f'<div>\n{steps}\n<article class="text">\n{self.finish(body, text, words, i)}\n</article>\n{steps}\n</div>'), lang)

    # Lists

    def facts(self, text, lang, genre=True):
        facts = [GENRES[text["genre"]][lang == "en"] if genre else "", text["year"]]
        if text["minutes"]:
            facts.append(f"{text['minutes']} {WORDS[lang]['minutes']}")
        return " · ".join(f for f in facts if f)

    def also(self, text):
        return f' <span class="also">({esc(" / ".join(text["shown_titles"]))})</span>' if text["shown_titles"] else ""

    def others(self, text, lang):
        return " · ".join(f'<a href="{{root}}vaerker/{s}/">{VERSIONS[lang][k]}</a>' for k, s in text["versions"].items()
                          if s in self.texts and s != text["slug"])

    def cards(self, items, lang="da"):
        out = []
        for t in items:
            img = t["image"] and self.images.tag(t["image"], "{root}", small=True)
            out.append(f"""<li class="card">{img or ""}
<h3><a href="{{root}}vaerker/{t["slug"]}/">{esc(t["title"])}</a>{self.also(t)}</h3>
<p class="facts">{esc(self.facts(t, lang, genre=False))}</p>
{f"<p>{esc(t['incipit'])}</p>" if t["incipit"] else ""}
<p class="others">{self.others(t, lang)}</p></li>""")
        return '<ul class="cards">\n' + "\n".join(out) + "\n</ul>"

    def thumbnail(self, text, original):
        """The tale's own picture, as on the old site; other works get one of Andersen's paper cuts."""
        name = original["image"] if text["genre"] == "tale" else ""
        if name and (img := self.images.tag(name, "{root}", thumb=True)):
            return img
        cut = PAPERCUTS[int(hashlib.sha1(original["slug"].encode()).hexdigest(), 16) % len(PAPERCUTS)]
        return f'<img class="papercut" src="{{root}}assets/papercuts/{cut}" alt="" loading="lazy">'

    def rows(self, items, lang="da"):
        out = []

        def popularity(t):
            return t["popularity"] or self.texts.get(t["versions"].get("originalDanish"), t)["popularity"]

        rank = {t["slug"]: n for n, t in enumerate(sorted(items, key=alphabetical))}
        for t in sorted(items, key=lambda t: (-popularity(t), rank[t["slug"]])):
            facts, others = esc(self.facts(t, lang, genre=False)), self.others(t, lang)
            original = self.texts.get(t["versions"].get("originalDanish"), t)
            # For the filter: also find a text by the titles of its other versions (original, modernised, English)
            titles = [self.texts[v]["title"] for v in t["versions"].values() if v in self.texts and v != t["slug"]]
            data = {"title": rank[t["slug"]], "year": t["year"] or original["year"], "also": " / ".join(dict.fromkeys(titles))}
            data = "".join(f' data-{k}="{esc(str(v))}"' for k, v in data.items() if v != "")
            # Tales always show their first lines, as on the old site; other works only when a search finds them
            first = f'<q{"" if t["genre"] == "tale" else " hidden"}>{esc(t["incipit"])}</q>' if t["incipit"] else ""
            out.append(f'<li data-themes="{" ".join(t["themes"])}"{data}>{self.thumbnail(t, original)}<div>'
                       f'<a href="{{root}}vaerker/{t["slug"]}/">{esc(t["title"])}</a>'
                       f'{self.also(t)} <small>{" · ".join(f for f in (facts, others) if f)}</small>{first}'
                       f'{self.parts(t)}</div></li>')
        return f'<ul class="list" data-genre="{items[0]["genre"] if items else ""}">\n' + "\n".join(out) + "\n</ul>"

    def parts(self, text):
        """Links to the titled sections and the first lines of poems in a work, hidden:
        assets/filter.js shows those a search finds."""
        def key(title):
            return " ".join(re.sub(r"\W+", " ", title).casefold().split())

        seen, links = {key(text["title"])}, []
        for anchor, title in text["sections"] + text["poem_titles"] + text["first_lines"]:
            # Bare numbers such as »II.« name no section a reader would search for
            if key(title) not in seen and not re.fullmatch(r"[IVXLC\d.\s]+", title):
                seen.add(key(title))
                links.append(f'<a href="{self.link(text["slug"], anchor)}" hidden>{esc(title)}</a>')
        return f'<span class="parts">{"".join(links)}</span>' if links else ""

    def filter(self, items, lang="da"):
        """The form above a list of works. assets/filter.js shows it and makes it work."""
        words, en = WORDS[lang], lang == "en"

        def menu(name, label, options):
            options = "".join(f'<option value="{v}"{f" data-also={chr(34)}{also}{chr(34)}" if also else ""}>{text}</option>'
                              for v, text, also in options)
            return f'<label>{label}<select name="{name}">{options}</select></label>\n'

        genres = [(g, names[en], "") for g, names in GENRES.items() if any(t["genre"] == g for t in items)]
        themes = [(k, v[en], v[2]) for k, v in THEMES.items() if any(k in t["themes"] for t in items)]
        themes.sort(key=lambda t: t[1])
        return (f'<form class="filter" role="search" hidden>\n'
                f'<label class="wide">{words["search"]}<input type="search" name="searchValue" autocomplete="off"></label>\n'
                + (menu("genre", words["genre"], [("", words["all_genres"], ""), *genres]) if len(genres) > 1 else "")
                + menu("theme", words["theme"], [("", words["all_themes"], ""), *themes])
                + menu("sort", words["sort"], [("-popularity", words["by_popularity"], ""), ("title", words["by_title"], ""),
                                               ("year", words["by_year"], "")])
                + menu("view", words["view"], [("grid", words["grid"], ""), ("list", words["list"], "")])
                + f'<p><span role="status" data-some="{words["some"]}" data-none="{words["none"]}"></span> '
                  f'<button type="reset" hidden>{words["reset"]}</button></p>\n</form>\n')

    def genres(self, works, lang="da"):
        out = []
        for g, names in GENRES.items():
            if count := sum(t["genre"] == g for t in works):
                out.append(f'<li class="card"><h3><a href="{{root}}vaerker/?genre={g}">{names[lang == "en"]}</a></h3>\n'
                           f'<p class="facts">{count} {WORDS[lang]["works"]}</p></li>')
        return '<ul class="cards">\n' + "\n".join(out) + "\n</ul>"

    def articles(self, lang="da"):
        """The articles in one language: the English ones have addresses under en/."""
        return '<ul class="cards">\n' + "\n".join(
            f'<li class="card">{self.images.tag(p["image"], "{root}", small=True) or ""}\n'
            f'<h3><a href="{{root}}{p["slug"]}/">{esc(p["title"])}</a></h3>\n<p>{esc(p["description"])}</p></li>'
            for p in self.pages if p.get("article") and p["slug"].startswith("en/") == (lang == "en")) + "\n</ul>"


def works_json(texts):
    """One entry per work with all its versions: the data the old database held."""
    keep = ("slug", "title", "year", "incipit", "minutes", "popularity", "image", "sections")
    out = []
    for slug, t in texts.items():
        if t["kind"] == "originalDanish":
            versions = {k: {f: texts[s][f] for f in keep if texts[s][f]} for k, s in t["versions"].items() if s in texts}
            out.append({"slug": slug, "file": t["file"], "genre": t["genre"], "themes": t["themes"],
                        "other_titles": t["other_titles"], "versions": versions})
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


def main():
    config, local = load("site.toml"), load("local.toml")
    if others := [f for f in SITE.rglob("*") if f.is_file() and f.suffix not in WRITTEN]:
        sys.exit(f"_site/ is emptied by every build. Move your own files out first, e.g. {others[0]}")
    for d in (WORK / "odd", SITE):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
    (SITE / "assets").mkdir()
    (SITE / ".nojekyll").touch()

    for folder, names in ODD_FILES.items():
        for name in names:
            shutil.copy(Path(local[folder]) / name, WORK / "odd")
    odd = (WORK / "odd/sv.odd").read_text(encoding="utf-8")
    if SLOW_LOOKUP not in odd:
        sys.exit("sv.odd looks up word comments in a new way. Update SLOW_LOOKUP in build.py.")
    if odd.count(OLD_BASE) != 1:
        sys.exit("sv.odd no longer extends teipublisher.odd. Update OLD_BASE in build.py.")
    odd = odd.replace(SLOW_LOOKUP, "tp:word_comment($get(.), $n)").replace(OLD_BASE, NEW_BASE)
    if NOTE_CELL not in odd:
        sys.exit("sv.odd makes footnotes in a new way. Update NOTE_CELL in build.py.")
    odd = odd.replace(NOTE_CELL, NOTE_CELL.replace('"/>', '/node()"/>'))  # the text of the cell, not a table cell
    if CORRECTED not in odd:
        sys.exit("sv.odd shows corrected words in a new way. Update CORRECTED in build.py.")
    odd = odd.replace(CORRECTED, CORRECTED.replace("rdg", "rdg[1]"))  # the printed edition, if several are named
    odd = odd.replace("</schemaSpec>", ADDRESS).replace('output="print"', 'output="typst"')  # opm makes PDF with Typst
    (WORK / "odd/sv.odd").write_text(odd, encoding="utf-8")

    files = sorted(Path(local["works"]).glob("*.xml"))
    texts = {p.stem: tei.read_header(p) for p in files}
    problems = tei.link_versions(texts)
    add_other_titles(texts, config["also_known_as"])
    add_themes(texts)
    texts = shorten(texts, config["short_addresses"])
    for t in texts.values():  # for the colophon of e-books and PDF files
        t["other_versions"] = [k for k, s in t["versions"].items() if s in texts and s != t["slug"]]
    if chosen := set(sys.argv[1:]):
        if unknown := chosen - {p.stem for p in files}:
            sys.exit(f"No such text: {', '.join(unknown)}")
        texts = {s: t for s, t in texts.items() if t["file"] in chosen}

    def address(text):
        """For e-books and PDF files. The file name works both on the live site and here, where it may forward."""
        return f"{config['live']}/vaerker/{text['file']}/"

    # Longest first, so that no process is left with a novel at the end
    headers = sorted(texts.values(), key=lambda t: -t["words"])
    paths = {p.stem: p for p in files}
    tei.start()
    site_css, book_css = tei.stylesheets()
    with (tempfile.TemporaryDirectory() as folder,
          ProcessPoolExecutor(initializer=tei.start_worker, initargs=(folder,)) as pool):
        results = list(pool.map(tei.render, [paths[t["file"]] for t in headers], [t["words"] > LONG for t in headers], headers,
                                [address(t) for t in headers], [WORDS[language(t)] for t in headers]))
    rendered = {slug: pages for slug, pages, _ in results}

    own_css = (HERE / "assets/site.css").read_text(encoding="utf-8")
    (SITE / "assets/site.css").write_text(site_css + "\n" + own_css, encoding="utf-8", newline="\n")
    for name in ("logo.svg", "filter.js", "weekly.js"):
        shutil.copy(HERE / "assets" / name, SITE / "assets")
    shutil.copytree(HERE / "assets/papercuts", SITE / "assets/papercuts", dirs_exist_ok=True)
    (SITE / "works.json").write_text(works_json(texts), encoding="utf-8")

    images = Images(local["images"])
    site = Site(config, texts, rendered, images)
    for slug, pages in rendered.items():
        site.work(slug, pages)
        name = texts[slug]["file"]
        site.redirect(f"en/vaerker/{name}", f"vaerker/{slug}/")
        if name != slug:
            site.redirect(f"vaerker/{name}", f"vaerker/{slug}/")
        write_epub(SITE / "vaerker" / slug / f"{slug}.epub", texts[slug], [(p[1], p[2], p[4]) for p in pages],
                   book_css, address(texts[slug]), WORDS[language(texts[slug])])
    for slug, _, data in results:
        (SITE / "vaerker" / slug / f"{slug}.pdf").write_bytes(data)

    for p in site.pages:
        kind = "article" if p.get("article") else "info"
        site.write(p["slug"], f"{p['title']} – hcandersen.dk", p["description"],
                   f'<div class="page {kind}">\n{site.content(p["slug"])}</div>', p["slug"].startswith("en/") and "en" or "da")
    for old, new in config["redirects"].items():
        site.redirect(old, new)

    danish = [t for t in texts.values() if t["kind"] == "originalDanish"]
    english = [t for t in texts.values() if t["kind"] == "britishEnglish"]

    def popular(items):
        return sorted((t for t in items if t["genre"] == "tale"), key=lambda t: (-t["popularity"], alphabetical(t)))[:10]

    def section(kicker, heading, body, level=1, panel=False):
        return (f'<section{" class=\"panel\"" * panel}>\n<p class="kicker">{kicker}</p>\n'
                f"<h{level}>{heading}</h{level}>\n{body}\n</section>")

    groups = {g: [t for t in danish if t["genre"] == g] for g in GENRES}
    jump = '<p class="jump">' + " ".join(f'<a href="#{g}">{GENRES[g][0]}</a>' for g, ts in groups.items() if ts) + "</p>\n"
    # defer: on the Danish page the lists come after the script, in the genre bands below it
    script = '\n<script src="{root}assets/filter.js" defer></script>'
    site.write("vaerker", "Værker – hcandersen.dk", "H.C. Andersens værker", section(
        "Oversigt over forfatterskabet", "Udforsk H.C. Andersens værker",
        site.filter(danish) + jump + script)
        # One band for each genre, alternating white and grey
        + "\n" + "\n".join(f'<section>\n<h2 id="{g}">{GENRES[g][0]}</h2>\n{site.rows(ts)}\n</section>'
                           for g, ts in groups.items() if ts))
    site.write("alle-vaerker", "Alle værker – hcandersen.dk", "Alle H.C. Andersens værker efter genre", section(
        "Alle værker", "Gå på opdagelse blandt alle H.C. Andersens værker", site.genres(danish)))
    site.write("artikler", "Artikler – hcandersen.dk", "Artikler om H.C. Andersens værker", section(
        "Alle artikler", "Alle artikler om H.C. Andersens værker", site.articles()))
    site.write("", "hcandersen.dk", "Læs H.C. Andersens værker", "\n".join([
        site.content("forside"),
        weekly.render(weekly.load(texts, config["short_addresses"], partial=bool(chosen)), site.link,
                      lambda t: site.thumbnail(t, t)),
        section("Eventyr", "Læs de populære eventyr", site.cards(popular(danish)), 2),
        section("Alle værker", "Find værker efter genre", site.genres(danish), 2),
        section("Artikler", "Dyk ned i forfatterskabet", site.articles(), 2, panel=True)]))

    site.write("en/works", "Tales – hcandersen.dk", "Hans Christian Andersen’s fairy tales and stories in English", section(
        "Fairy tales and stories", "All fairy tales and stories in English",
        site.filter(english, "en") + site.rows(english, "en") + script), "en")
    site.write("en/all-works", "All works – hcandersen.dk", "All works by Hans Christian Andersen, in Danish", section(
        "All works (Danish)", "Explore all works by Hans Christian Andersen", site.genres(danish, "en")), "en")
    site.write("en/articles", "Articles – hcandersen.dk", "Articles on Hans Christian Andersen’s works", section(
        "All articles", "All articles on Hans Christian Andersen’s works", site.articles("en")), "en")
    site.write("en", "hcandersen.dk", "Read Hans Christian Andersen’s fairy tales and stories in English", "\n".join([
        site.content("en/forside"),
        section("Fairy tales and stories", "Read the popular tales", site.cards(popular(english), "en"), 2),
        section("Articles", "Dive into the works", site.articles("en"), 2, panel=True)]), "en")

    site.write("404.html", "Siden findes ikke – hcandersen.dk", "Siden findes ikke", site.content("404"))
    (SITE / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<url><loc>{quote(a, safe=':/')}</loc></url>\n" for a in sorted(site.addresses)) + "</urlset>\n", encoding="utf-8", newline="\n")
    (SITE / "robots.txt").write_text(f"User-agent: *\nDisallow:\n\nSitemap: {config['live']}/sitemap.xml\n", encoding="utf-8", newline="\n")
    if not config["test"]:
        (SITE / "CNAME").write_text(config["live"].removeprefix("https://") + "\n", encoding="utf-8", newline="\n")

    print(f"{len(texts)} texts, {len(site.pages)} pages and {len(images.done)} images written to {SITE}")
    for line in problems + [f"image not found, left out: {n}" for n in sorted(images.missing)]:
        print(" ", line)


if __name__ == "__main__":
    main()
