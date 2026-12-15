"""Read the TEI files: metadata, versions, chapters and rendering with opm."""

import copy
import io
import json
import os
import re
import zipfile
from collections import defaultdict
from pathlib import Path

from lxml import etree

import pdf

TEI = "{http://www.tei-c.org/ns/1.0}"
NS = {"t": TEI[1:-1]}
XHTML = "{http://www.w3.org/1999/xhtml}"
ID = "{http://www.w3.org/XML/1998/namespace}id"
KINDS = ("originalDanish", "modernDanish", "britishEnglish")
# Divisions that get a page of their own when a long work is split
CHAPTERS = {"chapter", "act", "dedication", "preface"}
# Comments that the TEI files refer to but have lost, from the edition's full volumes.
# A value that starts with # names the right comment in the same file.
LOST = json.loads((Path(__file__).parent / "comments.json").read_text(encoding="utf-8"))
NAMES = {"dedication": "Tilegnelse", "preface": "Forord"}


def parse(path, report=False):
    # Text and commentary sometimes share an xml:id, which lxml would reject
    tree = etree.parse(path, etree.XMLParser(collect_ids=False))
    # dfnStart marks the point where a long commented passage begins. If it
    # encloses words by mistake, the ODD would drop them; treat it as ordinary.
    for seg in tree.iterfind(f".//{TEI}seg[@type='dfnStart']"):
        if "".join(seg.itertext("*")).strip():
            del seg.attrib["type"]
    for inner in tree.xpath("//t:seg[@type='dfnEnd' and not(normalize-space())]/t:seg", namespaces=NS):
        inner.getparent().addprevious(inner)  # two passages that end together
    for choice in tree.xpath("//t:choice[t:seg][not(@type)]", namespaces=NS):
        choice.set("type", "unison")  # words sung at the same time, as marked elsewhere
    # Corrections name the right words as lem, but a few have them as a reading
    for reading in tree.xpath("//t:app[not(t:lem)]/t:rdg[@wit='HCAC']", namespaces=NS):
        reading.tag = f"{TEI}lem"
    missing = complete_comments(tree, LOST.get(Path(path).stem, {}))
    if missing and report:
        print(f"  {Path(path).stem}: no comment on", *missing, sep="\n    ")
    return tree


def complete_comments(tree, lost):
    """Connect the words with comments that the file refers to in an irregular way, or that were lost from it.

    Words that have no comment at all keep their text. They are returned as a list.
    """
    rows = {r.get(ID) for r in tree.iter(f"{TEI}row") if r.get(ID)
            and "".join(r.xpath("t:cell[@type='data-definition']//text()", namespaces=NS)).strip()}
    table = etree.SubElement(tree.getroot(), f"{TEI}table", rend="textcomments")
    missing, starts = [], []
    for seg in tree.findall(f"{TEI}text//{TEI}seg"):
        if seg.getparent().tag == f"{TEI}choice":
            continue  # sung at the same time, not commented
        kind, target, anchor = seg.get("type"), seg.get("target", "").strip(), seg.find(f"{TEI}anchor")
        start = starts.pop() if kind == "dfnEnd" and starts else ""
        if not target and anchor is not None:  # the reference sits one level too deep
            target = anchor.get("target", "")
        known = lost.get(target, "")
        if known.startswith("#"):
            target = known[1:]
        if target not in rows and start in rows:
            target = start  # the end of a passage has the same comment as its start
        if target not in rows and (words := known or copied_comment(seg)):
            words = words.replace("<i>", '<hi rend="italic">').replace("</i>", "</hi>")
            row = etree.fromstring(f'<row xmlns="{TEI[1:-1]}"><cell type="data-definition">{words}</cell></row>')
            target = target or f"txtcmnt-copy-{len(table)}"
            row.set(ID, target)
            table.append(row)
            rows.add(target)
        if kind == "dfnStart":
            starts.append(target)
        if target in rows:
            seg.set("target", target)
        else:
            missing.append(f"{target} {plain(seg) or kind}")
            seg.tag = "no-comment"
    etree.strip_tags(tree, "no-comment")
    return missing


def copied_comment(seg):
    """The copy of a comment that an earlier conversion left in XML comments beside the word."""
    nodes = list(seg)
    if seg.get("type") == "dfnStart":  # here the copy follows the mark
        nodes = list(seg.itersiblings())
    notes = [n.text for n in nodes[:3] if n.tag is etree.Comment]
    if len(notes) < 2 or not notes[0].startswith("DATA-TERM:"):
        return ""
    return notes[1].removeprefix("DATA-DEFINITION:").strip()


def plain(element):
    """The text of an element without notes, on one line."""
    return " ".join("".join(element.xpath(".//text()[not(ancestor::t:note)]", namespaces=NS)).split())


