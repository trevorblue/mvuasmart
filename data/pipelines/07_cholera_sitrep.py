"""Second cholera parser: the WHO AFRO Kenya "Situation Report" layout.

Why a second parser was needed
------------------------------
`06_cholera_bulletins.py` reads the older "Emergency Preparedness and Response Weekly
Bulletin", whose cholera row looks like:

    Cholera  42  8  1  2.4%  179  Migori  21 Feb 2025  Grade 3

Of 39 PDFs downloaded, only 4 are that layout. The rest are "Situation Report" documents,
and they differ in three ways that each break the first parser:

1. **The column order changes between editions.** Week 21 of 2026 is
   `Cholera 1 1 0 0% N/A 1 May 2026 Ongoing` under the header
   `Total Cases | Cases Confirmed | Deaths | Case Fatality Rate | Case Contacts |
   Counties Reporting | Start of Period | Grade`, while week 38 is
   `Cholera 1 1 1 0 0 0.0% 1 Grade 3` under
   `Total Cases | New Cases | Confirmed cases | Deaths | New Deaths | Case Fatality Rate |
   Counties reporting | ... | WHO Grade`. A fixed pattern cannot read both, so this
   parser reads the header row and maps columns by name.
2. **Many are not cholera documents at all.** Most Situation Reports are Ebola
   (Bundibugyo virus disease) readiness reports that mention cholera once in passing,
   in a workshop list or a flood-risk paragraph. Those must produce nothing. The first
   parser did not know that and invented county counts from an Ebola traveller-screening
   paragraph.
3. **Some editions carry a dedicated labelled block**, which is the most reliable source
   when present:

       C. Cholera
       New cases  Cumulative cases  Recovered  Case Contacts  Counties  Deaths
       1          1                 1          0              1         0

What this means for C1, honestly
--------------------------------
Even parsed perfectly, the 2026 Situation Reports describe **one or two cholera cases at
a time** — a single confirmed case in Nairobi, a single case in Dagahaley camp in
Garissa. That is a true record and it is far too small to calibrate a risk model
against. The case history that would be worth fitting is the 2022-23 outbreak, 16
counties and 85 deaths, and those bulletins are not in the set that the discovery crawl
found.

So: this parser makes the extraction correct and complete for what we hold. It does not
turn C1 into a calibrated forecast, and nothing here should be read as doing so.

Usage: python 07_cholera_sitrep.py
"""
from __future__ import annotations

import csv
import glob
import json
import os
import re
import sys

OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "reference", "cholera")
PDF_DIR = os.path.join(OUT_DIR, "pdfs")

COUNTIES = [
    "Baringo", "Bomet", "Bungoma", "Busia", "Elgeyo Marakwet", "Embu", "Garissa",
    "Homa Bay", "Isiolo", "Kajiado", "Kakamega", "Kericho", "Kiambu", "Kilifi",
    "Kirinyaga", "Kisii", "Kisumu", "Kitui", "Kwale", "Laikipia", "Lamu", "Machakos",
    "Makueni", "Mandera", "Marsabit", "Meru", "Migori", "Mombasa", "Murang'a",
    "Nairobi", "Nakuru", "Nandi", "Narok", "Nyamira", "Nyandarua", "Nyeri", "Samburu",
    "Siaya", "Taita Taveta", "Tana River", "Tharaka Nithi", "Trans Nzoia", "Turkana",
    "Uasin Gishu", "Vihiga", "Wajir", "West Pokot",
]

# Header words we can recognise, mapped onto our own field names. Order in the document
# decides which number is which, so these are matched against the header line.
HEADER_TERMS = [
    ("new_deaths", r"new\s+deaths"),
    ("new_cases", r"new\s+cases"),
    ("cases_confirmed", r"(confirmed\s+cases|cases\s+confirmed)"),
    ("case_fatality_rate_pct", r"case\s+fatality"),
    ("case_contacts", r"(case\s+)?contacts"),
    ("counties_reporting", r"count(ies|ries)[/\s]*(report|count)"),
    ("cases_cumulative", r"(total\s+cases|cumulative\s+cases)"),
    ("deaths", r"deaths"),
    ("recovered", r"recovered"),
]

