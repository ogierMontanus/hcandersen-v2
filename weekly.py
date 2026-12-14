"""Ugens udvalg: texts on the front page that follow the calendar.

weekly.toml names the texts and when they fit. For each week, Monday to Sunday, the texts whose
window touches the week form a pool. One of them is the main text, picked at random but the same
for the whole week; up to five others are further reading. The weeks are worked out here, five
years ahead, and assets/weekly.js shows the one of the visitor's own date. A [[day]] text is
shown only on its day.
"""

import datetime
import html
import json
import random
import re
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).parent
WORDS_A_MINUTE = 200  # the rate of the reading times in the TEI headers
LONG = 30  # minutes; at most one longer text a week, travel accounts apart
ALL_YEAR = ("01-01", "12-31")  # texts that fit all year only fill weeks that have few texts of their own
FEW = 4
FURTHER = 5
TALES = 2
YEARS = 5
GENRE = {"tale": "eventyr", "poem": "digt", "travelAccount": "rejseberetning", "mix": "blanding",
         "novel": "roman", "play": "skuespil", "autobiography": "selvbiografi"}
esc = html.escape


def load(texts, short, partial=False, path=HERE / "weekly.toml"):
    """The texts of weekly.toml, each with what the page shows of it.

    texts are the build's texts by web address, short the short addresses of site.toml.
    With partial, texts that are not built are left out; otherwise they stop the build."""
    config = tomllib.loads(path.read_text(encoding="utf-8"))
    entries, problems = [], []

    def entry(item, address, **more):
        for key in ("from", "to", "date"):
            if key in item and not re.fullmatch(r"(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])", item[key]):
                problems.append(f"{address}: {key} must be month-day, such as 12-24")
        slug, _, anchor = address.partition("#")
        slug = short.get(slug, slug)
        text = texts.get(slug)
        if text is None or (anchor and anchor not in text["section_words"]):
            if not partial or (text is not None and anchor):
                problems.append(f"{address}: no such text or section")
            return
        if anchor:
            title = dict(text["sections"]).get(anchor) or text["title"]
            minutes = round(text["section_words"][anchor] / WORDS_A_MINUTE)
        else:
            title = text["title"]
            minutes = int(text["minutes"]) if text["minutes"].isdigit() else round(text["words"] / WORDS_A_MINUTE)
        entries.append({
            "slug": slug, "anchor": anchor, "title": item.get("title", title), "within": text["title"] if anchor else "",
            "genre": text["genre"], "minutes": max(minutes, 1), "incipit": "" if anchor else text["incipit"],
            "reason": item.get("reason", ""), "weight": float(item.get("weight", 1)),
            "window": (item["from"], item["to"]) if "from" in item else None, "date": item.get("date"),
            "no_tale_limit": item.get("no_tale_limit", False), "text": text, **more})

    for item in config.get("text", []):
        entry(item, item["address"])
    for item in config.get("theme", []):
        for slug, text in sorted(texts.items()):
            if (text["kind"] == "originalDanish" and item["theme"] in text["themes"]
                    and text["genre"] == item.get("genre", text["genre"]) and slug not in item.get("except", [])):
                entry(item, slug)
    for item in config.get("day", []):
        entry(item, item["address"])
    if problems:
        sys.exit("weekly.toml: " + "; ".join(problems))
    return entries


def inside(day, window):
    start, end = window
    return start <= day <= end if start <= end else day >= start or day <= end


def chance(e):
    """How likely a text is to be the main text."""
    return e["weight"] * (0.25 if e["minutes"] > LONG and e["genre"] != "travelAccount" else 1)


def is_long(e):
    return e["minutes"] > LONG and e["genre"] != "travelAccount"


def pick(entries, pool, rng):
    """The main text and the further reading of one week, as numbers in entries."""
    main = rng.choices(pool, [chance(entries[n]) for n in pool])[0]
    # A random order in which texts of more weight tend to come first
    order = sorted((n for n in pool if n != main), key=lambda n: rng.random() ** (1 / chance(entries[n])), reverse=True)
    chosen = [main]

    def fits(n, few=False):
        e, picked = entries[n], [entries[c] for c in chosen]
        if e["genre"] == "tale" and not e["no_tale_limit"] and sum(
                p["genre"] == "tale" and not p["no_tale_limit"] for p in picked) >= TALES:
            return False
        if e["window"] == ALL_YEAR and not few:
            return False
        return not (is_long(e) and any(map(is_long, picked)))

    if entries[main]["genre"] != "poem":
        chosen += [n for n in order if entries[n]["genre"] == "poem" and fits(n)][:1]
    for n in order:
        if len(chosen) > FURTHER:
            break
        if n not in chosen and fits(n):
            chosen.append(n)
    for n in order:  # a week with few texts of its own gets some of those that fit all year
        if len(chosen) < FEW and n not in chosen and fits(n, few=True):
            chosen.append(n)
    return chosen


