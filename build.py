#!/usr/bin/env python3
"""Build the Daily site and Atom feed from data/YYYY-MM-DD.json.

Run from anywhere:  python3 build.py
It validates every data file, then regenerates feed.xml, index.html,
archive.html, issues/<date>.html and s/<date>-<slug>.html. Data older than
KEEP_DAYS (relative to the newest data file) is deleted with its pages.

Data file schema (one file per IST date):
{
  "date": "2026-12-11",                       # IST date, matches the file name
  "generated_at": "2026-12-11T02:20:00Z",     # UTC time the issue was written
  "sections": [                               # any subset, in any order
    {
      "slug": "adtech",                       # one of SECTIONS below
      "take": "One opinionated sentence.",    # optional; never for top3, india, build, week
      "table": [                              # markets only, optional: index closes
        {"name": "Nifty 50", "close": "24,512.30", "change": "+0.42%"}
      ],
      "groups": [                             # one or more (build: none)
        {
          "label": "Sub-heading",             # optional
          "items": [
            {
              "tag": "upgrade",               # optional: upgrade | try | read
              "headline": "Short plain headline",
              "summary": "What happened, in one or two factual sentences.",
              "why": "Why it matters or what to do, in one sentence.",   # required except markets/week
              "source": "Digiday",
              "url": "https://..."
            }
          ]
        }
      ],
      "idea": {                               # build (required) and week (required)
        "name": "Idea name",
        "pitch": "One-line pitch.",
        "why_now": "The story that makes it possible.",
        "why_now_url": "https://...",         # optional
        "who": "The specific people who would use it.",
        "gap": "What exists today and why this is still needed.",
        "what": "MVP scope in 2-3 lines.",
        "stack": "Suggested stack.",
        "first_hour": "First thing to do.",   # build
        "saturday": "...", "sunday": "...", "done_when": "..."   # week
      }
    }
  ]
}
"""
import datetime as dt
import html
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent
CFG = json.loads((ROOT / "site.json").read_text())
BASE = CFG["base_url"].rstrip("/")
TITLE = CFG.get("title", "Daily")
KEEP_DAYS = 14
STRICT_FROM = "2026-12-12"  # issues from this date must give every story a summary and a why

# Display order. top3 is the dark band, markets sits in the side column,
# build/week are the closing band; everything else is the main column.
SECTIONS = {
    "top3": "Today in 3",
    "india": "India",
    "markets": "Markets",
    "adtech": "Ad tech",
    "agents": "Agents & dev tools",
    "reads": "Worth reading",
    "releases": "Releases & security",
    "headlines": "Headlines",
    "build": "Build this",
    "week": "Week in review",
}
ORDER = list(SECTIONS)
MAIN = ["india", "adtech", "agents", "reads", "releases", "headlines"]
TAGS = {"upgrade": "Upgrade", "try": "Try", "read": "Read"}
IDEA_FIELDS = [("why_now", "Why now"), ("who", "Who it's for"), ("gap", "Why not existing tools"),
               ("what", "MVP"), ("stack", "Stack"),
               ("first_hour", "First hour"), ("saturday", "Saturday"),
               ("sunday", "Sunday"), ("done_when", "Done when")]

e = lambda s: html.escape(str(s), quote=True)


# ---------- loading and validation ----------

def fail(msg):
    sys.exit(f"build.py: {msg}")


def load():
    days = []
    for p in sorted((ROOT / "data").glob("*.json")):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", p.name):
            continue
        try:
            d = json.loads(p.read_text())
        except json.JSONDecodeError as err:
            fail(f"{p.name}: invalid JSON: {err}")
        validate(p.name, d)
        days.append(d)
    if not days:
        fail("no data files in data/")
    days.sort(key=lambda d: d["date"], reverse=True)
    return days