def read_header(path):
    tree = parse(path)

    def text(xpath):
        return " ".join(tree.xpath(f"string(({xpath})[1])", namespaces=NS).split())

    licence = tree.xpath("(//t:availability/*)[1]", namespaces=NS)[0]
    body = tree.find(f"{TEI}text")
    ids = defaultdict(list)
    for e in body.iter():
        if e.get(ID):
            ids[e.get(ID)].append(e)

    def own(element):
        """Whether the id leads to this element: no other poem uses it (a poem and its first line may share one)."""
        return all(e is element or e in element.iterancestors() or element in e.iterancestors() for e in ids[element.get(ID)])

    def anchor(element):
        """The element's id, or where other poems use it too, the first id inside it that is its own."""
        return next((e.get(ID) for e in element.iter() if e.get(ID) and own(e)), element.get(ID))
    return {
        "slug": path.stem,
        "title": text("//t:titleStmt/t:title"),
        "year": text("//t:creation/t:date"),
        "genre": text("//t:textClass/t:catRef/@target").lstrip("#"),
        "themes": sorted({" ".join(t.split()) for t in tree.xpath(
            "//t:textClass//t:keywords//t:term/text()", namespaces=NS) if t.strip()}),
        "incipit": text("//t:xenoData/t:incipit"),
        "minutes": text("//t:xenoData/t:readingTime"),
        "popularity": int(text("//t:xenoData/t:popularity") or 0),
        "image": text("//t:xenoData/t:idno[@type='image']"),
        "about": text("//t:xenoData/t:bibl"),  # both hold ready-made HTML
        "cite": text("//t:xenoData/t:cite"),
        "version": text("//t:publicationStmt/t:idno[starts-with(@type, 'version')]"),
        "licence": (" ".join((licence.text or "").split()),
                    licence.get("target") or "https://creativecommons.org/licenses/by-nc-sa/4.0/"),
        "versions": {n.get("type"): n.get("target") for n in tree.xpath(
            "//t:teiHeader//t:notesStmt/t:note[@target]", namespaces=NS) if n.get("type") in KINDS},
        "sections": [(d.get(ID), plain(d.find(f"{TEI}head"))) for d in body.iter(f"{TEI}div")
                     if d.get(ID) and d.find(f"{TEI}head") is not None and d.get("type") != "work"],
        # Poems inside a work (floatingText) with a title of their own, not a bare number
        "poem_titles": [(anchor(f), plain(h[0])) for f in body.iter(f"{TEI}floatingText") if f.get(ID)
                        and (h := f.xpath("t:head[not(@subtype='numbersOnly')][not(@type='sub')]", namespaces=NS))],
        # The first line of each poem, also those without a title: corresp holds it without the closing comma
        "first_lines": [(anchor(l), " ".join((l.get("corresp") or plain(l)).split()))
                        for l in body.xpath(".//t:l[@subtype='firstline'][@xml:id]", namespaces=NS)],
        "words": len("".join(body.itertext()).split()),
        "section_words": {d.get(ID): len("".join(d.itertext()).split()) for d in body.iter(f"{TEI}div") if d.get(ID)},
        "modified": int(path.stat().st_mtime),
    }


def link_versions(texts):
    """Make every text point to all versions of its work. Returns problems found."""
    problems = []
    names = {s.lower(): s for s in texts}

    def resolve(target):
        return names.get(re.sub(r"(\.xml)+$", "", target or "").lower())

    groups = {}
    for slug, text in texts.items():
        found = {k: s for k, t in text["versions"].items() if (s := resolve(t))}
        if found.get("originalDanish") == slug:
            groups[slug] = found
        text["versions"] = found
    for slug, text in texts.items():
        group = next((g for g in groups.values() if slug in g.values()), None)
        if group is None:
            kind = next((k for k, s in text["versions"].items() if s == slug), None)
            original = groups.get(text["versions"].get("originalDanish"))
            problems.append(f"{slug}: not listed as a version by its original")
            if kind and original and kind not in original:
                original[kind] = slug
                group = original
            else:
                group = {kind or "originalDanish": slug}
        text["versions"] = {k: group[k] for k in KINDS if k in group}
        text["kind"] = next(k for k, s in group.items() if s == slug)
    return problems


# --- Chapters ---------------------------------------------------------------

