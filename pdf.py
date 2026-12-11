"""Turn opm's Typst output into a PDF file with a title page."""

import html
import json
import re

import typst
from lxml import etree
from lxml.html import fragment_fromstring

from colophon import LOGO, LOGOS, colophon, logo

TEI = "{http://www.tei-c.org/ns/1.0}"


MARK = "\ue000"  # a character that no text uses
COLUMNS = {f"{TEI}role": 0, f"{TEI}roleDesc": 1, f"{TEI}actor": 2}


def prepare(tree):
    """Adapt places in the TEI tree that opm cannot set properly with Typst."""
    etree.strip_tags(tree, etree.Comment)
    for cast in list(tree.iter(f"{TEI}castList")):
        cast_list(cast)
    for table in tree.iter(f"{TEI}table"):  # all rows need the same number of cells
        rows = [(row, len(row)) for row in table.findall(f"{TEI}row")]
        if table.get("rend") != "textcomments":
            for row, count in rows:
                for _ in range(max(n for _, n in rows) - count):
                    etree.SubElement(row, f"{TEI}cell")
    for note in tree.iter(f"{TEI}note"):  # keep the number and the first line together
        if len(note) and note[0].tag == f"{TEI}p" and not (note.text or "").strip():
            unwrap(note[0])
    for seg in list(tree.iter(f"{TEI}seg")):  # the mark after a commented stanza belongs on its last line
        lines = list(seg.iter(f"{TEI}l", f"{TEI}p"))
        if lines and seg.get("target"):
            etree.SubElement(lines[-1], f"{TEI}seg", target=seg.get("target"))
            unwrap(seg)
    return tree


def unwrap(element):
    """Put the contents of an element in its place."""
    parent, marker = element.getparent(), "{urn:unwrap}this"
    element.tag = marker
    etree.strip_tags(parent, marker)


def cast_list(cast):
    """Set a cast list as plain tables: names, descriptions and actors in a column each."""
    parts, rows = [], []
    etree.strip_tags(cast, f"{TEI}table")

    def lines(elements):
        cell = etree.Element(f"{TEI}cell")
        for e in elements:
            e.tag, e.tail = f"{TEI}p", None
            e.attrib.clear()
            e.set("rend", "noIndent")
            cell.append(e)
        return cell

    def close():
        used = [i for i in range(3) if any(row[i] for row in rows)]
        if rows:
            parts.append(etree.Element(f"{TEI}table"))
            for row in rows:
                etree.SubElement(parts[-1], f"{TEI}row").extend([lines(row[i]) for i in used])
            rows.clear()

    for child in list(cast):
        # Only elements that are not inside another name or description
        people = [e for e in child.iter(*COLUMNS) if not any(a.tag in COLUMNS for a in e.iterancestors())]
        if child.tag in (f"{TEI}castItem", f"{TEI}castGroup"):
            inside = "".join("".join("".join(e.itertext()).split()) for e in people)
            if "".join("".join(child.itertext()).split()) != inside:  # words of its own
                etree.strip_tags(child, *COLUMNS, f"{TEI}choice")
                rows.append([[child], [], []])
                continue
            row = None
            for e in people:
                column = COLUMNS[e.tag]
                if row is None or any(row[column + 1:]) and e.getparent().tag != f"{TEI}choice":
                    row = [[], [], []]
                    rows.append(row)
                row[column].append(e)
        elif child.tag == f"{TEI}row":
            rows.append([[c] for c in child.findall(f"{TEI}cell")[:3]] + [[]] * (3 - len(child)))
        elif child.tag != f"{TEI}pb":
            close()
            if child.tag == f"{TEI}head":
                child.tag = f"{TEI}p"
                child.set("rend", "center")
            child.tail = None
            parts.append(child)
    close()
    for part in parts:
        cast.addprevious(part)
    tail = cast.tail
    cast.getparent().remove(cast)
    if parts:
        parts[-1].tail = tail


def string(text):
    return json.dumps(text, ensure_ascii=False)


