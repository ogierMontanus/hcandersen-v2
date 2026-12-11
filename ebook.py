"""Pack a rendered text as an EPUB 3 file."""

import html
import time
import zipfile
from pathlib import Path

from lxml import etree
from lxml.html import fragment_fromstring

from colophon import LOGO, LOGOS, colophon, logo
from pdf import with_label

CONTAINER = """<?xml version="1.0" encoding="utf-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""
esc = html.escape
COLOPHON_CSS = """
.colophon h1, .colophon .by, .colophon .author, .colophon .logo, .colophon .logos { text-align: center; }
.colophon h1 { margin-top: 2em; font-size: 1.8em; font-weight: normal; }
.colophon .author { margin-bottom: 2em; font-size: 1.2em; }
.colophon .logo img { width: 10em; max-width: 60%; margin-top: 1.5em; }
.colophon .small { font-size: 0.8em; }
.colophon .logos img { height: 2.5em; margin: 1em; }
"""


def xhtml(fragment):
    """Ready-made HTML from the TEI header as well-formed XHTML."""
    return etree.tostring(fragment_fromstring(fragment, create_parent="div"), encoding="unicode") if fragment else ""


def write_epub(path, text, pages, css, address, words):
    """pages: a list of (part, title, xhtml). words: the labels in the text's language."""
    title, lang = esc(text["title"]), "en" if text["kind"] == "britishEnglish" else "da"
    name, url = text["licence"]
    c = colophon(text, address)

    def page(heading, body):
        return f"""<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="{lang}" xml:lang="{lang}">
<head><title>{esc(heading)}</title><link rel="stylesheet" type="text/css" href="stylesheet.css"/></head>
<body>
{body}
</body>
</html>"""

    names = [f"text-{i:03}" for i in range(1, len(pages) + 1)]
    nav, open_part = [], ""
    for name_, (part, heading, _) in zip(names, pages):
        if part != open_part:
            nav.append("</ol></li>" * bool(open_part) + f'<li><a href="{name_}.xhtml">{esc(part)}</a><ol>' * bool(part))
            open_part = part
        nav.append(f'<li><a href="{name_}.xhtml">{esc(heading or text["title"])}</a></li>')
    nav.append("</ol></li>" * bool(open_part))

    modified = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(text["modified"]))
    items = "".join(f'<item id="{n}" href="{n}.xhtml" media-type="application/xhtml+xml"/>\n' for n in ["title", *names])
    images = "".join(f'<item id="logo-{i}" href="images/{Path(n).name}" media-type="image/svg+xml"/>\n'
                     for i, (n, _) in enumerate([LOGO, *LOGOS]))
    spine = "".join(f'<itemref idref="{n}"/>' for n in ["title", *names])
    files = {
        "META-INF/container.xml": CONTAINER,
        "OEBPS/content.opf": f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id" xml:lang="{lang}">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="id">{esc(address)}</dc:identifier>
<dc:title>{title}</dc:title>
<dc:creator>H.C. Andersen</dc:creator>
<dc:language>{lang}</dc:language>
<dc:rights>{esc(name)} {esc(url)}</dc:rights>
<meta property="dcterms:modified">{modified}</meta>
</metadata>
<manifest>
<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
<item id="css" href="stylesheet.css" media-type="text/css"/>
{items}{images}</manifest>
<spine>{spine}</spine>
</package>""",
        "OEBPS/nav.xhtml": page(words["contents"], f'<nav epub:type="toc"><h1>{words["contents"]}</h1>\n<ol>\n'
                                + "\n".join(n for n in nav if n) + "\n</ol></nav>"),
        "OEBPS/title.xhtml": page(text["title"], f"""<section class="colophon">
<h1>{title}</h1>
<p class="by">{esc(c["by"])}</p>
<p class="author">H.C. Andersen</p>
{xhtml(c["about"])}
{f'<p>{esc(c["spelling"])}</p>' if c["spelling"] else ""}
<p class="logo"><img src="images/{LOGO[0]}" alt="{LOGO[1]}"/></p>
<div class="small">
<p>{esc(c["source"])} <a href="{esc(c["address"])}">{esc(c["address"])}</a></p>
{xhtml(with_label(c["cite_label"], c["cite"]))}
<p>{esc(c["licence"])}</p>
<p>{esc(c["version"])}</p>
<p>{esc(c["terms"])} <a href="{esc(c["terms_url"])}">{esc(c["terms_url"])}</a></p>
</div>
<p>{esc(c["site"])}</p>
<p class="logos">{"".join(f'<img src="images/{Path(n).name}" alt="{a}"/>' for n, a in LOGOS)}</p>
</section>"""),
        "OEBPS/stylesheet.css": css + COLOPHON_CSS,
    }
    for n, _ in [LOGO, *LOGOS]:
        files[f"OEBPS/images/{Path(n).name}"] = logo(n)
    for name_, (_, heading, body) in zip(names, pages):
        files[f"OEBPS/{name_}.xhtml"] = page(heading or text["title"], body)

    with zipfile.ZipFile(path, "w") as book:
        # The same date in every build, so unchanged books stay identical
        book.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip")
        for file, data in files.items():
            info = zipfile.ZipInfo(file)
            info.compress_type = zipfile.ZIP_DEFLATED
            book.writestr(info, data)
