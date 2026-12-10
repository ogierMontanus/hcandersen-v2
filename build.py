"""Build the static site into _site/.

    python build.py

Reads site.toml (what to build) and local.toml (where the sources are).
opm turns the TEI files into HTML; this script adds the page around them.
The source folders are only read, never written to.
"""

import html
import re
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path
from string import Template

from lxml import etree

HERE = Path(__file__).parent
WORK, SITE = HERE / ".build", HERE / "_site"
TEI = {"t": "http://www.tei-c.org/ns/1.0"}
ODD_FILES = ("sv.odd", "teipublisher.odd", "tei_simplePrint.odd", "sv-custom.css")
VERSIONS = {
    "originalDanish": "Originalsprog",
    "modernDanish": "Moderne dansk",
    "britishEnglish": "English",
}
GENRES = {  # the taxonomy in the TEI headers
    "tale": "Eventyr og historier",
    "novel": "Romaner",
    "poem": "Digte",
    "mix": "Blandinger",
    "play": "Skuespil",
    "travelAccount": "Rejseberetninger",
    "autobiography": "Selvbiografier",
}

esc = html.escape


def load(name):
    path = HERE / name
    if not path.exists():
        sys.exit(f"{name} is missing. Copy local.example.toml and fill it in.")
    return tomllib.loads(path.read_text(encoding="utf-8"))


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

    def read(self, name):
        for s in self.sources:
            if s in self.zips:
                z, names = self.zips[s]
                if name in names:
                    return z.read(names[name])
            elif (s / name).is_file():
                return (s / name).read_bytes()

    def tag(self, name, root, alt="", lazy=True):
        """Return an <img> for the image, or None if no source has it."""
        if name not in self.done:
            data = self.read(name)
            if data is None:
                self.missing.add(name)
                return None
            out = f"billeder/{Path(name).stem}.webp"
            (SITE / "billeder").mkdir(exist_ok=True)
            size = subprocess.run(
                ["magick", "-", "-auto-orient", "-resize", "1120x1400>", "-strip",
                 "-quality", "72", "-print", "%w %h", str(SITE / out)],
                input=data, capture_output=True, check=True,
            ).stdout.split()
            self.done[name] = out, int(size[0]), int(size[1])
        out, w, h = self.done[name]
        loading = ' loading="lazy"' if lazy else ""
        return f'<img src="{root}{out}" alt="{esc(alt)}" width="{w}" height="{h}"{loading}>'


# --- Texts ------------------------------------------------------------------

def read_header(path):
    # Text and commentary sometimes share an xml:id, which lxml would reject
    tree = etree.parse(path, etree.XMLParser(collect_ids=False))

    def text(xpath):
        found = tree.xpath(f"string(({xpath})[1])", namespaces=TEI)
        return " ".join(found.split())

    licence = tree.xpath("(//t:availability/*)[1]", namespaces=TEI)[0]
    versions = {
        n.get("type"): n.get("target").removesuffix(".xml")
        for n in tree.xpath("//t:teiHeader//t:notesStmt/t:note[@target]", namespaces=TEI)
    }
    return {
        "slug": path.stem,
        "title": text("//t:titleStmt/t:title"),
        "year": text("//t:creation/t:date"),
        "genre": text("//t:textClass/t:catRef/@target").lstrip("#"),
        "incipit": text("//t:xenoData/t:incipit"),
        "minutes": text("//t:xenoData/t:readingTime"),
        "popularity": int(text("//t:xenoData/t:popularity") or 0),
        "image": text("//t:xenoData/t:idno[@type='image']"),
        "about": text("//t:xenoData/t:bibl"),  # both hold ready-made HTML
        "cite": text("//t:xenoData/t:cite"),
        "licence": (" ".join(licence.text.split()), licence.get("target")),
        "versions": {k: versions[k] for k in VERSIONS if k in versions},
    }


