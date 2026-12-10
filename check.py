"""Check _site/ after a build. Exits with an error if anything is wrong.

    python check.py
"""

import gzip
import re
import sys
import tomllib
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urldefrag

from lxml import etree, html

HERE = Path(__file__).parent
SITE = HERE / "_site"
LEAKS = {
    "draft notice": r"not for public accession",
    "local path": r"[A-Za-z]:[\\/]+Users|OneDrive|SharePoint|file://",
    "WordPress code": r"wp-(?!content/uploads/)|<\?php",
    "unfilled template": r"\$\{?(?:root|main|title)\b|MISSING|\[\[",
}
errors = []


def words(text):
    return Counter(re.findall(r"\w+", text))


def check_links(pages):
    for path, tree in pages.items():
        for attr in ("href", "src"):
            for url in tree.xpath(f"//@{attr}"):
                if re.match(r"(https?:|mailto:)", url):
                    continue
                url, anchor = urldefrag(url)
                target = (path.parent / unquote(url)).resolve() if url else path
                if target.is_dir():
                    target /= "index.html"
                if not target.is_relative_to(SITE.resolve()) or not target.is_file():
                    errors.append(f"{path.relative_to(SITE)}: broken {attr} {url}")
                elif anchor and target in pages and not pages[target].xpath("//*[@id=$i]", i=unquote(anchor)):
                    errors.append(f"{path.relative_to(SITE)}: no #{anchor} in {url or 'page'}")
        for src in tree.xpath("//link[@rel='stylesheet']/@href | //script/@src | //img/@src | //iframe/@src"):
            if src.startswith(("http", "//")):
                errors.append(f"{path.relative_to(SITE)}: loads {src} from another site")


def check_texts(site, pages):
    """Every word of the TEI text must be on the page, and no others."""
    slugs = {p.name for p in (SITE / "vaerker").iterdir() if p.is_dir()}
    if slugs != set(site["texts"]):
        errors.append(f"slugs differ from site.toml: {slugs ^ set(site['texts'])}")
    for slug in site["texts"]:
        tei = etree.parse(HERE / ".build/works" / f"{slug}.xml", etree.XMLParser(collect_ids=False, remove_comments=True))
        for e in tei.xpath("//*[local-name()='note' or local-name()='br']"):  # moved or broken on the page
            e.text, e.tail = f" {e.text or ''}", f" {e.tail or ''}"
        source = words("".join(tei.xpath("//*[local-name()='text']")[0].itertext()))
        article = pages[(SITE / "vaerker" / slug / "index.html").resolve()].xpath("//article")[0]
        skip = "ancestor::*[contains(@class,'altcontent') or @class='note' or @class='fn-number' or @class='fn-back' or self::small]"
        page = words("".join(article.xpath(f".//text()[not({skip})]")))
        if source != page:
            errors.append(f"{slug}: not on page {dict(source - page)}, only on page {dict(page - source)}")


def main():
    site = tomllib.loads((HERE / "site.toml").read_text(encoding="utf-8"))
    files = [f for f in SITE.rglob("*") if f.is_file()]
    pages = {f.resolve(): html.fromstring(f.read_bytes().decode("utf-8")) for f in files if f.suffix == ".html"}
    check_links(pages)
    check_texts(site, pages)
    for f in files:
        if f.suffix not in {".html", ".css", ".svg", ".webp", ""}:
            errors.append(f"unexpected file {f.relative_to(SITE)}")
        if f.suffix in {".html", ".css", ".svg"}:
            for name, pattern in LEAKS.items():
                if m := re.search(pattern, f.read_text(encoding="utf-8")):
                    errors.append(f"{f.relative_to(SITE)}: {name} ({m[0]})")

    css = (SITE / "assets/site.css").read_bytes()
    print(f"{'page':62}{'HTML+CSS':>10}{'gzipped':>10}")
    for f in sorted(f for f in files if f.suffix == ".html"):
        data = f.read_bytes()
        size, packed = len(data) + len(css), len(gzip.compress(data)) + len(gzip.compress(css))
        print(f"{f.parent.relative_to(SITE).as_posix():62}{size / 1024:7.0f} KB{packed / 1024:7.0f} KB")
    print(f"{len(pages)} pages, {sum(f.stat().st_size for f in files) / 1e6:.1f} MB in all")
    for e in errors:
        print("ERROR", e)
    sys.exit(bool(errors))


main()