def chapters(tree):
    """Divide a long text into pages: a list of (id, part, title, set of nodes)."""
    body = tree.find(f"{TEI}text")
    labels = {c.get("ref", "").lstrip("#"): " ".join("".join(c.itertext()).split())
              for c in tree.iter(f"{TEI}cell") if c.get("ref")}

    def is_page(e):
        return e.tag == f"{TEI}div" and e.get("type") in CHAPTERS and e.get(ID)

    def holds_page(e):
        return any(is_page(d) for d in e.iter(f"{TEI}div") if d is not e)

    def label(div):
        heads = [h for h in (plain(h) for h in div.findall(f"{TEI}head")) if h]
        title = ". ".join(h.rstrip(".") for h in heads) or labels.get(div.get(ID), "")
        return title or NAMES.get(div.get("type"), "")

    pages, waiting = [], []

    def walk(element, part):
        for child in element:
            if not isinstance(child.tag, str):
                continue
            if is_page(child):
                title = label(child) or " ".join(plain(child).split()[:6]) + " …"
                pages.append((child.get(ID), part, title, {*waiting, child}))
                waiting.clear()
            elif holds_page(child):
                top = child.tag == f"{TEI}div" and child.get("type") != "work"
                walk(child, label(child) or part if top else part)
            elif child.tag == f"{TEI}div" and child.get("type") == "workPart" and child.get(ID):
                pages.append((child.get(ID), part, label(child), {*waiting, child}))
                waiting.clear()
            else:
                waiting.append(child)  # title pages and the like open the next page

    walk(body, "")
    pages[-1][3].update(waiting)
    return pages


def only(tree, keep, everything):
    """A copy of the tree without the nodes that belong to other pages."""
    paths = [tree.getpath(n) for n in everything - keep]
    new = copy.deepcopy(tree)
    for node in [new.xpath(p, namespaces=NS)[0] for p in paths]:
        node.getparent().remove(node)
    return new


# --- Rendering --------------------------------------------------------------

_project = None


def start():
    """Load opm once in each process, with the settings in opm.toml."""
    global _project
    from opm import Project
    _project = Project.load()


def start_worker(folder):
    """As start(), for processes that run side by side."""
    import opm.resources
    start()
    # opm copies its own stylesheets to one shared folder for every text, and
    # the processes would lock them for each other. Give each its own folder.
    own = Path(folder) / str(os.getpid())
    opm.resources.user_opm_cache_dir = lambda: own


def stylesheets():
    """The styles that belong to opm's output: for the site and for e-books."""
    from opm.resources import ensure_packaged_odd_dir
    sample = etree.fromstring(f'<TEI xmlns="{TEI[1:-1]}"><text><body><p/></body></text></TEI>')
    book = zipfile.ZipFile(io.BytesIO(_project.transform(sample.getroottree(), mode="epub")))
    css = next(n for n in book.namelist() if n.endswith(".css"))
    # opm's general styles would set all speakers, stage directions and
    # highlighted words in italics. The edition has its own rules for them.
    general = (ensure_packaged_odd_dir() / "tp.css").read_text(encoding="utf-8").strip()
    out = []
    for sheet in (_project.module("web").ODD_GENERATED_CSS, book.read(css).decode("utf-8")):
        if general not in sheet:
            raise SystemExit("opm's general styles have changed. Update stylesheets() in texts.py.")
        sheet = re.sub(r"/\*.*?\*/", "", sheet.replace(general, ""), flags=re.S)
        out.append(re.sub(r"\n\s*\n+", "\n", sheet))
    return out


def render(path, split, header, address, words):
    """Render one text. Returns its address, its pages (id, part, title, web HTML and e-book XHTML) and its PDF."""
    tree = parse(path, report=True)
    if split:
        pages = chapters(tree)
        everything = set().union(*(p[3] for p in pages))
        parts = [(i, part, title, only(tree, nodes, everything)) for i, part, title, nodes in pages]
    else:
        parts = [(None, "", "", tree)]
    pages = [(i, part, title, _project.transform(t, mode="web", xpath="//text"), ebook_chapter(t))
             for i, part, title, t in parts]
    if split:
        for number, (i, *_, nodes) in enumerate(chapters(tree)):
            pdf.mark(next(n for n in nodes if n.get(ID) == i), number)
    source = _project.transform(pdf.prepare(tree), mode="typst", xpath="//text")
    return header["slug"], pages, pdf.make_pdf(source, header, address, words, [p[1:3] for p in pages] if split else [])


def ebook_chapter(tree):
    """opm's e-book output as one piece of valid XHTML."""
    book = zipfile.ZipFile(io.BytesIO(_project.transform(tree, mode="epub")))
    package = etree.fromstring(book.read("OEBPS/content.opf"))
    files = {i.get("id"): i.get("href") for i in package.iter("{*}item")}
    out = []
    for name in [files[i.get("idref")] for i in package.iter("{*}itemref")]:
        if name == "title.xhtml":
            continue
        body = etree.fromstring(book.read(f"OEBPS/{name}")).find(f"{XHTML}body")
        for e in body.iterdescendants("{*}body", "{*}title"):
            e.tag = f"{XHTML}div"
        for e in body.iterdescendants("{*}td"):  # comments come from table cells
            if e.getparent().tag != f"{XHTML}tr":
                e.tag = f"{XHTML}span"
        for e in body.iterdescendants("{*}a"):  # all parts end up in one file
            e.set("href", re.sub(r"^[^/:#]+\.xhtml#", "#", e.get("href", "")))
        out += [etree.tostring(e, encoding="unicode") for e in body]
    return "\n".join(out)
