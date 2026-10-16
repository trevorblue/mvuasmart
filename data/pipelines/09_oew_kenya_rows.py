"""Parse Kenya disease rows out of the WHO AFRO regional weekly bulletins.

This is the parser that finishes C1. Pipeline 08 downloads the "Weekly Bulletin on
Outbreak and other Emergencies" from WHO IRIS; this reads the Kenya rows out of them.

Why a third parser
------------------
Pipelines 06 and 07 read Kenya-only documents, where the task is to find the cholera
row. These are regional bulletins covering the whole WHO African region, so the task is
the opposite: find the **Kenya** row inside an all-Africa table, then read the disease
off it. A cholera-first parser finds dozens of other countries' cholera rows.

The row format, from the files on disk:

    Kenya Cholera Ungraded 19-Oct-22 16-Oct-22 8-Jan-23 3 939 142 70 1.8%
    Kenya Cholera Grade 3 10/19/2022 10/5/2022 10/22/2023 12 121 577 202 -

Reading left to right: country, disease, WHO grade, date of the first case, date the
event started, data as-of date, then total cases, confirmed cases, deaths, and the case
fatality rate.

Three things make this harder than it looks, and each is handled explicitly:

1. **The thousands separator is a space.** "3 939" is 3,939 and "12 121" is 12,121, not
   four separate numbers. Splitting on whitespace and taking the first integer gives 3
   cases instead of 3,939 - a hundredfold error that looks perfectly plausible on a
   dashboard. `read_counts` rejoins digit groups that are separated by a single space
   where the following group is exactly three digits.
2. **Date formats change between editions.** Some use 19-Oct-22, others 10/19/2022.
3. **Grade is one, two or three tokens**: "Ungraded", "Grade 3", "Protracted 2".

What this gives C1
------------------
A weekly case history for Kenya by disease, which is what the conditions index has never
been calibrated against. The counties are named in the paragraph under the row, so they
are captured separately and flagged, because a county named without a number is a fact
about where, not a count.

Usage: python 09_oew_kenya_rows.py
"""
from __future__ import annotations

import csv
import glob
import json
import os
import re
import sys

OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "reference", "cholera")
PDF_DIR = os.path.join(OUT_DIR, "oew_pdfs")

COUNTIES = [
    "Baringo", "Bomet", "Bungoma", "Busia", "Elgeyo Marakwet", "Embu", "Garissa",
    "Homa Bay", "Isiolo", "Kajiado", "Kakamega", "Kericho", "Kiambu", "Kilifi",
    "Kirinyaga", "Kisii", "Kisumu", "Kitui", "Kwale", "Laikipia", "Lamu", "Machakos",
    "Makueni", "Mandera", "Marsabit", "Meru", "Migori", "Mombasa", "Murang'a",
    "Nairobi", "Nakuru", "Nandi", "Narok", "Nyamira", "Nyandarua", "Nyeri", "Samburu",
    "Siaya", "Taita Taveta", "Tana River", "Tharaka Nithi", "Trans Nzoia", "Turkana",
    "Uasin Gishu", "Vihiga", "Wajir", "West Pokot",
]

DISEASES = [
    "Cholera", "Rift Valley fever", "Measles", "Mpox", "Monkeypox", "Polio",
    "Dengue", "Malaria", "Yellow fever", "Anthrax", "Rabies", "Hepatitis E",
    "Leishmaniasis", "Diphtheria", "Chikungunya", "Floods", "Drought",
    "Acute Food Insecurity", "Malnutrition",
]
GRADE = r"(?:Ungraded|Grade\s*\d|Protracted\s*\d?|Grade\s*\d\s*Protracted\s*\d?)"
DATE = r"(?:\d{1,2}[-/][A-Za-z]{3}[-/]\d{2,4}|\d{1,2}/\d{1,2}/\d{2,4})"

ROW = re.compile(
    rf"\bKenya\s*\d?\s+({'|'.join(re.escape(d) for d in DISEASES)})\s+({GRADE})\s+"
    rf"({DATE})\s+({DATE})\s+({DATE})\s+([\d\s,]+?)(?:\s+([\d.]+%|-))?\s*(?:\n|$)",
    re.I,
)


def read_counts(blob: str) -> list[int]:
    """Numbers from the tail of a row, rejoining space-separated thousands.

    "3 939 142 70" is 3939, 142, 70 - not 3, 939, 142, 70. A group of exactly three
    digits following another group with a single space between them is a continuation
    of that number, not a new one. Getting this wrong understates cases by a factor of
    a thousand and still looks plausible.
    """
    tokens = [t for t in re.split(r"\s+", blob.replace(",", "").strip()) if t.isdigit()]
    if not tokens:
        return []
    # Merge ONLY into the leading number. A first pass merged any 3-digit group onto any
    # small predecessor, which turned "12 121 577 202" (12,121 cases / 577 confirmed /
    # 202 deaths) into deaths = 577202: it joined confirmed to deaths. Only the case
    # total realistically exceeds 999 in these tables, so merging stops once the first
    # number is complete.
    head = [tokens[0]]
    i = 1
    while i < len(tokens) and len(tokens[i]) == 3 and int("".join(head)) < 1000:
        head.append(tokens[i])
        i += 1
    return [int("".join(head))] + [int(t) for t in tokens[i:]]