def week_key(year, week):
    return f"{year}-W{week:02}"


def weeks(entries, first_year, years=YEARS):
    """The texts of each ISO week from the first year on, by keys such as 2026-W51."""
    out = {}
    for year in range(first_year, first_year + years):
        for week in range(1, datetime.date(year, 12, 28).isocalendar().week + 1):
            days = [datetime.date.fromisocalendar(year, week, d).strftime("%m-%d") for d in range(1, 8)]
            pool, seen = [], set()
            for n, e in enumerate(entries):
                if e["window"] and any(inside(d, e["window"]) for d in days) and (e["slug"], e["anchor"]) not in seen:
                    seen.add((e["slug"], e["anchor"]))
                    pool.append(n)
            if pool:
                out[week_key(year, week)] = pick(entries, pool, random.Random(week_key(year, week)))
    return out


def days(entries):
    """The [[day]] texts by month-day."""
    out = {}
    for n, e in enumerate(entries):
        if e["date"]:
            out.setdefault(e["date"], []).append(n)
    return out


def facts(e):
    within = f" i »{esc(e['within'])}«" if e["within"] else ""
    return f'<span class="facts">{GENRE.get(e["genre"], e["genre"])}{within} · {e["minutes"]} min. læsning</span>'


def card(n, e, link, picture):
    return (f'<article class="card" data-n="{n}">{picture(e["text"])}\n'
            f'<h3><a href="{link(e["slug"], e["anchor"])}">{esc(e["title"])}</a></h3>\n'
            f'<p>{facts(e)}</p>\n<p class="reason">{esc(e["reason"])}</p>\n'
            + (f"<p>{esc(e['incipit'])}</p>\n" if e["incipit"] else "") + "</article>")


def item(n, e, link):
    label = '<span class="kicker">På denne dag</span> ' if e["date"] else ""
    reason = f"<p>{esc(e['reason'])}</p>" if e["reason"] else ""
    return (f'<li data-n="{n}"{" class=\"day\"" * bool(e["date"])}>{label}'
            f'<a href="{link(e["slug"], e["anchor"])}">{esc(e["title"])}</a> {facts(e)}{reason}</li>')


def render(entries, link, picture, today=None):
    """The section of the front page. Without scripts it shows the week of the build.

    link(slug, anchor) gives the address of a text, picture(text) its picture."""
    today = today or datetime.date.today()
    year, week, _ = today.isocalendar()
    picked, by_day = weeks(entries, year), days(entries)
    key = week_key(year, week)
    shown = picked.get(key)
    used = sorted({n for ns in picked.values() for n in ns})
    main, *further = shown or [None]
    body = (f'<div class="weekly-body" data-week="{key}">\n'
            + (card(main, entries[main], link, picture) + "\n" if main is not None else "")
            + '<div class="further">\n<h3>Mere at læse</h3>\n<ul>\n'
            + "\n".join(item(n, entries[n], link) for n in further) + "\n</ul>\n</div>\n</div>")
    # Every text the script may show; a template is not shown and loads no pictures
    template = ("<template id=\"weekly-texts\">\n"
                + "\n".join(card(n, entries[n], link, picture) for n in used) + "\n"
                + "\n".join(item(n, entries[n], link) for n in sorted({*used, *[n for ns in by_day.values() for n in ns]}))
                + "\n</template>")
    data = json.dumps({"weeks": picked, "days": by_day}, separators=(",", ":"))
    return (f'<section class="weekly">\n<p class="kicker">Uge {week}</p>\n<h2>Ugens udvalg</h2>\n{body}\n{template}\n'
            f'<script type="application/json" id="weekly-data">{data}</script>\n'
            '<script src="{root}assets/weekly.js"></script>\n</section>')