def run_opm(opm, works, odd, slugs):
    """Render the texts. Returns {slug: html} and the ODD's stylesheet."""
    for d in ("works", "odd"):
        (WORK / d).mkdir(parents=True)
    for slug in slugs:
        shutil.copy(Path(works) / f"{slug}.xml", WORK / "works")
    for name in ODD_FILES:
        shutil.copy(Path(odd) / name, WORK / "odd")
    subprocess.run([opm, "-q", "chunk"], cwd=HERE, check=True)
    out = WORK / "html"
    texts = {s: (out / s / "index.html").read_text(encoding="utf-8") for s in slugs}
    css = (out / "css" / "sv.css").read_text(encoding="utf-8")
    return texts, re.sub(r"\n\s*\n+", "\n", re.sub(r"/\*.*?\*/", "", css, flags=re.S))


def finish_text(body, text, images, root):
    """Adapt opm's output: plain container, local images, reachable comments."""
    body = re.sub(r"^\s*<body[^>]*>|</body>", "", body)

    def illustration(m):
        name = re.search(r'src="([^"]+)"', m[0])[1].rsplit("/", 1)[-1]
        credit = re.search(r'title="([^"]*)"', m[0])
        img = images.tag(html.unescape(name), root, f"Illustration til {text['title']}")
        if img is None:
            return ""
        credit = f"<small>{credit[1]}</small>" if credit and credit[1] else ""
        return f'<span class="illustration">{img}{credit}</span>'

    body = re.sub(r"<img [^>]*>", illustration, body)
    # Word comments open on hover; tabindex makes them work by tap and keyboard
    return re.sub(r'(<span class="[^"]*\balternate\b[^"]*")', r'\1 tabindex="0"', body)


def work_page(text, body, texts, images, root):
    tabs = "".join(
        f'<a href="{root}vaerker/{slug}/"{" aria-current=\"page\"" if slug == text["slug"] else ""}>'
        f"{VERSIONS[kind]}</a>"
        for kind, slug in text["versions"].items() if slug in texts
    )
    name, url = text["licence"]
    english = text["versions"].get("britishEnglish") == text["slug"]
    lang = ' lang="en"' if english else ""
    return f"""<div class="work">
<nav class="versions" aria-label="Vælg sprog">{tabs}</nav>
<article class="text"{lang}>
{finish_text(body, text, images, root)}
</article>
<aside class="about">
<div{lang}>{text["about"]}</div>
<details><summary>Henvis til værket</summary><div{lang}>{text["cite"]}</div></details>
<p>Tekstens licens: <a href="{esc(url)}">{esc(name)}</a></p>
</aside>
</div>"""


def card(text, texts, images, root):
    img = text["image"] and images.tag(text["image"], root)
    facts = [GENRES.get(text["genre"], ""), text["year"]]
    if text["minutes"]:
        facts.append(f"{text['minutes']} min. læsning")
    others = " · ".join(
        f'<a href="{root}vaerker/{slug}/">{VERSIONS[kind]}</a>'
        for kind, slug in text["versions"].items() if slug in texts and slug != text["slug"]
    )
    return f"""<li class="card">{img or ""}
<h3><a href="{root}vaerker/{text["slug"]}/">{esc(text["title"])}</a></h3>
<p class="facts">{esc(" · ".join(f for f in facts if f))}</p>
{f"<p>{esc(text['incipit'])}</p>" if text["incipit"] else ""}
{f'<p class="others">{others}</p>' if others else ""}</li>"""


# --- Pages ------------------------------------------------------------------

