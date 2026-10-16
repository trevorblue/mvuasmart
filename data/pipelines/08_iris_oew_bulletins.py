"""Fetch the WHO AFRO weekly outbreak bulletins from WHO IRIS, for C1 cholera history.

Why this exists, and what it unblocks
-------------------------------------
C1's conditions index has never been calibrated against cholera cases, because the only
case data we held was three bulletins describing one or two cases at a time. The history
worth fitting is the 2022-23 Kenya outbreak: 16 counties, 85 deaths.

Those bulletins were not on the AFRO Kenya publications listing, and chasing that
listing deeper was the wrong idea - it is ordered newest first, so by page 7 it is back
in 2014. The reason is simpler: the series is **regional**, not Kenyan. It is the
"Weekly Bulletin on Outbreak and other Emergencies" (OEW), which covers every country in
the WHO African region, every week, and reports Kenya cholera inside a continent-wide
table.

Those bulletins live on WHO IRIS, the WHO institutional repository, which exposes a
DSpace 7 REST API that needs **no key and no account**:

    https://iris.who.int/server/api/discover/search/objects?query=...

So C1's case history is obtainable after all. This script finds the series, resolves each
item to its PDF, and downloads it.

What the PDFs look like
-----------------------
File names follow the series, not a guessable rule:

    Week 3  of 2023   OEW03-915012023-eng.pdf
    Week 28 of 2023   OEW28-1016072023.pdf
    Week 48 of 2023   OEW48-271103122023.pdf

The date fragment varies, so URLs cannot be constructed. They have to be resolved
through the API, item -> bundles -> bitstreams, which is what `pdf_url_for` does.

Honest limits
-------------
1. These are **regional** bulletins. Kenya appears as rows inside an all-Africa table, so
   the parser in 09 has to find the Kenya rows, not just a cholera row.
2. Geography is still the **county** at best, and often only the country. The permanent
   ceiling on C1 does not move: it cannot be a ward-level alert.
3. Downloading several hundred PDFs is slow and large. `--limit` and `--year` exist so a
   useful subset - the 2022-23 outbreak - can be taken first.

Usage:
    python 08_iris_oew_bulletins.py list --limit 40
    python 08_iris_oew_bulletins.py fetch --year 2023 --limit 60
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "reference", "cholera")
PDF_DIR = os.path.join(OUT_DIR, "oew_pdfs")
API = "https://iris.who.int/server/api"
SERIES_QUERY = "Weekly Bulletin on Outbreak and other Emergencies"
TITLE_RE = re.compile(
    r"Weekly Bulletin on Outbreaks? and other Emergencies.*?Week\s*(\d+).*?(\d{4})", re.I
)


def get_json(url: str, timeout: int = 90) -> dict:
    """GET JSON, falling back to curl where Python's TLS chain is rejected."""
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "ignore"))
    except Exception:
        done = subprocess.run(
            ["curl", "-sL", "--max-time", str(timeout), "-A", "Mozilla/5.0",
             "-H", "Accept: application/json", url],
            capture_output=True, timeout=timeout + 30,
        )
        if done.returncode != 0:
            raise OSError(f"curl exit {done.returncode} for {url}")
        return json.loads(done.stdout.decode("utf-8", "ignore"))


