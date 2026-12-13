"""Check _site/ after a build. Exits with an error if anything is wrong.

    python check.py
"""

import gzip
import json
import os
import re
import sys
import tomllib
import zipfile
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urldefrag

import pypdfium2
from lxml import etree, html

HERE = Path(__file__).parent
SITE = HERE / "_site"
LEAKS = {
    "draft notice": r"not for public accession",
    "local path": r"[A-Za-z]:[\\/]+Users|OneDrive|SharePoint|file://",
    "WordPress code": r"wp-(?!content/uploads/)|<\?php",
    "unfilled template": r"\$\{?(?:root|main|title)\b|MISSING",
}
# What the edition's ODD leaves out: source lines, commentary on maps and rejected readings
HIDDEN = """//*[local-name()='text']//*[local-name()='rdg'
 or (local-name()='div' and (@type='source' or @type='work-comments'))]"""
errors = []


def words(text):
    return Counter(re.findall(r"\w+", text))


def letters(counted):
    """Letter counts, so that a space more or less between two words does not matter."""
    out = Counter()
    for word, n in counted.items():
        for letter in word:
            out[letter] += n
    return out


def check_links(pages, root):
    ids = {path: set(tree.xpath("//@id")) for path, tree in pages.items()}
    for path, tree in pages.items():
        name = path.relative_to(SITE.resolve()).as_posix().removesuffix("/index.html")
        sharp = {u.split()[0] for v in tree.xpath("//@srcset") for u in v.split(",") if u.strip()}
        for attr in ("href", "src", "srcset"):
            for url in sharp if attr == "srcset" else set(tree.xpath(f"//@{attr}")):
                if re.match(r"(https?:|mailto:)", url):
                    continue
                url, anchor = urldefrag(url)
                url = unquote(url.split("?")[0])
                if path.name == "404.html":  # the only page with links from the root
                    url = url.removeprefix(root) or "./"
                target = Path(os.path.normpath(path.parent / url)) if url else path
                if url.endswith((".", "/")):
                    target /= "index.html"
                if not target.is_relative_to(SITE.resolve()) or not target.is_file():
                    errors.append(f"{name}: broken {attr} {url}")
                elif anchor and target in ids and unquote(anchor) not in ids[target]:
                    errors.append(f"{name}: no #{anchor} in {url or 'page'}")
        for src in tree.xpath("//link[@rel='stylesheet']/@href | //script/@src | //img/@src | //iframe/@src"):
            if src.startswith(("http", "//")):
                errors.append(f"{name}: loads {src} from another site")


def check_search_engines(pages, config):
    """All pages but redirects and 404 are in the sitemap, and closed to search engines on the test site only."""
    listed = {unquote(a).removeprefix(config["live"]).strip("/") for a in etree.parse(SITE / "sitemap.xml").xpath("//*[local-name()='loc']/text()")}
    real = {p.parent.relative_to(SITE.resolve()).as_posix().removeprefix("."): t for p, t in pages.items()
            if t.xpath("//main") and p.name == "index.html"}
    for name in listed ^ set(real):
        errors.append(f"{name}: in the sitemap or on the site, but not both")
    for name, tree in real.items():
        if bool(tree.xpath("//meta[@name='robots'][contains(@content, 'noindex')]")) != config["test"]:
            errors.append(f"{name}: noindex does not fit the setting test in site.toml")
        if not config["test"] and (own := [a for a in tree.xpath("//a/@href") if a.startswith(config["live"] + "/")]):
            errors.append(f"{name}: links to a page that is not built: {own[0]}")