def main():
    site, local = load("site.toml"), load("local.toml")
    written = {".html", ".css", ".svg", ".webp", ""}
    if others := [f for f in SITE.rglob("*") if f.is_file() and f.suffix not in written]:
        sys.exit(f"_site/ is emptied by every build. Move your own files out first, e.g. {others[0]}")
    for d in (WORK, SITE):
        if d.exists():
            shutil.rmtree(d)
    (SITE / "assets").mkdir(parents=True)
    (SITE / ".nojekyll").touch()

    texts = {s: read_header(Path(local["works"]) / f"{s}.xml") for s in site["texts"]}
    bodies, odd_css = run_opm(local["opm"], local["works"], local["odd"], site["texts"])
    images = Images(local["images"])
    layout = Template((HERE / "templates/page.html").read_text(encoding="utf-8"))

    own_css = (HERE / "assets/site.css").read_text(encoding="utf-8")
    (SITE / "assets/site.css").write_text(odd_css + "\n" + own_css, encoding="utf-8")
    shutil.copy(HERE / "assets/logo.svg", SITE / "assets")

    pages = site["pages"]
    built = {"/", "/vaerker/", "/artikler/"}
    built |= {f"/{p['slug']}/" for p in pages} | {f"/vaerker/{s}/" for s in texts}

    def content(name, root):
        """An editorial fragment with its links and images resolved."""
        body = (HERE / "content" / f"{name}.html").read_text(encoding="utf-8")

        def link(m):
            path, rest = m[1], m[2]
            return f'href="{(root + path[1:] or "./") if path in built else site["live"] + path}{rest}"'

        def image(m):
            return images.tag(m[1], root, lazy=False) or "MISSING"

        body = re.sub(r'href="(/[^"#?]*)([^"]*)"', link, body)
        body = re.sub(r'<img src="/billeder/([^"]+)">', image, body)
        body = re.sub(r"<figure>MISSING.*?</figure>\n?", "", body, flags=re.S)
        return body.replace("MISSING", "")

    def write(path, title, description, body, root):
        (SITE / path).mkdir(parents=True, exist_ok=True)
        page = layout.substitute(
            title=esc(title), description=esc(description), main=body, root=root or "./",
            head='<meta name="robots" content="noindex">\n' if site["noindex"] else "",
            notice=f'<p class="notice">{site["notice"]}</p>\n' if site["notice"] else "",
        )
        (SITE / path / "index.html").write_text(page, encoding="utf-8")

    for slug, text in texts.items():
        root = "../../"
        write(f"vaerker/{slug}", f"{text['title']} – H.C. Andersen", text["incipit"] or text["title"],
              work_page(text, bodies[slug], texts, images, root), root)

    for p in pages:
        kind = "article" if p.get("article") else "info"
        write(p["slug"], f"{p['title']} – hcandersen.dk", p["description"],
              f'<div class="page {kind}">\n{content(p["slug"], "../")}</div>', "../")

    # One card per work: the original version, most popular first
    works = [t for s, t in texts.items() if t["versions"].get("originalDanish") == s]
    works.sort(key=lambda t: (-t["popularity"], t["title"]))

    def grid(items, root):
        return '<ul class="cards">\n' + "\n".join(card(t, texts, images, root) for t in items) + "\n</ul>"

    def article_grid(root):
        return '<ul class="cards">\n' + "\n".join(
            f'<li class="card">{images.tag(p["image"], root) or ""}\n'
            f'<h3><a href="{root}{p["slug"]}/">{esc(p["title"])}</a></h3>\n<p>{esc(p["description"])}</p></li>'
            for p in pages if p.get("article")) + "\n</ul>"

    write("vaerker", "Værker – hcandersen.dk", "H.C. Andersens værker",
          f'<section>\n<p class="kicker">Oversigt over forfatterskabet</p>\n<h1>Udforsk H.C. Andersens værker</h1>\n{grid(works, "../")}\n</section>', "../")
    write("artikler", "Artikler – hcandersen.dk", "Artikler om H.C. Andersens værker",
          f'<section>\n<p class="kicker">Artikler</p>\n<h1>Artikler om H.C. Andersens værker</h1>\n{article_grid("../")}\n</section>', "../")
    tales = [t for t in works if t["genre"] == "tale"]
    write("", "hcandersen.dk", "Læs H.C. Andersens værker", f"""{content("forside", "")}
<section>
<p class="kicker">Eventyr</p>
<h2>Læs de populære eventyr</h2>
{grid(tales, "")}
</section>
<section class="panel">
<p class="kicker">Artikler</p>
<h2>Dyk ned i forfatterskabet</h2>
{article_grid("")}
</section>""", "")

    print(f"{len(texts)} texts, {len(pages)} pages and {len(images.done)} images written to {SITE}")
    for name in sorted(images.missing):
        print(f"  image not found, left out: {name}")


if __name__ == "__main__":
    main()