def literal(text):
    """Text as a Typst string, so that no character is read as markup."""
    return f"#{string(text)};"


def from_html(fragment):
    """The simple HTML in the TEI headers as Typst."""
    def walk(e):
        inside = literal(" ".join(e.text.split("\n"))) if e.text else ""
        for child in e:
            inside += walk(child) + (literal(" ".join(child.tail.split("\n"))) if child.tail else "")
        if e.tag in ("i", "em"):
            return f"#emph[{inside}]"
        if e.tag == "a" and e.get("href"):
            return f"#link({string(e.get('href'))})[{inside}]"
        if e.tag == "br":
            return "#linebreak()"
        return f"\n\n#par[{inside}]\n\n" if e.tag in ("p", "h2", "h3") else inside
    return walk(fragment_fromstring(fragment, create_parent="div")) if fragment else ""


def with_label(label, cite):
    """The citation, with its label at the start of the first paragraph."""
    return re.sub(r"^\s*<p>", lambda m: f"<p>{html.escape(label)} ", cite, count=1) if cite.lstrip().startswith("<p>") \
        else f"{html.escape(label)} {cite}"


def mark(element, number):
    """Mark the first words of a chapter, so that the contents list can find its page."""
    first = next(e for e in element.iter("{*}*") if (e.text or "").strip())
    first.text = f"{MARK}{number}{MARK}{first.text.lstrip()}"


def make_pdf(source, text, address, words, chapters):
    """chapters: a list of (part, title) for works that need a contents list."""
    # opm marks italics twice, and Typst stops at a mark that spans paragraphs
    source = re.sub(r"(?<!\\)_\]", "]", source.replace("[_", "["))
    lang = "en" if text["kind"] == "britishEnglish" else "da"
    source = re.sub(f"{MARK}(\\d+){MARK}", r"#metadata(none)<chapter-\1>", source)
    rows = "".join(f"({string(part)}, {string(name)}), " for part, name in chapters)
    contents = f"#contents([{words['contents']}], ({rows}))" if chapters else ""
    c = colophon(text, address)

    def svg(name, width):
        return f"image(bytes({string(logo(name))}), width: {width})"

    title = f"""#set document(title: {string(text["title"])}, author: "H.C. Andersen")
#set text(lang: "{lang}")
#page(numbering: none)[
#set par(justify: false, spacing: 0.9em)
#v(1.5cm)
#align(center)[
#text(size: 22pt)[{literal(text["title"])}]

#v(0.3em)
{literal(c["by"])}
#v(0.3em)

#text(size: 13pt)[H.C. Andersen]
]
#v(1.2cm)
{from_html(c["about"])}
{literal(c["spelling"]) if c["spelling"] else ""}
#v(1fr)
#align(center, {svg(LOGO[0], "40mm")})
#v(1cm)
#pagebreak()
#v(1fr)
#[
#set text(size: 8.5pt)
{literal(c["source"])} #link({string(c["address"])})[{literal(c["address"])}]

{from_html(with_label(c["cite_label"], c["cite"]))}

{literal(c["licence"])}

{literal(c["version"])}

{literal(c["terms"])} #link({string(c["terms_url"])})[{literal(c["terms_url"])}]
]
#v(0.6cm)
{literal(c["site"])}
#v(0.5cm)
#align(center, {svg(LOGOS[0][0], "28mm")})
#v(0.3cm)
#grid(columns: (1fr, 1fr), align: (center + horizon, center + horizon), {svg(LOGOS[1][0], "30mm")}, {svg(LOGOS[2][0], "34mm")})
]
#counter(page).update(1)
{contents}
"""
    data, warnings = typst.compile_with_warnings(
        source.replace("// BODY\n", title, 1).encode(), ignore_system_fonts=True, timestamp=text["modified"])
    if warnings:  # Typst leaves out what it cannot place, with no more than a warning
        raise ValueError(f"{text['slug']}.pdf: {warnings[0].message}")
    return data