def check_texts(works, short, redirects, pages):
    """Every word of the TEI text must be on its page or chapter pages, and no others."""
    folders = {p.name: p for p in (SITE / "vaerker").iterdir() if p.is_dir()}
    for name, slug in short.items():  # the file name must lead to the short address
        page = folders.pop(name, None)
        if page and f'url=../../vaerker/{slug}/"' not in (page / "index.html").read_text(encoding="utf-8"):
            errors.append(f"{name}: does not forward to {slug}")
        if slug in folders:
            folders[name] = folders.pop(slug)
    for name in {p.split("/")[1] for p in redirects if p.startswith("vaerker/")}:
        folders.pop(name, None)
    if missing := {f.stem for f in works} ^ set(folders):
        errors.append(f"not a complete build: {len(missing)} of {len(works)} texts are missing or unknown")
    for file in (f for f in works if f.stem in folders):
        slug, folder = file.stem, folders[file.stem]
        tei = etree.parse(file, etree.XMLParser(collect_ids=False, remove_comments=True))
        for e in tei.xpath(HIDDEN):
            e.text, e[:] = "", []
        for e in tei.iter("{*}note", "{*}br", "{*}l", "{*}actor"):  # moved or on a line of their own
            e.text, e.tail = f" {e.text or ''}", f" {e.tail or ''}"
        source = words("".join(tei.xpath("//*[local-name()='text']")[0].itertext()))
        segs = tei.xpath("//*[local-name()='text']//*[local-name()='seg'][not(parent::*[local-name()='choice'])]")
        starts = sum(e.get("type") == "dfnStart" and not "".join(e.itertext()).strip() for e in segs)
        page, notes = Counter(), []
        skip = "ancestor::*[contains(@class,'altcontent') or @class='note' or @class='fn-number' or @class='fn-back' or self::small]"
        entry = pages[(folder / "index.html").resolve()]
        chapters = [c for c in folder.iterdir() if c.is_dir()]
        for tree in [pages[(c / "index.html").resolve()] for c in chapters] or [entry]:
            page += words("".join(tree.xpath(f"//article//text()[not({skip})]")))
            notes += tree.xpath("//*[contains(@class,'txtcomment')]/*[@class='altcontent']")
        if letters(source) != letters(page):
            errors.append(f"{slug}: not on page {dict(source - page)}, only on page {dict(page - source)}")
        check_comments(slug, notes, len(segs))
        if chapters:
            check_forwarding(slug, tei, entry, folder, pages)
        check_epub(next(folder.glob("*.epub")), slug, source, len(segs) - starts)
        check_pdf(next(folder.glob("*.pdf")), slug, source)


def check_forwarding(slug, tei, entry, folder, pages):
    """Links to a place in a long work must end at the chapter that has it."""
    script = entry.xpath("string(//script)")
    names, ids, runs = (json.loads(d) for d in re.search(
        r"var pages = (.*), ids = (.*), paragraphs = (.*), old = .*;", script).groups())
    found = {n: set(pages[(folder / n / "index.html").resolve()].xpath("//article//@id")) for n in names}
    wanted = tei.xpath("//*[local-name()='text']//@xml:id", namespaces={"xml": "http://www.w3.org/XML/1998/namespace"})
    for anchor in set(wanted) & set().union(*found.values()):
        page = ids.get(anchor)
        if m := re.fullmatch(r"p_(\d+)", anchor):
            page = [p for start, p in runs if start <= int(m[1])][-1]
        if page is None or anchor not in found[names[page]]:
            errors.append(f"{slug}: #{anchor} is not forwarded to its chapter")


def check_old_sections(pages):
    """The old names of sections must lead to anchors that exist."""
    for slug, names in json.loads((HERE / "old_sections.json").read_text(encoding="utf-8")).items():
        found = {i for f in (SITE / "vaerker" / slug).resolve().rglob("index.html") for i in pages[f].xpath("//article//@id")}
        if lost := set(names.values()) - found:
            errors.append(f"{slug}: old_sections.json leads to missing anchors {sorted(lost)[:5]}")


def check_comments(name, notes, wanted):
    """Every marked word must have a comment with something in it."""
    empty = sum(not re.sub(r"^\s*\d+", "", "".join(n.itertext())).strip() for n in notes)
    if empty or len(notes) != wanted:
        errors.append(f"{name}: {len(notes)} comments for {wanted} marked words, {empty} of them empty (see comments.json)")


