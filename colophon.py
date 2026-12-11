"""The title page and colophon of the e-books and PDF files.

After the specification of 21 March 2024 (kolofon_epub-pdf/colophone.docx): title, author,
first printing and spelling, the site's logo, where the file comes from, recommended citation,
licence, version, terms of use, who made the site and their logos.
"""

import re
import time
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"
LOGO = ("logo.svg", "hcandersen.dk")
LOGOS = [("colophon/sdu.svg", "Syddansk Universitet"), ("colophon/hca-hus.svg", "H.C. Andersens Hus"),
         ("colophon/kulturministeriet.svg", "Kulturministeriet")]
MONTHS = {
    "da": "januar februar marts april maj juni juli august september oktober november december".split(),
    "en": "January February March April May June July August September October November December".split(),
}
WORDS = {
    "da": {
        "by": "af",
        "originalDanish": "Vi har i denne version bibeholdt den originale stavemåde.",
        "also": "Der findes også en version med moderniseret stavemåde.",
        "source": "Filen er hentet fra",
        "cite": "Anbefalet henvisning:",
        "version": "Version {} fra {}.",
        "terms": "For nærmere oplysninger om licensen og vilkår for brug, se",
        "site": "Hcandersen.dk er skabt af H.C. Andersen Centret ved Syddansk Universitet i samarbejde med Museum Odense "
                "og med bidrag fra Det Danske Sprog- og Litteraturselskab. Sitet blev udviklet med støtte fra Kulturministeriet.",
    },
    "en": {
        "by": "by",
        "source": "This file was downloaded from",
        "cite": "Recommended citation:",
        "version": "Version {} of {}.",
        "terms": "For more information about the licence and terms of use, see",
        "site": "Hcandersen.dk was created by the Hans Christian Andersen Centre at the University of Southern Denmark "
                "in collaboration with Museum Odense and with contributions from the Danish Society for Language and "
                "Literature. The site was developed with support from the Danish Ministry of Culture.",
    },
}


def logo(name):
    return (ASSETS / name).read_text(encoding="utf-8")


def first_paragraph(fragment):
    m = re.match(r"\s*(<p>.*?</p>)", fragment, re.S)
    return m[1] if m else fragment


def colophon(text, address):
    """The parts of the title page and colophon, as plain text (cite and about are ready-made HTML)."""
    lang = "en" if text["kind"] == "britishEnglish" else "da"
    words = WORDS[lang]
    day = time.gmtime(text["modified"])
    date = (f"{day.tm_mday}. {MONTHS[lang][day.tm_mon - 1]} {day.tm_year}" if lang == "da"
            else f"{day.tm_mday} {MONTHS[lang][day.tm_mon - 1]} {day.tm_year}")
    spelling = ""  # the modernised and English versions say it in their own notes
    if text["kind"] == "originalDanish" and "stavemåde" not in text["about"]:
        spelling = words["originalDanish"] + (" " + words["also"] if "modernDanish" in text["other_versions"] else "")
    name, url = text["licence"]
    return {
        "by": words["by"],
        "about": text["about"],
        "spelling": spelling,
        "source": words["source"],
        "address": address,
        "cite_label": words["cite"],
        "cite": first_paragraph(text["cite"]),  # later ones repeat the licence
        "licence": name if name.endswith(".") else f"{name}.",
        "version": words["version"].format(text["version"] or "1.0", date),
        "terms": words["terms"],
        "terms_url": url,
        "site": words["site"],
    }