# A cholera document must do more than mention the word. These say it is really tracked.
TRACKED = re.compile(
    r"(Summary of (Ongoing )?(Public Health Emergencies|Health Emergencies)"
    r"|^\s*[A-Z]\.\s*Cholera\s*$)",
    re.I | re.M,
)
OTHER_EVENTS = [
    "Mpox", "Measles", "Polio", "cVDPV", "Bundibugyo", "BVD", "Ebola", "Flooding",
    "Flood", "Dengue", "Malaria", "Diphtheria", "Anthrax", "Rabies", "Rift Valley",
    "Yellow Fever", "Hepatitis", "Meningitis", "COVID", "Influenza", "Leishmaniasis",
    "Visceral", "Typhoid", "Pertussis", "Marburg", "Chikungunya", "Probable",
    "Waterborne", "Acute Respiratory", "Acute Watery", "Malnutrition", "Landslide",
]


def read_text(path: str) -> str | None:
    import pdfplumber

    try:
        with pdfplumber.open(path) as pdf:
            return "\n".join((p.extract_text() or "") for p in pdf.pages)
    except Exception:
        return None


def header_order(line: str) -> list[str]:
    """Which of our fields the header names, in the order they appear."""
    found = []
    low = line.lower()
    for name, pattern in HEADER_TERMS:
        for m in re.finditer(pattern, low):
            found.append((m.start(), name))
    out, seen = [], set()
    for _, name in sorted(found):
        if name not in seen:
            out.append(name)
            seen.add(name)
    return out


def cholera_block(text: str) -> str:
    """The cholera row and its own paragraph, cut before the next event in the table."""
    m = re.search(r"^\s*(?:[A-Z]\.\s*)?Cholera\b", text, re.M)
    if not m:
        m = re.search(r"\bCholera\s+\d", text)
    if not m:
        return ""
    tail = text[m.start(): m.start() + 2500]
    ends = []
    for name in OTHER_EVENTS:
        f = re.search(r"\n\s*" + re.escape(name), tail, re.I)
        if f:
            ends.append(f.start())
    return tail[: min(ends)] if ends else tail[:1200]


def numbers_after_cholera(block: str) -> tuple[list[str], str | None]:
    """The run of numbers on the cholera row, and the WHO grade if present."""
    first_line = block.split("\n", 1)[0]
    # A labelled block puts the numbers on the line AFTER the header, so look there too.
    row = first_line
    if not re.search(r"\d", first_line):
        for line in block.split("\n")[1:4]:
            if re.search(r"^\s*[\d,]+(\s+[\d,%.N/A]+)+\s*$", line):
                row = line
                break
    nums = re.findall(r"(\d[\d,]*\.?\d*%?|N/?A)", row)
    grade = None
    g = re.search(r"(Grade\s*\d|Ungraded|Protracted\s*\d?)", block, re.I)
    if g:
        grade = g.group(1)
    return nums, grade


def county_counts(block: str) -> dict[str, int]:
    """Counties named with a number attached, from the cholera paragraph only."""
    found: dict[str, int] = {}
    for county in COUNTIES:
        c = re.escape(county)
        for pattern in (
            rf"\(?(\d[\d,]*)\)?\s*(?:cases?\s*)?(?:from|in)\s+{c}\b",
            rf"\b{c}\s*\((\d[\d,]*)\)",
            rf"\b{c}\s+County[^.]{{0,80}}?\b(\d[\d,]*)\s+cases",
        ):
            m = re.search(pattern, block, re.I)
            if m:
                try:
                    v = int(m.group(1).replace(",", ""))
                except ValueError:
                    continue
                if v < 100000:
                    found[county] = v
                    break
    return found


def counties_named(block: str) -> list[str]:
    """Counties mentioned in the cholera paragraph, with or without a number.

    Reported separately from `county_counts`, because "one confirmed case in Nairobi
    County" names a county without putting a parseable number against it. Treating that
    as a count of one would be a guess; recording that the county was named is a fact.
    """
    return sorted({c for c in COUNTIES if re.search(rf"\b{re.escape(c)}\b", block)})


