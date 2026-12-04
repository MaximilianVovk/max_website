"""Refresh the Publications section of index.html from Google Scholar.

Usage:  python scripts/update_publications.py

Reads the Scholar profile, finds each paper's publisher link (arXiv id, or a
Crossref DOI with the same title; cached in data/publications.json), falls back
to the paper's Scholar page when none is found, and rewrites the cards between the
PUBLICATIONS:START / PUBLICATIONS:END markers in index.html.
Exits non-zero and changes nothing if Scholar blocks the request.
"""
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

USER = "pmxymq0AAAAJ"
BASE = "https://scholar.google.com"
LIST_URL = f"{BASE}/citations?user={USER}&hl=en&cstart=0&pagesize=100&sortby=pubdate"
CITE_URL = f"{BASE}/citations?view_op=view_citation&hl=en&user={USER}&citation_for_view={{}}"
ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
CACHE = ROOT / "data" / "publications.json"
START, END = "<!-- PUBLICATIONS:START -->", "<!-- PUBLICATIONS:END -->"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8")


def text(fragment):
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def parse_list(page):
    pubs = []
    for row in re.findall(r'<tr class="gsc_a_tr">(.*?)</tr>', page, re.S):
        link = re.search(r'<a href="([^"]+)" class="gsc_a_at">(.*?)</a>', row, re.S)
        if not link:
            continue
        gray = re.findall(r'<div class="gs_gray">(.*?)</div>', row, re.S)
        year = re.search(r'gsc_a_h gsc_a_hc gs_ibl">(\d*)', row)
        pubs.append({
            "id": re.search(r"citation_for_view=([^&\"]+)", html.unescape(link.group(1))).group(1),
            "title": text(link.group(2)),
            "authors": text(gray[0]) if gray else "",
            "venue": text(gray[1]) if len(gray) > 1 else "",
            "year": year.group(1) if year else "",
        })
    return pubs


def norm(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())


def find_link(p):
    """Publisher link for a paper: arXiv id from the venue, else a Crossref DOI whose title matches."""
    arxiv = re.search(r"arXiv:(\d{4}\.\d{4,5})", p["venue"])
    if arxiv:
        return f"https://arxiv.org/abs/{arxiv.group(1)}"
    q = urllib.parse.urlencode({"query.bibliographic": p["title"], "rows": 5, "select": "DOI,title"})
    data = json.loads(fetch(f"https://api.crossref.org/works?{q}"))
    for item in data["message"]["items"]:
        if any(norm(t) == norm(p["title"]) for t in item.get("title", [])):
            return f"https://doi.org/{item['DOI']}"
    return None


def venue_label(venue, year):
    # "Icarus 441, 116698, 2025" -> "Icarus 441, 116698"; year shown separately
    v = re.sub(r",?\s*" + re.escape(year) + r"$", "", venue).strip(" ,") if year else venue
    return f"{v} | {year}" if v and year else (v or year)


def card(p):
    e = html.escape
    authors = e(p["authors"])
    authors = re.sub(r"(\b[A-Z]{1,3} Vovk\b|Maximilian [A-Za-z. ]*Vovk)", r"<strong>\1</strong>", authors)
    return (
        f'                <a class="card card-link" href="{e(p["url"])}" target="_blank" rel="noopener">\n'
        f'                    <h3 class="card-title">{e(p["title"])}</h3>\n'
        f'                    <p class="card-meta">{e(venue_label(p["venue"], p["year"]))}</p>\n'
        f'                    <p class="card-description">{authors}</p>\n'
        f'                </a>\n'
    )


def main():
    try:
        page = fetch(LIST_URL)
    except Exception as exc:
        sys.exit(f"Could not reach Google Scholar: {exc}")
    pubs = parse_list(page)
    if not pubs:
        sys.exit("No publications found (Scholar probably served a CAPTCHA). Nothing changed.")

    # cache maps Scholar id -> publisher URL; only hits are stored, misses are retried next run
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    for p in pubs:
        if p["id"] not in cache:
            try:
                url = find_link(p)
            except Exception as exc:
                print(f"warning: link lookup failed for '{p['title']}': {exc}")
                url = None
            if url:
                cache[p["id"]] = url
            time.sleep(1)
        p["url"] = cache.get(p["id"]) or CITE_URL.format(p["id"])

    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    doc = INDEX.read_text(encoding="utf-8")
    if START not in doc or END not in doc:
        sys.exit("Publication markers missing from index.html")
    head, rest = doc.split(START, 1)
    _, tail = rest.split(END, 1)
    body = "\n" + "\n".join(card(p) for p in pubs) + "\n                "
    INDEX.write_text(head + START + body + END + tail, encoding="utf-8", newline="\n")
    print(f"Wrote {len(pubs)} publications.")


if __name__ == "__main__":
    main()
