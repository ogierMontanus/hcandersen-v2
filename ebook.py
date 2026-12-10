"""Pack a rendered text as an EPUB 3 file."""

import html
import time
import zipfile

from lxml import etree
from lxml.html import fragment_fromstring

CONTAINER = """<?xml version="1.0" encoding="utf-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""
esc = html.escape


def xhtml(fragment):
    """Ready-made HTML from the TEI header as well-formed XHTML."""
    return etree.tostring(fragment_fromstring(fragment, create_parent="div"), encoding="unicode") if fragment else ""


def write_epub(path, text, pages, css, address, words):
    """pages: a list of (part, title, xhtml). words: the labels in the text's language."""
    title, lang = esc(text["title"]), "en" if text["kind"] == "britishEnglish" else "da"
    name, url = text["licence"]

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
{items}</manifest>
<spine>{spine}</spine>
</package>""",
        "OEBPS/nav.xhtml": page(words["contents"], f'<nav epub:type="toc"><h1>{words["contents"]}</h1>\n<ol>\n'
                                + "\n".join(n for n in nav if n) + "\n</ol></nav>"),
        "OEBPS/title.xhtml": page(text["title"], f"""<h1>{title}</h1>
<p>H.C. Andersen</p>
{xhtml(text["about"])}
{xhtml(text["cite"])}
<p>{words["licence"]}: <a href="{esc(url)}">{esc(name)}</a></p>
<p><a href="{esc(address)}">{esc(address)}</a></p>"""),
        "OEBPS/stylesheet.css": css,
    }
    for name_, (_, heading, body) in zip(names, pages):
        files[f"OEBPS/{name_}.xhtml"] = page(heading or text["title"], body)

    with zipfile.ZipFile(path, "w") as book:
        # The same date in every build, so unchanged books stay identical
        book.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip")
        for file, data in files.items():
            info = zipfile.ZipInfo(file)
            info.compress_type = zipfile.ZIP_DEFLATED
            book.writestr(info, data)
