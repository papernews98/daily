#!/usr/bin/env python3
"""Build the Daily site and Atom feed from data/YYYY-MM-DD.json.

Run from anywhere:  python3 build.py
It validates every data file, then regenerates feed.xml, index.html,
issues/<date>.html and s/<date>-<slug>.html. Data older than KEEP_DAYS
(relative to the newest data file) is deleted along with its pages.

Data file schema (one file per IST date):
{
  "date": "2026-12-11",                       # IST date, matches the file name
  "generated_at": "2026-12-11T02:20:00Z",     # UTC time the issue was written
  "sections": [                               # any subset, in any order
    {
      "slug": "adtech",                       # one of SECTIONS below
      "take": "One opinionated line.",        # optional; omit for top3/build/week
      "groups": [                             # one or more
        {
          "label": "US",                      # optional sub-heading
          "items": [
            {
              "tag": "upgrade",               # optional: upgrade | try | read
              "headline": "Short plain headline",
              "why": "One sentence on why it matters.",
              "source": "Digiday",
              "url": "https://..."
            }
          ]
        }
      ],
      "idea": {                               # only for build and week
        "name": "Idea name",
        "pitch": "One-line pitch.",
        "why_now": "The story that makes it possible.",
        "why_now_url": "https://...",         # optional
        "what": "MVP scope in 2-3 lines.",
        "stack": "Suggested stack.",
        "first_hour": "First thing to do.",
        "weekend_plan": "Sat: ... Sun: ... Done when ..."   # optional, week only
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

# slug: (title, accent colour)
SECTIONS = {
    "top3": ("Today in 3", "#b45309"),
    "adtech": ("Ad tech", "#7c3aed"),
    "agents": ("Agents & dev tools", "#0f766e"),
    "releases": ("Releases & security", "#be123c"),
    "reads": ("Worth reading", "#1d4ed8"),
    "markets": ("Markets", "#15803d"),
    "india": ("India", "#c2410c"),
    "headlines": ("Headlines", "#475569"),
    "build": ("Build this", "#a21caf"),
    "week": ("Week in review", "#4338ca"),
}
ORDER = list(SECTIONS)
TAGS = {"upgrade": "Upgrade", "try": "Try", "read": "Read"}
IDEA_FIELDS = [("why_now", "Why now"), ("what", "What it does"), ("stack", "Stack"),
               ("first_hour", "First hour"), ("weekend_plan", "Weekend plan")]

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
    if d.get("date") + ".json" != name:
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
                for k in ("headline", "why", "source", "url"):
                    if not str(it.get(k, "")).strip():
                        fail(f"{name}/{slug}: item missing {k!r}: {it}")
                if not it["url"].startswith(("http://", "https://")):
                    fail(f"{name}/{slug}: bad url {it['url']!r}")
                if it.get("tag") and it["tag"] not in TAGS:
                    fail(f"{name}/{slug}: unknown tag {it['tag']!r}")
        if slug in ("build", "week"):
            idea = s.get("idea")
            if slug == "build" and not idea:
                fail(f"{name}/build: needs an 'idea'")
            if idea:
                for k in ("name", "pitch", "why_now", "what", "stack", "first_hour"):
                    if not str(idea.get(k, "")).strip():
                        fail(f"{name}/{slug}: idea missing {k!r}")
        elif not s.get("groups"):
            fail(f"{name}/{slug}: needs at least one group of items")


def sections_of(day):
    by = {s["slug"]: s for s in day.get("sections", [])}
    return [by[k] for k in ORDER if k in by]


def nice_date(iso, short=False):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d:%b}" if short else f"{d:%A}, {d.day} {d:%B %Y}"


# ---------- web pages ----------

def web_item(it):
    tag = f'<span class="tag tag-{it["tag"]}">{TAGS[it["tag"]]}</span>' if it.get("tag") else ""
    return (f'<li class="item">{tag}<p class="hl">{e(it["headline"])}</p>'
            f'<p class="why">{e(it["why"])} <a class="src" href="{e(it["url"])}">{e(it["source"])}&nbsp;↗</a></p></li>')


def web_idea(idea):
    rows = []
    for k, label in IDEA_FIELDS:
        if idea.get(k):
            val = e(idea[k])
            if k == "why_now" and idea.get("why_now_url"):
                val += f' <a class="src" href="{e(idea["why_now_url"])}">source&nbsp;↗</a>'
            rows.append(f"<dt>{label}</dt><dd>{val}</dd>")
    return (f'<div class="idea"><p class="idea-name">{e(idea["name"])}</p>'
            f'<p class="pitch">{e(idea["pitch"])}</p><dl>{"".join(rows)}</dl></div>')


def web_section_body(s):
    out = []
    if s.get("take"):
        out.append(f'<p class="take">{e(s["take"])}</p>')
    for g in s.get("groups", []):
        if g.get("label"):
            out.append(f'<p class="group">{e(g["label"])}</p>')
        out.append('<ul class="items">' + "".join(web_item(i) for i in g["items"]) + "</ul>")
    if s.get("idea"):
        if s["slug"] == "week":
            out.append('<p class="group">Weekend project</p>')
        out.append(web_idea(s["idea"]))
    return "".join(out)


def web_section(s, heading="h2"):
    title, color = SECTIONS[s["slug"]]
    return (f'<section id="{s["slug"]}" style="--accent:{color}">'
            f'<{heading} class="sec-title">{e(title)}</{heading}>{web_section_body(s)}</section>')


def page(title, body, rel, desc=""):
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<meta name="color-scheme" content="light dark">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="stylesheet" href="{rel}assets/style.css">
<link rel="icon" type="image/png" href="{rel}assets/icon.png">
<link rel="apple-touch-icon" href="{rel}assets/icon.png">
<link rel="alternate" type="application/atom+xml" title="{e(TITLE)}" href="{rel}feed.xml">
</head>
<body>
<header class="masthead"><a class="brand" href="{rel}index.html">{e(TITLE)}</a><a class="feedlink" href="{rel}feed.xml">RSS</a></header>
<main>
{body}
</main>
<footer class="foot"><a href="{rel}index.html">Latest</a> · <a href="{rel}feed.xml">RSS feed</a></footer>
</body>
</html>
"""


