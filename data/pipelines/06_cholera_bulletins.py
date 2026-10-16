"""Extract Kenya cholera case counts from WHO AFRO weekly bulletin PDFs.

Why this is a scraper and not a download
----------------------------------------
Kenya publishes no open county-level cholera dataset. The nearest public record is the
WHO AFRO "Kenya Emergency Preparedness and Response Weekly Bulletin", a PDF whose second
page carries a table titled "Summary of Health Emergencies in Kenya". Its Cholera row
gives national cumulative totals, and the counties are named in the paragraph underneath
rather than in any column:

    Cholera  42  8  1  2.4%  179  Migori  21 Feb 2025  Grade 3
    Migori County has confirmed a cholera outbreak in four sub-counties, ...

    Cholera  171  32  9  5.2%  N.A  3 counties  21 Feb 2025  Grade 3
    Forty three new cases, (37) from Kisumu and (6) from Nairobi counties ...

So two things come out of each bulletin, with different reliability:

  national row     cumulative cases, confirmed, deaths, CFR, reporting start, grade.
                   Structured and reliable.
  county counts    parsed out of free text. Reliable only where the sentence states a
                   number against a county name, which not every bulletin does.

What this means for the C1 alert
--------------------------------
The finest geography available is the county. Ngao alerts by ward, so C1 can be built
and scored at county level only. Any ward-level cholera figure would have to be invented,
and this pipeline will not produce one. Ward-level work needs Ministry of Health line
lists, which are not public.

Counts are cumulative for an outbreak, not weekly incidence, so a week-on-week change has
to be differenced and can go backwards when a bulletin restates a total.

Usage:
    python 06_cholera_bulletins.py discover          # find bulletin URLs
    python 06_cholera_bulletins.py fetch             # download PDFs not yet held
    python 06_cholera_bulletins.py extract           # parse PDFs -> CSV
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys

OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "reference", "cholera")
PDF_DIR = os.path.join(OUT_DIR, "pdfs")

# Kenya's 47 counties, used to decide whether a capitalised word is a place we track.
COUNTIES = [
    "Baringo", "Bomet", "Bungoma", "Busia", "Elgeyo Marakwet", "Embu", "Garissa",
    "Homa Bay", "Isiolo", "Kajiado", "Kakamega", "Kericho", "Kiambu", "Kilifi",
    "Kirinyaga", "Kisii", "Kisumu", "Kitui", "Kwale", "Laikipia", "Lamu", "Machakos",
    "Makueni", "Mandera", "Marsabit", "Meru", "Migori", "Mombasa", "Murang'a",
    "Nairobi", "Nakuru", "Nandi", "Narok", "Nyamira", "Nyandarua", "Nyeri", "Samburu",
    "Siaya", "Taita Taveta", "Tana River", "Tharaka Nithi", "Trans Nzoia", "Turkana",
    "Uasin Gishu", "Vihiga", "Wajir", "West Pokot",
]

# "Cholera 42 8 1 2.4% 179 Migori 21 Feb 2025 Grade 3" — numbers then a date then grade.
ROW_RE = re.compile(
    r"Cholera\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+([\d.]+)\s*%\s+(\S+)\s+(.+?)\s+"
    r"(\d{1,2}\s+\w+\s+\d{4})\s+(Grade\s*\d|Ungraded)",
    re.IGNORECASE,
)
DATE_RE = re.compile(r"(\d{1,2}\s+\w+\s+\d{4})")


def _int(text: str) -> int | None:
    try:
        return int(text.replace(",", ""))
    except (ValueError, AttributeError):
        return None


def county_counts(text: str) -> dict[str, int]:
    """Numbers stated against a county name in the narrative paragraph.

    Handles the two phrasings the bulletins actually use:
        "(37) from Kisumu and (6) from Nairobi counties"
        "Wajir (860), Marsabit (327), Mandera (44)"
    A county named with no number attached is not counted, because the bulletin does
    not say how many cases it had.
    """
    found: dict[str, int] = {}
    for county in COUNTIES:
        c = re.escape(county)
        for pattern in (
            rf"\(?(\d[\d,]*)\)?\s*(?:cases\s*)?(?:from|in)\s+{c}\b",
            rf"\b{c}\s*\(?(\d[\d,]*)\)?(?:\s*cases)?",
            rf"\b{c}\s+County[^.]*?\b(\d[\d,]*)\s+cases",
        ):
            m = re.search(pattern, text, re.IGNORECASE)
            if m:
                value = _int(m.group(1))
                if value is not None and value < 100000:
                    found[county] = value
                    break
    return found


# Other events in the same summary table. The cholera paragraph must be cut off before
# these, or their county numbers are read as cholera. This is not hypothetical: an
# unbounded 1200-character window attributed Kisii 26 (probable waterborne illness),
# Mandera 8 (acute respiratory illness) and Mombasa 2 (Mpox) to cholera.
OTHER_EVENTS = [
    "Probable", "Waterborne", "Acute Respiratory", "Acute Watery", "Mpox", "Measles",
    "Visceral Leishmaniasis", "Kala", "Dengue", "Chikungunya", "Malaria", "Polio",
    "Diphtheria", "Anthrax", "Rabies", "Rift Valley", "Yellow Fever", "Hepatitis",
    "Meningitis", "COVID", "Influenza", "Leishmaniasis", "Typhoid", "Pertussis",
    "Marburg", "Ebola", "Mers", "Tuberculosis", "HIV", "Malnutrition", "Drought",
    "Floods", "Landslide",
]


def cholera_narrative(text: str) -> str:
    """The cholera row and its own paragraph, stopping at the next event in the table."""
    match = re.search(r"\bCholera\b", text, re.IGNORECASE)
    if not match:
        return ""
    tail = text[match.start(): match.start() + 4000]
    ends = []
    for name in OTHER_EVENTS:
        prefix = r"\n\s*"
        found = re.search(prefix + re.escape(name), tail, re.IGNORECASE)
        if found:
            ends.append(found.start())
    return tail[: min(ends)] if ends else tail[:1200]


def parse_pdf(path: str) -> dict | None:
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        pages = [p.extract_text() or "" for p in pdf.pages]
    text = "\n".join(pages)
    if not re.search(r"cholera", text, re.IGNORECASE):
        return None

    row = ROW_RE.search(text)
    bulletin_date = None
    head = pages[0] if pages else ""
    m = DATE_RE.search(head)
    if m:
        bulletin_date = m.group(1)

    narrative = cholera_narrative(text)

    rec = {
        "source_file": os.path.basename(path),
        "bulletin_date": bulletin_date,
        "cases_cumulative": None,
        "cases_confirmed": None,
        "deaths": None,
        "case_fatality_rate_pct": None,
        "counties_reporting": None,
        "reporting_period_start": None,
        "grade": None,
        "county_counts_json": json.dumps(county_counts(narrative)),
        "extraction": "table_row" if row else "narrative_only",
    }
    if row:
        rec.update(
            cases_cumulative=_int(row.group(1)),
            cases_confirmed=_int(row.group(2)),
            deaths=_int(row.group(3)),
            case_fatality_rate_pct=float(row.group(4)),
            counties_reporting=row.group(6).strip(),
            reporting_period_start=row.group(7),
            grade=row.group(8),
        )
    return rec


def cmd_extract() -> None:
    if not os.path.isdir(PDF_DIR):
        sys.exit(f"no PDFs in {PDF_DIR}; run fetch first")
    rows = []
    for name in sorted(os.listdir(PDF_DIR)):
        if not name.lower().endswith(".pdf"):
            continue
        path = os.path.join(PDF_DIR, name)
        try:
            rec = parse_pdf(path)
        except Exception as exc:                      # a broken PDF must not stop the run
            print(f"  {name}: FAILED {type(exc).__name__}: {exc}")
            continue
        if rec is None:
            print(f"  {name}: no cholera section")
            continue
        rows.append(rec)
        counties = json.loads(rec["county_counts_json"])
        print(f"  {name}: {rec['bulletin_date']}  cumulative={rec['cases_cumulative']} "
              f"deaths={rec['deaths']}  counties={counties or 'none parsed'}")

    if not rows:
        sys.exit("nothing extracted")
    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, "kenya_cholera_bulletins.csv")
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\nwrote {len(rows)} bulletins -> {out}")

    # Long form: one row per county per bulletin, which is what C1 would join to.
    #
    # QUALITY GATE. Of 39 bulletins downloaded, only 4 matched the cholera table row and
    # only 18 produced a plausible bulletin date. The other 31 are a newer "Situation
    # Report" layout this parser does not handle, and they yield no cholera row at all.
    # A row that came from narrative text alone, or that has no real date, is not
    # trustworthy enough for an alert to consume, so it is kept in the wide file for
    # inspection and excluded from the county file that C1 reads.
    date_ok = re.compile(r"^\d{1,2}\s+\w+\s+\d{4}$")
    long_rows = []
    skipped = 0
    for rec in rows:
        if rec["extraction"] != "table_row" or not date_ok.match(str(rec["bulletin_date"])):
            skipped += 1
            continue
        for county, cases in json.loads(rec["county_counts_json"]).items():
            long_rows.append({
                "bulletin_date": rec["bulletin_date"],
                "county": county,
                "cases_cumulative": cases,
                "geography": "county",
                "source_file": rec["source_file"],
                "needs_review": "Y",
            })
    if long_rows:
        out2 = os.path.join(OUT_DIR, "kenya_cholera_by_county.csv")
        with open(out2, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(long_rows[0]))
            w.writeheader()
            w.writerows(long_rows)
        print(f"wrote {len(long_rows)} county rows -> {out2}")
        print(f"excluded {skipped} bulletins that failed the quality gate "
              f"(no cholera table row, or no usable date)")
        print("every county row is flagged needs_review=Y: county counts come from "
              "narrative text and must be read against the source PDF before use")


def cmd_fetch() -> None:
    """Download any bulletin URL listed in urls.txt that is not already held."""
    import urllib.request

    url_file = os.path.join(OUT_DIR, "urls.txt")
    if not os.path.exists(url_file):
        sys.exit(f"list bulletin URLs one per line in {url_file}")
    os.makedirs(PDF_DIR, exist_ok=True)
    urls = [u.strip() for u in open(url_file, encoding="utf-8") if u.strip()
            and not u.startswith("#")]
    for url in urls:
        name = re.sub(r"[^A-Za-z0-9._-]", "_", url.rsplit("/", 1)[-1])[:120]
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        path = os.path.join(PDF_DIR, name)
        if os.path.exists(path):
            print(f"  have {name}")
            continue
        try:
            import subprocess
            done = subprocess.run(
                ["curl", "-sL", "--max-time", "180", "-A", "Mozilla/5.0", "-o", path, url],
                capture_output=True, timeout=240,
            )
            if done.returncode != 0 or os.path.getsize(path) < 1000:
                raise OSError(f"curl exit {done.returncode}, {os.path.getsize(path)} bytes")
            print(f"  got  {name}  {os.path.getsize(path)} bytes")
        except Exception as exc:
            print(f"  FAIL {url}: {type(exc).__name__}: {exc}")
            if os.path.exists(path) and os.path.getsize(path) < 1000:
                os.remove(path)


def _get(url: str, timeout: int = 90) -> str:
    """Fetch a page, falling back to curl.

    urllib raised URLError on every one of the 15 landing pages while curl fetched the
    same URLs without trouble, which points at the TLS chain Python sees rather than at
    the server. curl uses its own certificate store, so it gets through where urllib
    does not. Trying urllib first keeps the pure-Python path when it works.
    """
    import subprocess
    import urllib.request

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "ignore")
    except Exception:
        pass
    done = subprocess.run(
        ["curl", "-sL", "--max-time", str(timeout), "-A", "Mozilla/5.0", url],
        capture_output=True, timeout=timeout + 30,
    )
    if done.returncode != 0:
        raise OSError(f"curl exit {done.returncode} for {url}")
    return done.stdout.decode("utf-8", "ignore")


def _get(url: str, timeout: int = 90) -> str:
    """Fetch a page, falling back to curl.

    urllib raised URLError on every one of the 15 landing pages while curl fetched the
    same URLs without trouble, which points at the TLS chain Python sees rather than at
    the server. curl uses its own certificate store, so it gets through where urllib
    does not. Trying urllib first keeps the pure-Python path when it works.
    """
    import subprocess
    import urllib.request

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "ignore")
    except Exception:
        pass
    done = subprocess.run(
        ["curl", "-sL", "--max-time", str(timeout), "-A", "Mozilla/5.0", url],
        capture_output=True, timeout=timeout + 30,
    )
    if done.returncode != 0:
        raise OSError(f"curl exit {done.returncode} for {url}")
    return done.stdout.decode("utf-8", "ignore")


def cmd_discover() -> None:
    """Crawl the WHO AFRO Kenya publications listing two levels deep.

    The listing page carries no PDF links at all. What it carries is one landing page
    per publication, of the form /countries/kenya/publication/<slug>, and the PDF link
    lives on that landing page. A one-level scrape for href="*.pdf" therefore finds
    nothing, which is why the first version of this function reported zero URLs and the
    page looked JavaScript-rendered when it is not.

    So: page through the listing, keep landing pages whose slug looks like a weekly
    bulletin or situation report, then fetch each landing page and take its PDF link.
    """
    import time

    BASE = "https://www.afro.who.int"
    EMPTY_PAGE_LIMIT = 4
    WANT = re.compile(r"bulletin|situation|outbreak|emergenc|epidemiolog|cholera", re.I)

    landings: set[str] = set()
    empty = 0
    for page in range(0, 60):
        url = BASE + "/countries/kenya/publications?page=" + str(page)
        try:
            html = _get(url)
        except Exception as exc:
            print("  listing page", page, type(exc).__name__, exc)
            break
        hits = set(re.findall(r'href="(/countries/kenya/publication/[^"#?]+)"', html))
        if not hits:
            # Do NOT stop here. An earlier version broke on the first empty page and
            # quit at page 8, missing the 2022-23 Weekly Regional Cholera Bulletins that
            # sit on later pages - which is exactly the case history C1 needs. One empty
            # page can be a transient fetch failure or a gap in the listing, so keep
            # going and only give up after EMPTY_PAGE_LIMIT consecutive empties.
            empty += 1
            print("  listing page", page, "empty", f"({empty}/{EMPTY_PAGE_LIMIT})")
            if empty >= EMPTY_PAGE_LIMIT:
                print("  stopping: no publication links for", empty, "pages in a row")
                break
            time.sleep(0.5)
            continue
        empty = 0
        landings |= {BASE + h for h in hits}
        print("  listing page", page, ":", len(hits), "publications (total", len(landings), ")")
        time.sleep(0.5)

    wanted = sorted(u for u in landings if WANT.search(u))
    print("")
    print(len(landings), "publications found,", len(wanted), "look like bulletins")

    pdfs: set[str] = set()
    for i, url in enumerate(wanted, 1):
        slug = url.rsplit("/", 1)[-1][:60]
        try:
            html = _get(url)
        except Exception as exc:
            print("  [", i, "/", len(wanted), "] FAIL", slug, type(exc).__name__)
            continue
        for href in re.findall(r'href="([^"]+\.pdf[^"]*)"', html, re.I):
            if href.startswith("/"):
                href = BASE + href
            if href.lower().startswith("http"):
                pdfs.add(href)
        print("  [", i, "/", len(wanted), "]", slug, "->", len(pdfs), "PDFs so far")
        time.sleep(0.3)

    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "discovered_urls.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(chr(10).join(sorted(pdfs)))
    print("")
    print("wrote", len(pdfs), "PDF URLs ->", path)
    if pdfs:
        print("copy the ones you want into urls.txt, or: cp discovered_urls.txt urls.txt")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "extract"
    {"discover": cmd_discover, "fetch": cmd_fetch, "extract": cmd_extract}[cmd]()
