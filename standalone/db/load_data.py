"""Fill the PostgreSQL database from the CSVs this repository already produces.

What goes in
------------
  wards        from data/raw_exports/<county>/wards.csv, one file per county, 196 wards
  risk_scores  from db/load/risk_scores_<date>.csv, written by data/models/score_all_wards.py

Nothing is invented here. Every row traces to a file in the repository, and the demo and
replay flags come through as they were written rather than being set to a convenient
default.

Usage
-----
  put DATABASE_URL in .env (see standalone/.env.example), then
  python standalone/db/load_data.py
  python standalone/db/load_data.py --scores db/load/risk_scores_2026-10-15.csv
"""
from __future__ import annotations

import argparse
import csv
import glob
import os
import sys

import psycopg2
import psycopg2.extras

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.dirname(HERE))

from config import database_url, redact  # noqa: E402  (after the path fix-up)


def connect():
    url = database_url()
    print(f"connecting to {redact(url)}")
    return psycopg2.connect(url)


def load_wards(cur) -> int:
    # Windows matches *.csv case-insensitively, so the same file can arrive twice under
    # two spellings. Deduplicating on ward_id is what stops the double count that once
    # turned 52 PDFs into 104 rows elsewhere in this project.
    seen: dict[int, tuple] = {}
    paths = sorted(glob.glob(os.path.join(ROOT, "data", "raw_exports", "*", "wards.csv")))
    for path in paths:
        with open(path, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                wid = int(row["ward_id"])
                seen[wid] = (
                    wid,
                    row["county"],
                    row["ward_name"],
                    float(row["centroid_lat"]) if row.get("centroid_lat") else None,
                    float(row["centroid_lon"]) if row.get("centroid_lon") else None,
                    float(row["area_km2"]) if row.get("area_km2") else None,
                )
    psycopg2.extras.execute_values(
        cur,
        """INSERT INTO wards (ward_id, county, ward_name, centroid_lat, centroid_lon, area_km2)
           VALUES %s
           ON CONFLICT (ward_id) DO UPDATE SET
             county = EXCLUDED.county, ward_name = EXCLUDED.ward_name,
             centroid_lat = EXCLUDED.centroid_lat, centroid_lon = EXCLUDED.centroid_lon,
             area_km2 = EXCLUDED.area_km2""",
        list(seen.values()),
    )
    print(f"wards: {len(seen)} from {len(paths)} county files")
    return len(seen)


def load_cooperatives(cur) -> int:
    """Load db/seed/cooperatives.csv: 14 real cooperatives, each with a source URL.

    These are real organisations, so is_demo is FALSE. But only 8 of the 14 have a ward
    anyone has actually stated or inferred - the county pages name a sub-county and stop
    there - so the other 6 load with ward_id NULL rather than with a guess.

    That NULL is load-bearing. The USSD registration menu lists only cooperatives whose
    ward is known, because a subscriber attached to a NULL ward would be registered,
    consented, and then receive nothing at all, which is worse than not appearing.
    location_basis records which of STATED, INFERRED or CONFIRMED each one is, so the gap
    is visible rather than implied.
    """
    path = os.path.join(ROOT, "db", "seed", "cooperatives.csv")
    if not os.path.exists(path):
        print("cooperatives: no seed file, skipped")
        return 0

    cur.execute("SELECT lower(ward_name), lower(county), ward_id FROM wards")
    by_name = {(w, c): i for w, c, i in cur.fetchall()}

    rows, unresolved = [], []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            ward = (r.get("ward_name") or "").strip().lower()
            county = (r.get("county") or "").strip()
            wid = by_name.get((ward, county.lower())) if ward else None
            if ward and wid is None:
                unresolved.append(f"{r['short_name']} -> {r['ward_name']!r}")
            rows.append((
                r["coop_name"], wid, county, None, None, False,
                (r.get("short_name") or "")[:24] or None,
                (r.get("sub_county") or "").strip() or None,
                (r.get("location_basis") or "").strip().upper() or None,
                (r.get("coop_type") or "").strip() or None,
                (r.get("source_url") or "").strip() or None,
            ))

    # cooperatives has no natural key, so a straight INSERT would duplicate on re-run.
    # Matching on the name is what makes this safe to run again.
    cur.execute("SELECT lower(coop_name) FROM cooperatives")
    existing = {n for (n,) in cur.fetchall()}
    fresh = [r for r in rows if r[0].lower() not in existing]
    if fresh:
        psycopg2.extras.execute_values(
            cur,
            """INSERT INTO cooperatives
                 (coop_name, ward_id, county, contact_phone, members, is_demo,
                  short_name, sub_county, location_basis, coop_type, source_url)
               VALUES %s""", fresh)

    known = sum(1 for r in rows if r[1] is not None)
    print(f"cooperatives: {len(rows)} real ({len(fresh)} new), "
          f"{known} with a resolved ward, {len(rows) - known} awaiting county confirmation")
    for u in unresolved:
        print(f"  ward name did not match the ward register: {u}")
    return len(fresh)


def _flag(v: str | None) -> bool:
    """The CSVs carry Oracle's Y/N. Postgres wants a real boolean."""
    return str(v or "").strip().upper() in ("Y", "YES", "TRUE", "1")


def _num(v: str | None):
    v = (v or "").strip()
    return float(v) if v else None


def load_scores(cur, path: str) -> int:
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            rows.append((
                int(row["ward_id"]),
                row["score_date"],
                row["alert_type"],
                _num(row.get("raw_score")),
                _num(row.get("probability")),
                _num(row.get("confidence_pct")),
                row.get("confidence_basis") or None,
                row["decision"],
                row.get("abstain_reason") or None,
                row.get("model_version") or None,
                row.get("validation") or None,
                _flag(row.get("is_replay")),
                _flag(row.get("is_demo")),
            ))

    # A demo row carrying a confidence number is the one mistake the schema refuses, so
    # catch it here with a message that says which row, rather than letting the CHECK
    # constraint abort the whole load with a line number.
    bad = [r for r in rows if r[12] and r[5] is not None]
    if bad:
        sys.exit(f"{len(bad)} demo rows carry a confidence percentage, e.g. ward "
                 f"{bad[0][0]} {bad[0][2]}. Demo data may not produce a number.")

    psycopg2.extras.execute_values(
        cur,
        """INSERT INTO risk_scores
             (ward_id, score_date, alert_type, raw_score, probability, confidence_pct,
              confidence_basis, decision, abstain_reason, model_version, validation,
              is_replay, is_demo)
           VALUES %s
           ON CONFLICT (ward_id, score_date, alert_type, is_replay) DO UPDATE SET
             raw_score = EXCLUDED.raw_score, probability = EXCLUDED.probability,
             confidence_pct = EXCLUDED.confidence_pct,
             confidence_basis = EXCLUDED.confidence_basis,
             decision = EXCLUDED.decision, abstain_reason = EXCLUDED.abstain_reason,
             model_version = EXCLUDED.model_version, validation = EXCLUDED.validation,
             is_demo = EXCLUDED.is_demo""",
        rows,
    )
    print(f"risk_scores: {len(rows)} from {os.path.basename(path)}")
    return len(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scores", default=None,
                    help="risk score CSV; defaults to the newest in db/load/")
    a = ap.parse_args()

    scores = a.scores
    if not scores:
        found = sorted(glob.glob(os.path.join(ROOT, "db", "load", "risk_scores_*.csv")))
        if not found:
            sys.exit("no risk_scores_*.csv in db/load/. "
                     "Run: python data/models/score_all_wards.py")
        scores = found[-1]

    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            load_wards(cur)
            load_cooperatives(cur)   # needs wards, to resolve ward names to ids
            # alert_types must exist before risk_scores can reference it.
            cur.execute("SELECT COUNT(*) FROM alert_types")
            if cur.fetchone()[0] == 0:
                sys.exit("alert_types is empty. Apply standalone/db/02_alert_types.sql first.")
            load_scores(cur, scores)

        with conn.cursor() as cur:
            cur.execute("""SELECT alert_type, COUNT(*),
                                  COUNT(*) FILTER (WHERE decision = 'ACT'),
                                  COUNT(*) FILTER (WHERE is_demo)
                             FROM risk_scores GROUP BY alert_type ORDER BY alert_type""")
            print(f"\n{'type':<6}{'rows':>7}{'ACT':>6}{'demo':>7}")
            for t, n, act, demo in cur.fetchall():
                print(f"{t:<6}{n:>7}{act:>6}{demo:>7}")
            cur.execute("SELECT COUNT(DISTINCT ward_id), COUNT(DISTINCT county) FROM wards")
            w, c = cur.fetchone()
            print(f"\n{w} wards across {c} counties")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