def validate(name, d):
    if str(d.get("date")) + ".json" != name:
        fail(f"{name}: 'date' must match the file name")
    try:
        dt.datetime.fromisoformat(d["generated_at"].replace("Z", "+00:00"))
    except Exception:
        fail(f"{name}: 'generated_at' must be an ISO UTC time like 2026-12-11T02:20:00Z")
    seen = set()
    for s in d.get("sections", []):
        slug = s.get("slug")
        if slug not in SECTIONS:
            fail(f"{name}: unknown section slug {slug!r}; use one of {ORDER}")
        if slug in seen:
            fail(f"{name}: section {slug!r} appears twice")
        seen.add(slug)
        for g in s.get("groups", []):
            if not g.get("items"):
                fail(f"{name}/{slug}: a group has no items")
            for it in g["items"]:
                for k in ("headline", "source", "url"):
                    if not str(it.get(k, "")).strip():
                        fail(f"{name}/{slug}: item missing {k!r}: {it}")
                if not (str(it.get("summary", "")).strip() or str(it.get("why", "")).strip()):
                    fail(f"{name}/{slug}: item needs 'summary' (and usually 'why'): {it['headline']}")
                if (d["date"] >= STRICT_FROM and slug not in ("markets", "week")
                        and not (str(it.get("summary", "")).strip() and str(it.get("why", "")).strip())):
                    fail(f"{name}/{slug}: item needs both 'summary' and 'why': {it['headline']}")
                if not it["url"].startswith(("http://", "https://")):
                    fail(f"{name}/{slug}: bad url {it['url']!r}")
                if it.get("tag") and it["tag"] not in TAGS:
                    fail(f"{name}/{slug}: unknown tag {it['tag']!r}")
        for row in s.get("table", []):
            if not all(str(row.get(k, "")).strip() for k in ("name", "close", "change")):
                fail(f"{name}/{slug}: table rows need name, close and change: {row}")
        if slug in ("build", "week"):
            idea = s.get("idea")
            if not idea:
                fail(f"{name}/{slug}: needs an 'idea'")
            for k in ("name", "pitch", "why_now", "what", "stack"):
                if not str(idea.get(k, "")).strip():
                    fail(f"{name}/{slug}: idea missing {k!r}")
        if slug != "build" and not s.get("groups") and not s.get("table"):
            fail(f"{name}/{slug}: needs at least one group of items")


def story_key(it):
    """Same story = same article URL (or same headline when the URL is just a site root)."""
    url = re.sub(r"[?#].*$", "", it["url"]).rstrip("/").lower()
    if url.count("/") <= 2:  # e.g. https://www.moneycontrol.com
        return "h:" + re.sub(r"\W+", " ", it["headline"]).strip().lower()
    return "u:" + re.sub(r"^https?://(www\.)?", "", url)


def sections_of(day):
    """Sections in display order, with each story shown once: a story in Today in 3
    is dropped from its own section, and a story is never repeated in a later
    section. Week in review is a recap and keeps its picks, minus today's top 3."""
    by = {s["slug"]: s for s in day.get("sections", [])}
    shown, out = set(), []
    for k in ORDER:
        if k not in by:
            continue
        s = by[k]
        if k == "top3":
            shown.update(story_key(i) for g in s.get("groups", []) for i in g["items"])
            out.append(s)
            continue
        groups = []
        for g in s.get("groups", []):
            items, mine = [], set()
            for it in g["items"]:
                key = story_key(it)
                if key in shown:
                    continue
                items.append(it)
                mine.add(key)
            if k != "week":
                shown.update(mine)
            if items:
                groups.append({**g, "items": items})
        if groups or s.get("table") or s.get("idea"):
            out.append({**s, "groups": groups})
    return out


def nice_date(iso, short=False):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d:%b}" if short else f"{d:%A}, {d.day} {d:%B %Y}"


def items_of(s):
    return [i for g in s.get("groups", []) for i in g["items"]]


def body_text(it):
    """(summary, why) with old-style items (why only) shown as the summary."""
    if it.get("summary"):
        return it["summary"], it.get("why", "")
    return it.get("why", ""), ""


# ---------- web pages ----------

def web_item(it):
    summary, why = body_text(it)
    tag = f'<span class="tag tag-{it["tag"]}">{TAGS[it["tag"]]}</span>' if it.get("tag") else ""
    wim = f'<p class="wim"><b>Why it matters:</b> {e(why)}</p>' if why else ""
    return (f'<article class="it">{tag}<h3 class="hl">{e(it["headline"])}</h3>'
            f'<p class="sum">{e(summary)}</p>{wim}'
            f'<a class="src" href="{e(it["url"])}">{e(it["source"])} ↗</a></article>')