def counties_in(text: str) -> list[str]:
    return sorted({c for c in COUNTIES if re.search(rf"\b{re.escape(c)}\b", text)})


def parse(path: str) -> list[dict]:
    import pdfplumber

    try:
        with pdfplumber.open(path) as pdf:
            text = "\n".join((p.extract_text() or "") for p in pdf.pages)
    except Exception as exc:
        return [{"source_file": os.path.basename(path), "status": f"unreadable: {type(exc).__name__}"}]

    name = os.path.basename(path)
    m = re.search(r"OEW_(\d{4})_wk(\d{2})", name)
    year, week = (int(m.group(1)), int(m.group(2))) if m else (None, None)

    rows = []
    for match in ROW.finditer(text):
        disease, grade, d_first, d_start, d_asof, numbers, cfr = match.groups()
        counts = read_counts(numbers)
        tail = text[match.end(): match.end() + 700]
        cases = counts[0] if counts else None
        deaths = counts[-1] if len(counts) > 1 else None
        # Cross-check against the published case fatality rate. If deaths/cases does not
        # reproduce the printed CFR, the columns were read wrongly and the row is
        # flagged rather than trusted.
        cfr_ok = None
        if cfr and cfr not in ("-",) and cases and deaths:
            try:
                want = float(cfr.rstrip("%"))
                got = 100.0 * deaths / cases
                cfr_ok = "Y" if abs(got - want) <= max(0.3, 0.25 * want) else "N"
            except ValueError:
                cfr_ok = None
        rows.append({
            "source_file": name,
            "status": "parsed",
            "year": year,
            "week": week,
            "country": "Kenya",
            "disease": disease.title(),
            "grade": re.sub(r"\s+", " ", grade).strip(),
            "date_first_case": d_first,
            "date_event_start": d_start,
            "data_as_of": d_asof,
            "cases_total": cases,
            "cases_confirmed": counts[1] if len(counts) > 2 else None,
            "deaths": deaths,
            "cfr_consistent": cfr_ok,
            "case_fatality_rate": (cfr or "").rstrip("%") or None,
            "counties_named": ";".join(counties_in(tail)),
            "raw_numbers": numbers.strip(),
        })
    if not rows:
        rows.append({"source_file": name, "status": "no Kenya row found",
                     "year": year, "week": week})
    return rows


FIELDS = ["source_file", "status", "year", "week", "country", "disease", "grade",
          "date_first_case", "date_event_start", "data_as_of", "cases_total",
          "cases_confirmed", "deaths", "case_fatality_rate", "cfr_consistent",
          "counties_named", "raw_numbers"]


def main() -> None:
    seen, paths = set(), []
    for g in ("*.pdf", "*.PDF"):
        for p in glob.glob(os.path.join(PDF_DIR, g)):
            k = os.path.normcase(os.path.realpath(p))
            if k not in seen:
                seen.add(k)
                paths.append(p)
    if not paths:
        sys.exit(f"no bulletins in {PDF_DIR}; run 08_iris_oew_bulletins.py fetch first")

    all_rows, seen_rows = [], set()
    for p in sorted(paths):
        rows = []
        for r in parse(p):
            key = (r.get("source_file"), r.get("disease"), r.get("raw_numbers"))
            if key in seen_rows:
                continue          # same table repeated on a second page
            seen_rows.add(key)
            rows.append(r)
        all_rows.extend(rows)
        for r in rows:
            if r.get("status") != "parsed":
                print(f"  {r['source_file'][:28]:28} {r.get('status')}")
                continue
            print(f"  {r['source_file'][:28]:28} {r['disease']:18} "
                  f"cases={r['cases_total']} deaths={r['deaths']} "
                  f"counties={r['counties_named'][:48] or '-'}")

    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, "kenya_oew_rows.csv")
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows([{k: r.get(k) for k in FIELDS} for r in all_rows])

    good = [r for r in all_rows if r.get("status") == "parsed"]
    chol = [r for r in good if r.get("disease", "").lower() == "cholera"]
    print(f"\n{len(good)} Kenya rows from {len(paths)} bulletins -> {out}")
    if chol:
        cases = [r["cases_total"] for r in chol if r.get("cases_total")]
        print(f"cholera rows: {len(chol)}, cases range "
              f"{min(cases):,} to {max(cases):,}" if cases else "cholera rows found")


if __name__ == "__main__":
    main()