def check_epub(path, slug, source, commented):
    """The e-book must be well formed, complete in itself and hold the whole text."""
    with zipfile.ZipFile(path) as book:
        names = set(book.namelist())
        if book.infolist()[0].filename != "mimetype" or book.infolist()[0].compress_type:
            errors.append(f"{slug}.epub: mimetype must come first, uncompressed")
        text, notes = Counter(), []
        for n in sorted(names - {"mimetype", "OEBPS/stylesheet.css"}):
            data = book.read(n)
            try:
                tree = etree.fromstring(data)
            except etree.XMLSyntaxError as e:
                errors.append(f"{slug}.epub: {n} {e}")
                continue
            leaks(f"{slug}.epub/{n}", data.decode("utf-8"))
            for url in tree.xpath("//@href | //@src"):
                url, anchor = urldefrag(url)
                if url and not re.match("https?:|mailto:", url) and f"OEBPS/{url}" not in names:
                    errors.append(f"{slug}.epub: {n} links to missing {url}")
                elif anchor and not url and not tree.xpath("//@id[.=$a]", a=anchor):
                    errors.append(f"{slug}.epub: {n} has no #{anchor}")
            if "/text-" in n:
                text += words("".join(tree.xpath("//*[local-name()='body']//text()")))
                notes += tree.xpath("//*[local-name()='aside'][contains(@class,'tei-seg')]")
        check_comments(f"{slug}.epub", notes, commented)
        if letters(source - text) - letters(text - source):
            lost = source - text
            errors.append(f"{slug}.epub: lacks {dict(lost.most_common(8))}")


def check_pdf(path, slug, source):
    """Every word of the text must be in the PDF, at least as many times."""
    book = pypdfium2.PdfDocument(path)
    pages = [p.get_textpage().get_text_range() for p in book]
    book.close()
    leaks(f"{slug}.pdf", "\n".join(pages))
    text = re.sub("[\ufffe\u00ad]", "", "\n".join(pages))  # hyphens at the end of a line
    found = words(text)
    joined = re.sub(r"[\W\d_]+", "", text)  # words may be joined in the TEI file or divided in the PDF
    starts = set(re.findall(r"^\w+", "\n".join(pages), re.M))
    ends = set(re.findall(r"(\w+)(?=[\ufffe\u00ad-])", "\n".join(pages)))
    lost = {}
    for word, n in (source - found).items():
        letters_only = re.sub(r"[\d_]", "", word)
        over_two_pages = any(word[:i] in ends and word[i:] in starts for i in range(1, len(word)))
        if joined.count(letters_only) + over_two_pages < source[word]:
            lost[word] = n
    if lost:
        errors.append(f"{slug}.pdf: lacks {dict(list(lost.items())[:8])}")


def leaks(name, text):
    for what, pattern in LEAKS.items():
        if m := re.search(pattern, text):
            errors.append(f"{name}: {what} ({m[0]})")


def main():
    local = tomllib.loads((HERE / "local.toml").read_text(encoding="utf-8"))
    files = [f for f in SITE.rglob("*") if f.is_file()]
    pages = {f.resolve(): html.fromstring(f.read_bytes().decode("utf-8")) for f in files if f.suffix == ".html"}
    config = tomllib.loads((HERE / "site.toml").read_text(encoding="utf-8"))
    check_links(pages, config["test_path"] if config["test"] else "/")
    check_search_engines(pages, config)
    check_texts(sorted(Path(local["works"]).glob("*.xml")), config["short_addresses"], config["redirects"], pages)
    check_old_sections(pages)
    for f in files:
        if f.name not in ("sitemap.xml", "robots.txt") and f.suffix not in {".html", ".css", ".svg", ".webp", ".json", ".epub", ".pdf", ".js", ""}:
            errors.append(f"unexpected file {f.relative_to(SITE)}")
        if f.suffix in {".html", ".css", ".svg", ".json", ".js"}:
            leaks(f.relative_to(SITE), f.read_text(encoding="utf-8"))

    css = len(gzip.compress((SITE / "assets/site.css").read_bytes()))
    sizes = sorted(((len(gzip.compress(f.read_bytes())) + css) / 1024, f.parent.relative_to(SITE).as_posix())
                   for f in files if f.suffix == ".html")
    print(f"HTML and CSS per page, gzipped: {sizes[len(sizes) // 2][0]:.0f} KB in the middle. Largest:")
    for size, name in sizes[:-9:-1]:
        print(f"{size:6.0f} KB  {name}")
    total = sum(f.stat().st_size for f in files) / 1e6
    print(f"{len(pages)} pages, {total:.0f} MB in all")
    if total > 900:
        errors.append("GitHub Pages allows 1 GB")
    for e in errors[:100]:
        print("ERROR", e)
    print(f"{len(errors)} errors")
    sys.exit(bool(errors))


main()