def web_std(s, h="h2"):
    out = [f'<section id="{s["slug"]}" class="sec"><{h} class="lbl">{e(SECTIONS[s["slug"]])}</{h}>']
    if s.get("take"):
        out.append(f'<p class="take">{e(s["take"])}</p>')
    for g in s.get("groups", []):
        if g.get("label"):
            out.append(f'<p class="group">{e(g["label"])}</p>')
        out.extend(web_item(i) for i in g["items"])
    out.append("</section>")
    return "".join(out)


def web_top3(s, h="h2"):
    arts = []
    for n, it in enumerate(items_of(s)[:3], 1):
        summary, why = body_text(it)
        arts.append(f'<article><span class="num">{n:02d}</span><h3>{e(it["headline"])}</h3>'
                    f'<p>{e(summary)}</p><a href="{e(it["url"])}">{e(it["source"])} ↗</a></article>')
    return (f'<section id="top3" class="top3"><{h} class="lbl">Today in 3</{h}>'
            f'<div class="top3-grid">{"".join(arts)}</div></section>')


def web_markets(s, h="h2"):
    out = [f'<section id="markets" class="card"><{h} class="lbl">Markets</{h}>']
    if s.get("take"):
        out.append(f'<p class="card-take">{e(s["take"])}</p>')
    if s.get("table"):
        rows = []
        for r in s["table"]:
            ch = str(r["change"]).strip()
            cls = "neg" if ch.startswith(("-", "−")) else "pos" if ch.startswith("+") else "flat"
            rows.append(f'<tr><th scope="row">{e(r["name"])}</th><td>{e(r["close"])}</td>'
                        f'<td class="{cls}">{e(ch)}</td></tr>')
        out.append('<p class="note">Previous session close</p><table class="mt"><thead><tr>'
                   '<th scope="col">Index</th><th scope="col">Close</th><th scope="col">Change</th>'
                   f'</tr></thead><tbody>{"".join(rows)}</tbody></table>')
    movers = []
    for it in items_of(s):
        summary, why = body_text(it)
        extra = f" {e(why)}" if why else ""
        movers.append(f'<p class="mover"><b>{e(it["headline"])}</b> {e(summary)}{extra} '
                      f'<a class="src" href="{e(it["url"])}">{e(it["source"])} ↗</a></p>')
    if movers:
        out.append(f'<div class="movers">{"".join(movers)}</div>')
    out.append("</section>")
    return "".join(out)


def web_idea(idea, label):
    rows = []
    for k, lab in IDEA_FIELDS:
        if idea.get(k):
            val = e(idea[k])
            if k == "why_now" and idea.get("why_now_url"):
                val += f' <a href="{e(idea["why_now_url"])}">Source ↗</a>'
            rows.append(f"<dt>{lab}</dt><dd>{val}</dd>")
    if idea.get("weekend_plan"):
        rows.append(f"<dt>Plan</dt><dd>{e(idea['weekend_plan'])}</dd>")
    return (f'<article class="idea"><p class="lbl accent">{label}</p><h3>{e(idea["name"])}</h3>'
            f'<p class="pitch">{e(idea["pitch"])}</p><dl>{"".join(rows)}</dl></article>')


def web_band(s, h="h2"):
    if s["slug"] == "build":
        return (f'<section id="build" class="band"><div class="band-row">'
                f'{web_idea(s["idea"], "Build this")}</div></section>')
    lis = "".join(
        f'<li><span class="n">{n}</span><span><b>{e(it["headline"])}.</b> '
        f'{e(body_text(it)[1] or body_text(it)[0])} <a href="{e(it["url"])}">{e(it["source"])} ↗</a></span></li>'
        for n, it in enumerate(items_of(s)[:5], 1))
    return (f'<section id="week" class="band"><p class="lbl">Week in review</p>'
            f'<{h} class="band-title">Five stories that mattered this week</{h}>'
            f'<div class="band-row"><ol class="week">{lis}</ol>'
            f'{web_idea(s["idea"], "Weekend project")}</div></section>')