def search_series(limit: int) -> list[dict]:
    """Every item in the OEW series, newest first, with its week and year."""
    found, page, size = [], 0, 100
    while len(found) < limit:
        url = (f"{API}/discover/search/objects?query="
               f"{urllib.parse.quote(SERIES_QUERY)}&dsoType=item&size={size}&page={page}")
        try:
            data = get_json(url)
        except Exception as exc:
            print(f"  search page {page} failed: {type(exc).__name__}: {exc}")
            break
        result = data.get("_embedded", {}).get("searchResult", {})
        objects = result.get("_embedded", {}).get("objects", [])
        if not objects:
            break
        for o in objects:
            item = o.get("_embedded", {}).get("indexableObject", {})
            meta = item.get("metadata", {})
            title = (meta.get("dc.title") or [{}])[0].get("value", "")
            m = TITLE_RE.search(title)
            if not m:
                continue                       # not an OEW bulletin, skip quietly
            found.append({
                "uuid": item.get("uuid"),
                "week": int(m.group(1)),
                "year": int(m.group(2)),
                "title": title,
                "bundles": item.get("_links", {}).get("bundles", {}).get("href"),
            })
            if len(found) >= limit:
                break
        total_pages = result.get("page", {}).get("totalPages", 0)
        page += 1
        if page >= total_pages:
            break
        time.sleep(0.3)
    return found


def pdf_url_for(bundles_href: str) -> str | None:
    """Resolve an IRIS item to its PDF: item -> bundles -> bitstreams."""
    try:
        bundles = get_json(bundles_href)
    except Exception:
        return None
    for b in bundles.get("_embedded", {}).get("bundles", []):
        href = b.get("_links", {}).get("bitstreams", {}).get("href")
        if not href:
            continue
        try:
            streams = get_json(href)
        except Exception:
            continue
        for s in streams.get("_embedded", {}).get("bitstreams", []):
            name = (s.get("name") or "").lower()
            mime = ((s.get("metadata") or {}).get("dc.format.mimetype") or [{}])
            mime = (mime[0].get("value") if mime else "") or ""
            if name.endswith(".pdf") or "pdf" in mime:
                return s.get("_links", {}).get("content", {}).get("href")
    return None


def cmd_list(args) -> None:
    items = search_series(args.limit)
    print(f"{len(items)} bulletins in the series (newest first)\n")
    for it in items[: args.limit]:
        print(f"  {it['year']} week {it['week']:>2}  {it['title'][:72]}")
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "oew_index.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["uuid", "year", "week", "title", "bundles"])
        w.writeheader()
        w.writerows(items)
    print(f"\nwrote {len(items)} rows -> {path}")


def cmd_fetch(args) -> None:
    items = search_series(args.limit if not args.year else max(args.limit, 400))
    if args.year:
        items = [i for i in items if i["year"] == args.year]
    items = items[: args.limit]
    if not items:
        sys.exit("nothing matched; try --year or a larger --limit")

    os.makedirs(PDF_DIR, exist_ok=True)
    got = 0
    for i, it in enumerate(items, 1):
        name = f"OEW_{it['year']}_wk{it['week']:02d}.pdf"
        path = os.path.join(PDF_DIR, name)
        if os.path.exists(path) and os.path.getsize(path) > 10000:
            print(f"  [{i}/{len(items)}] have {name}")
            got += 1
            continue
        url = pdf_url_for(it["bundles"]) if it.get("bundles") else None
        if not url:
            print(f"  [{i}/{len(items)}] {name}: no PDF bitstream found")
            continue
        done = subprocess.run(
            ["curl", "-sL", "--max-time", "240", "-A", "Mozilla/5.0", "-o", path, url],
            capture_output=True, timeout=300,
        )
        size = os.path.getsize(path) if os.path.exists(path) else 0
        if done.returncode != 0 or size < 10000:
            print(f"  [{i}/{len(items)}] {name}: download failed ({size} bytes)")
            if os.path.exists(path):
                os.remove(path)
            continue
        got += 1
        print(f"  [{i}/{len(items)}] got {name}  {size:,} bytes")
        time.sleep(0.3)

    print(f"\n{got} of {len(items)} bulletins in {PDF_DIR}")
    print("next: parse the Kenya cholera rows out of them (see 09, to be written)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("list", "fetch"):
        p = sub.add_parser(name)
        p.add_argument("--limit", type=int, default=40)
        p.add_argument("--year", type=int, help="keep only this year")
    a = ap.parse_args()
    {"list": cmd_list, "fetch": cmd_fetch}[a.cmd](a)