def issue_body(day, rel):
    secs = sections_of(day)
    nav = "".join(f'<a href="#{s["slug"]}" style="--accent:{SECTIONS[s["slug"]][1]}">{e(SECTIONS[s["slug"]][0])}</a>'
                  for s in secs)
    return (f'<div class="issue-head"><p class="kicker">Issue</p><h1>{nice_date(day["date"])}</h1></div>'
            f'<nav class="toc">{nav}</nav>' + "".join(web_section(s) for s in secs))


def archive_list(days, rel):
    lis = "".join(f'<li><a href="{rel}issues/{d["date"]}.html">{nice_date(d["date"])}</a>'
                  f'<span>{len(sections_of(d))} sections</span></li>' for d in days)
    return f'<section class="archive"><h2 class="sec-title">Archive</h2><ul>{lis}</ul></section>'


# ---------- feed ----------

def feed_item(it):
    tag = f'<small><b>{TAGS[it["tag"]].upper()}</b></small><br>' if it.get("tag") else ""
    return (f'<p>{tag}<b>{e(it["headline"])}</b><br>{e(it["why"])} '
            f'<a href="{e(it["url"])}">{e(it["source"])}&nbsp;↗</a></p>')


def feed_content(s, day):
    slug = s["slug"]
    out = [f'<p><img src="{BASE}/assets/s-{slug}.png" alt="" width="1200" height="400"></p>']
    if s.get("take"):
        out.append(f"<blockquote><p><i>{e(s['take'])}</i></p></blockquote>")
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
                link = (f' <a href="{e(idea["why_now_url"])}">source&nbsp;↗</a>'
                        if k == "why_now" and idea.get("why_now_url") else "")
                out.append(f"<p><b>{label}:</b> {e(idea[k])}{link}</p>")
    out.append(f'<p><small><a href="{BASE}/issues/{day["date"]}.html">Full issue for '
               f'{nice_date(day["date"], short=True)}</a></small></p>')
    return "".join(out)


def summary_of(s):
    if s["slug"] == "top3":
        return " · ".join(i["headline"] for g in s["groups"] for i in g["items"])
    if s.get("idea"):
        return f'{s["idea"]["name"]}: {s["idea"]["pitch"]}'
    if s.get("take"):
        return s["take"]
    return s["groups"][0]["items"][0]["headline"]


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def build_feed(days):
    entries, newest = [], None
    for day in days:
        t0 = dt.datetime.fromisoformat(day["generated_at"].replace("Z", "+00:00"))
        for n, s in enumerate(sections_of(day)):
            t = t0 - dt.timedelta(seconds=n)
            newest = max(newest, t) if newest else t
            title = f'{SECTIONS[s["slug"]][0]} — {nice_date(day["date"], short=True)}'
            url = f'{BASE}/s/{day["date"]}-{s["slug"]}.html'
            entries.append(f"""  <entry>
    <title>{e(title)}</title>
    <id>urn:daily:{day["date"]}-{s["slug"]}</id>
    <link rel="alternate" type="text/html" href="{url}"/>
    <published>{iso(t)}</published>
    <updated>{iso(t)}</updated>
    <summary>{e(summary_of(s))}</summary>
    <media:thumbnail url="{BASE}/assets/s-{s["slug"]}.png" width="1200" height="400"/>
    <content type="html">{e(feed_content(s, day))}</content>
  </entry>""")
    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/">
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

    # clear generated pages, then regenerate
    for p in list((ROOT / "issues").glob("*.html")) + list((ROOT / "s").glob("*.html")):
        p.unlink()
    for p in ROOT.glob("20??-??-??*.html"):  # pages from the old layout
        p.unlink()

    for d in keep:
        write(ROOT / "issues" / f'{d["date"]}.html',
              page(f'{TITLE} — {nice_date(d["date"], short=True)}', issue_body(d, "../"), "../"))
        for s in sections_of(d):
            title = SECTIONS[s["slug"]][0]
            body = (f'<p class="crumb"><a href="../issues/{d["date"]}.html#{s["slug"]}">'
                    f'{nice_date(d["date"])}</a></p>' + web_section(s, "h1"))
            write(ROOT / "s" / f'{d["date"]}-{s["slug"]}.html',
                  page(f'{title} — {nice_date(d["date"], short=True)}', body, "../", s.get("take", "")))

    latest = keep[0]
    write(ROOT / "index.html", page(TITLE, issue_body(latest, "") + archive_list(keep, ""), ""))
    write(ROOT / "feed.xml", build_feed(keep))
    print(f"built {len(keep)} issue(s); latest {latest['date']} with "
          f"{len(sections_of(latest))} sections")


if __name__ == "__main__":
    main()