def render(s, h="h2"):
    if s["slug"] == "top3":
        return web_top3(s, h)
    if s["slug"] == "markets":
        return web_markets(s, h)
    if s["slug"] in ("build", "week"):
        return web_band(s, h)
    return web_std(s, h)


def page(title, body, rel, date_line=""):
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{e(title)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&amp;family=Space+Grotesk:wght@500;600;700&amp;display=swap" rel="stylesheet">
<link rel="stylesheet" href="{rel}assets/style.css">
<link rel="icon" type="image/png" href="{rel}assets/icon.png">
<link rel="apple-touch-icon" href="{rel}assets/icon.png">
<link rel="alternate" type="application/atom+xml" title="{e(TITLE)}" href="{rel}feed.xml">
</head>
<body>
<div class="wrap">
<header class="mast"><a class="brand" href="{rel}index.html">{e(TITLE)}</a>
<div class="mast-r">{f"<span>{e(date_line)}</span>" if date_line else ""}<a href="{rel}archive.html">Archive</a><a href="{rel}feed.xml">RSS</a></div></header>
{body}
<footer class="foot"><span>{e(TITLE)} · written each morning at 7:42 IST</span><span><a href="{rel}archive.html">Archive</a> · <a href="{rel}feed.xml">RSS</a></span></footer>
</div>
</body>
</html>
"""


def issue_body(day):
    secs = {s["slug"]: s for s in sections_of(day)}
    nav = [k for k in ORDER if k in secs and k != "top3"]
    out = ['<nav class="toc" aria-label="Sections">' +
           "".join(f'<a href="#{k}">{e(SECTIONS[k])}</a>' for k in nav) + "</nav>"]
    if "top3" in secs:
        out.append(web_top3(secs["top3"]))
    main = "".join(web_std(secs[k]) for k in MAIN if k in secs)
    side = web_markets(secs["markets"]) if "markets" in secs else ""
    out.append(f'<div class="cols"><main class="main">{main}</main>'
               + (f'<aside class="side">{side}</aside>' if side else "") + "</div>")
    for k in ("build", "week"):
        if k in secs:
            out.append(web_band(secs[k]))
    return "".join(out)


def archive_body(days):
    lis = "".join(f'<li><a href="issues/{d["date"]}.html">{nice_date(d["date"])}</a>'
                  f'<span>{len(sections_of(d))} sections</span></li>' for d in days)
    return f'<section class="archive"><h1>Archive</h1><ul>{lis}</ul></section>'


# ---------- feed ----------

def feed_item(it):
    summary, why = body_text(it)
    tag = f'<small><b>{TAGS[it["tag"]].upper()}</b></small><br>' if it.get("tag") else ""
    wim = f'<p><b>Why it matters:</b> {e(why)}</p>' if why else ""
    return (f'<p>{tag}<b>{e(it["headline"])}</b><br>{e(summary)}</p>{wim}'
            f'<p><a href="{e(it["url"])}">{e(it["source"])} ↗</a></p>')


def feed_content(s, day):
    slug = s["slug"]
    out = []
    if s.get("take"):
        out.append(f"<blockquote><p><i>{e(s['take'])}</i></p></blockquote>")
    if s.get("table"):
        rows = "".join(f'<tr><td>{e(r["name"])}</td><td>{e(r["close"])}</td><td>{e(r["change"])}</td></tr>'
                       for r in s["table"])
        out.append('<table><thead><tr><th align="left">Index</th><th align="left">Close</th>'
                   f'<th align="left">Change</th></tr></thead><tbody>{rows}</tbody></table>')
    for g in s.get("groups", []):
        if g.get("label"):
            out.append(f"<h3>{e(g['label'])}</h3>")
        out.append("<hr>".join(feed_item(i) for i in g["items"]))
    if s.get("idea"):
        idea = s["idea"]
        if slug == "week":
            out.append("<h3>Weekend project</h3>")
        out.append(f"<p><b>{e(idea['name'])}</b><br>{e(idea['pitch'])}</p>")
        for k, label in IDEA_FIELDS:
            if idea.get(k):
                link = (f' <a href="{e(idea["why_now_url"])}">Source ↗</a>'
                        if k == "why_now" and idea.get("why_now_url") else "")
                out.append(f"<p><b>{label}:</b> {e(idea[k])}{link}</p>")
        if idea.get("weekend_plan"):
            out.append(f"<p><b>Plan:</b> {e(idea['weekend_plan'])}</p>")
    out.append(f'<p><small><a href="{BASE}/issues/{day["date"]}.html">Full issue · '
               f'{nice_date(day["date"], short=True)}</a></small></p>')
    return "".join(out)


def summary_of(s):
    if s["slug"] == "top3":
        return " · ".join(i["headline"] for i in items_of(s))
    if s.get("idea"):
        return f'{s["idea"]["name"]}: {s["idea"]["pitch"]}'
    if s.get("take"):
        return s["take"]
    return items_of(s)[0]["headline"] if items_of(s) else SECTIONS[s["slug"]]


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def build_feed(days):
    entries, newest = [], None
    for day in days:
        t0 = dt.datetime.fromisoformat(day["generated_at"].replace("Z", "+00:00"))
        for n, s in enumerate(sections_of(day)):
            t = t0 - dt.timedelta(seconds=n)
            newest = max(newest, t) if newest else t
            title = f'{SECTIONS[s["slug"]]} — {nice_date(day["date"], short=True)}'
            url = f'{BASE}/s/{day["date"]}-{s["slug"]}.html'
            entries.append(f"""  <entry>
    <title>{e(title)}</title>
    <id>urn:daily:{day["date"]}-{s["slug"]}</id>
    <link rel="alternate" type="text/html" href="{url}"/>
    <published>{iso(t)}</published>
    <updated>{iso(t)}</updated>
    <summary>{e(summary_of(s))}</summary>
    <content type="html">{e(feed_content(s, day))}</content>
  </entry>""")
    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>{e(TITLE)}</title>
  <subtitle>Morning digest</subtitle>
  <id>urn:daily:feed</id>
  <link rel="self" type="application/atom+xml" href="{BASE}/feed.xml"/>
  <link rel="alternate" type="text/html" href="{BASE}/"/>
  <icon>{BASE}/assets/icon.png</icon>
  <logo>{BASE}/assets/icon.png</logo>
  <updated>{iso(newest)}</updated>
  <author><name>{e(TITLE)}</name></author>
{chr(10).join(entries)}
</feed>
"""
    ET.fromstring(xml.encode())  # raises if not well-formed
    return xml


# ---------- main ----------

def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def main():
    days = load()
    cutoff = dt.date.fromisoformat(days[0]["date"]) - dt.timedelta(days=KEEP_DAYS - 1)
    keep = [d for d in days if dt.date.fromisoformat(d["date"]) >= cutoff]
    for d in days:
        if d not in keep:
            (ROOT / "data" / f'{d["date"]}.json').unlink()

    for p in list((ROOT / "issues").glob("*.html")) + list((ROOT / "s").glob("*.html")):
        p.unlink()
    for p in list(ROOT.glob("20??-??-??*.html")) + list((ROOT / "assets").glob("s-*.png")):
        p.unlink()  # leftovers from the old layout

    for d in keep:
        short = nice_date(d["date"], short=True)
        write(ROOT / "issues" / f'{d["date"]}.html',
              page(f"{TITLE} — {short}", issue_body(d), "../", nice_date(d["date"])))
        for s in sections_of(d):
            body = (f'<p class="crumb"><a href="../issues/{d["date"]}.html#{s["slug"]}">'
                    f'Full issue · {nice_date(d["date"])}</a></p>'
                    f'<div class="solo">{render(s, "h1")}</div>')
            write(ROOT / "s" / f'{d["date"]}-{s["slug"]}.html',
                  page(f'{SECTIONS[s["slug"]]} — {short}', body, "../", nice_date(d["date"])))

    latest = keep[0]
    write(ROOT / "index.html", page(TITLE, issue_body(latest), "", nice_date(latest["date"])))
    write(ROOT / "archive.html", page(f"{TITLE} — Archive", archive_body(keep), ""))
    write(ROOT / "feed.xml", build_feed(keep))
    print(f"built {len(keep)} issue(s); latest {latest['date']} with "
          f"{len(sections_of(latest))} sections")


if __name__ == "__main__":
    main()