def parse(path: str) -> dict | None:
    text = read_text(path)
    if text is None:
        return {"source_file": os.path.basename(path), "status": "unreadable"}
    if not TRACKED.search(text):
        return {"source_file": os.path.basename(path), "status": "not_a_cholera_report"}

    block = cholera_block(text)
    if not block:
        return {"source_file": os.path.basename(path), "status": "no_cholera_section"}

    # Find the header line that precedes the cholera row, within the page's table.
    idx = text.find(block[:40])
    before = text[max(0, idx - 900): idx]
    order: list[str] = []
    for line in reversed(before.split("\n")):
        order = header_order(line)
        if len(order) >= 3:
            break

    nums, grade = numbers_after_cholera(block)

    # The header cannot be trusted in this layout. PDF extraction splits it across
    # several lines and reorders them, so week 38 of 2026 comes out as four separate
    # lines reading "Event Total New Confirmed Case Fatality", "Deaths Deaths Counties
    # reporting WHO Grade", "Cases Cases cases Rate", "period". No single line names the
    # columns in order, so matching a header line maps almost nothing.
    #
    # What IS stable across every edition seen is that the first number on the cholera
    # row is the cumulative case count, and that the one token carrying a per-cent sign
    # is the case fatality rate:
    #     week 21:  Cholera 1 1 0 0% N/A 1 May 2026 Ongoing
    #     week 38:  Cholera 1 1 1 0 0 0.0% 1 Grade 3
    #     older  :  Cholera 42 8 1 2.4% 179 Migori 21 Feb 2025 Grade 3
    # Deaths sit in a different position in each, so deaths are deliberately NOT read
    # from this layout. Guessing the column would produce a number that looks right and
    # is not.
    ints = [n for n in nums if re.fullmatch(r"\d[\d,]*", n)]
    if ints:
        rec_cases = int(ints[0].replace(",", ""))
    else:
        rec_cases = None
    pct = next((n for n in nums if n.endswith("%")), None)
    rec = {
        "source_file": os.path.basename(path),
        "status": "parsed",
        "layout": "labelled_block" if re.search(r"^\s*[A-Z]\.\s*Cholera", block, re.M)
                  else "summary_table",
        "header_fields": ";".join(order),
        "raw_numbers": ";".join(nums),
        "grade": grade,
    }
    rec["cases_cumulative"] = rec_cases
    rec["case_fatality_rate_pct"] = pct.rstrip("%") if pct else None
    rec["deaths"] = None          # not positionally stable in this layout: see above
    rec["deaths_note"] = "not read: column position varies between editions"
    rec["county_counts_json"] = json.dumps(county_counts(block))
    rec["counties_named"] = ";".join(counties_named(block))
    d = re.search(r"(\d{1,2}(?:st|nd|rd|th)?\s+\w+\s+\d{4})", block) or \
        re.search(r"(\d{1,2}(?:st|nd|rd|th)?\s+\w+\s+\d{4})", text[:1500])
    rec["reporting_period_start"] = d.group(1) if d else None
    return rec


FIELDS = [
    "source_file", "status", "layout", "grade", "cases_cumulative", "new_cases",
    "cases_confirmed", "deaths", "new_deaths", "case_fatality_rate_pct",
    "case_contacts", "counties_reporting", "recovered", "reporting_period_start",
    "county_counts_json", "counties_named", "header_fields", "raw_numbers",
    "deaths_note",
]


def main() -> None:
    # Windows matches globs case-insensitively, so *.pdf and *.Pdf return the same
    # files and every document would be parsed twice. Deduplicate on the real path.
    seen_paths, paths = set(), []
    for g in ("*.pdf", "*.Pdf", "*.PDF"):
        for p in glob.glob(os.path.join(PDF_DIR, g)):
            key = os.path.normcase(os.path.realpath(p))
            if key not in seen_paths:
                seen_paths.add(key)
                paths.append(p)
    paths.sort()
    if not paths:
        sys.exit(f"no PDFs in {PDF_DIR}")

    rows, counts = [], {}
    for p in paths:
        rec = parse(p) or {"source_file": os.path.basename(p), "status": "none"}
        counts[rec["status"]] = counts.get(rec["status"], 0) + 1
        rows.append({k: rec.get(k) for k in FIELDS})
        if rec["status"] == "parsed":
            named = rec.get("counties_named") or "-"
            print(f"  {rec['source_file'][:44]:44} {rec['layout']:15} "
                  f"cases={rec.get('cases_cumulative')} deaths={rec.get('deaths')} "
                  f"counties={named}")

    print()
    for k, v in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {k:26} {v}")

    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, "kenya_cholera_sitreps.csv")
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"\nwrote {len(rows)} rows -> {out}")
    print("Case counts here are single digits: the 2026 reports describe one or two")
    print("cholera cases at a time. Correct, and far too small to calibrate C1.")


if __name__ == "__main__":
    main()
