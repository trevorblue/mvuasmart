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
import json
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


def load_boundaries(cur) -> int:
    """Load the ward outlines from data/raw_exports/<county>/wards.geojson.

    These are geoBoundaries ADM3 polygons, the same source as the ward register, so the
    ward_id in each feature's properties already matches. 196 polygons, about 600 KB in
    total, which is small enough to store whole rather than simplified.

    The combined _kenya* and _east_combined files are skipped. They cover all 1,449
    Kenyan wards and would load the 1,253 that are not in the ward register at all,
    failing the foreign key - and on Windows they would also be matched twice, because
    the filesystem is case-insensitive.
    """
    paths = [p for p in sorted(glob.glob(
                 os.path.join(ROOT, "data", "raw_exports", "*", "wards.geojson")))
             if not os.path.basename(os.path.dirname(p)).startswith("_")]
    if not paths:
        print("boundaries: no wards.geojson found, skipped")
        return 0

    rows: dict[int, tuple] = {}
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            fc = json.load(fh)
        for feat in fc.get("features", []):
            wid = feat.get("properties", {}).get("ward_id")
            geom = feat.get("geometry")
            if wid is None or not geom:
                continue
            rows[int(wid)] = (json.dumps(geom), int(wid))

    psycopg2.extras.execute_batch(
        cur, "UPDATE wards SET boundary = %s::jsonb WHERE ward_id = %s",
        list(rows.values()), page_size=200)

    cur.execute("SELECT COUNT(*) FROM wards WHERE boundary IS NOT NULL")
    done = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM wards")
    total = cur.fetchone()[0]
    print(f"boundaries: {done} of {total} wards have an outline, "
          f"from {len(paths)} county files")
    if done < total:
        cur.execute("""SELECT county, COUNT(*) FROM wards WHERE boundary IS NULL
                        GROUP BY county ORDER BY county""")
        for county, n in cur.fetchall():
            print(f"  no outline: {county} ({n} wards) - the map will skip these")
    return done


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


def load_dryers(cur) -> int:
    """Load the dryer register and the booking plan, keeping real and demo apart.

    Two files:
      dryer_sites.csv       4 NCPB sites, each with a cited source. Capacity, hours,
                            phone and coordinates are BLANK, because none is published.
      dryer_sites_demo.csv  the same 4 sites with those blanks filled in, and a
                            demo_fields column naming exactly which fields were invented.

    The demo file is the one loaded, because a site with a guessed capacity is still
    more useful than a site with no capacity at all - a router cannot allocate against
    NULL. What makes that acceptable rather than dishonest is that demo_fields travels
    with the row, so every screen can say which half of it is real.

    is_placeholder is TRUE when any field was invented. That is the coarse flag the
    schema already had; demo_fields is the precise answer.
    """
    real_path = os.path.join(ROOT, "data", "reference", "dryers", "dryer_sites.csv")
    demo_path = os.path.join(ROOT, "data", "reference", "dryers", "dryer_sites_demo.csv")
    path = demo_path if os.path.exists(demo_path) else real_path
    if not os.path.exists(path):
        print("dryers: no dryer_sites file, skipped")
        return 0

    cur.execute("SELECT ward_id FROM wards")
    known = {w for (w,) in cur.fetchall()}

    rows, unmatched = [], []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            demo = (r.get("demo_fields") or "").strip()
            wid = _num(r.get("ward_id"))
            wid = int(wid) if wid is not None else None
            if wid is not None and wid not in known:
                unmatched.append(f"{r['site_id']} -> ward {wid}")
                wid = None
            cap = _num(r.get("capacity_tonnes_per_day"))
            hours = r.get("operating_hours") or ""
            # The schema stores tonnes per HOUR and hours per DAY; the register gives
            # tonnes per day and an opening window. Convert rather than mislabel.
            hrs_per_day = None
            if "-" in hours:
                try:
                    a, b = hours.split("-")
                    hrs_per_day = (int(b.split(":")[0]) - int(a.split(":")[0])) or None
                except (ValueError, IndexError):
                    hrs_per_day = None
            rows.append((
                r["site_id"], (r.get("site_name") or "")[:60], r.get("operator"),
                r.get("county"), wid, r.get("has_dryer"),
                (r.get("aflatoxin_lab") or "").strip().lower() == "yes",
                cap / hrs_per_day if (cap and hrs_per_day) else None,
                hrs_per_day, hours or None,
                _num(r.get("charge_kes_per_moisture_point")),
                _num(r.get("intake_moisture_target_pct")),
                _num(r.get("max_accepted_moisture_pct")),
                _num(r.get("latitude")), _num(r.get("longitude")),
                (r.get("contact_phone") or "")[:16] or None,
                r.get("data_status"), r.get("evidence"),
                demo or None, bool(demo),
            ))

    psycopg2.extras.execute_values(
        cur,
        """INSERT INTO dryers
             (site_id, name, operator, county, ward_id, has_dryer, aflatoxin_lab,
              tonnes_per_hour, hours_per_day, operating_hours,
              charge_kes_per_moisture_point, intake_moisture_target_pct,
              max_accepted_moisture_pct, lat, lon, operator_phone, data_status,
              evidence, demo_fields, is_placeholder)
           VALUES %s
           ON CONFLICT (site_id) DO UPDATE SET
             name = EXCLUDED.name, ward_id = EXCLUDED.ward_id,
             has_dryer = EXCLUDED.has_dryer, aflatoxin_lab = EXCLUDED.aflatoxin_lab,
             tonnes_per_hour = EXCLUDED.tonnes_per_hour,
             hours_per_day = EXCLUDED.hours_per_day,
             operating_hours = EXCLUDED.operating_hours,
             charge_kes_per_moisture_point = EXCLUDED.charge_kes_per_moisture_point,
             intake_moisture_target_pct = EXCLUDED.intake_moisture_target_pct,
             max_accepted_moisture_pct = EXCLUDED.max_accepted_moisture_pct,
             lat = EXCLUDED.lat, lon = EXCLUDED.lon,
             operator_phone = EXCLUDED.operator_phone,
             data_status = EXCLUDED.data_status, evidence = EXCLUDED.evidence,
             demo_fields = EXCLUDED.demo_fields,
             is_placeholder = EXCLUDED.is_placeholder""",
        rows)

    real = sum(1 for r in rows if not r[19])
    print(f"dryers: {len(rows)} sites ({real} with nothing invented, "
          f"{len(rows) - real} with some fields filled from demo data)")
    for u in unmatched:
        print(f"  ward not in the register, left NULL: {u}")

    # The plan. Newest file per date, so re-running does not duplicate.
    plans = sorted(glob.glob(os.path.join(ROOT, "data", "models", "artifacts",
                                          "dryer_plan_*.csv")))
    total = 0
    for pp in plans:
        with open(pp, newline="", encoding="utf-8-sig") as fh:
            pr = [r for r in csv.DictReader(fh)]
        keep = []
        for r in pr:
            wid = _num(r.get("ward_id"))
            if wid is None or int(wid) not in known:
                continue
            keep.append((
                r["plan_date"], int(wid), r.get("alert_type"),
                _num(r.get("probability")), r.get("site_id"),
                (r.get("site_name") or "")[:60], _num(r.get("distance_km")),
                r.get("leave_home_by"), r.get("slot_start"), r.get("slot_end"),
                _num(r.get("bags_allocated")),
                _num(r.get("charge_kes_per_moisture_point")),
                _num(r.get("intake_moisture_target_pct")),
                (r.get("contact_phone") or "")[:20] or None,
                _flag(r.get("uses_demo_data")), r.get("demo_fields") or None,
            ))
        if keep:
            psycopg2.extras.execute_values(
                cur,
                """INSERT INTO dryer_plan
                     (plan_date, ward_id, alert_type, probability, site_id, site_name,
                      distance_km, leave_home_by, slot_start, slot_end, bags_allocated,
                      charge_kes_per_moisture_point, intake_moisture_target_pct,
                      contact_phone, uses_demo_data, demo_fields)
                   VALUES %s
                   ON CONFLICT (plan_date, ward_id, site_id) DO UPDATE SET
                     bags_allocated = EXCLUDED.bags_allocated,
                     slot_start = EXCLUDED.slot_start, slot_end = EXCLUDED.slot_end,
                     leave_home_by = EXCLUDED.leave_home_by,
                     uses_demo_data = EXCLUDED.uses_demo_data,
                     demo_fields = EXCLUDED.demo_fields""",
                keep)
            total += len(keep)
    if plans:
        print(f"dryer plan: {total} ward-slots from {len(plans)} plan file(s)")
    return len(rows)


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
                # The date of the newest input this score was computed from. A score_date
                # says when it was issued; this says how old the evidence under it is,
                # which is the difference between a forecast and a stale re-score.
                row.get("features_as_of") or None,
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
              is_replay, is_demo, features_as_of)
           VALUES %s
           ON CONFLICT (ward_id, score_date, alert_type, is_replay) DO UPDATE SET
             raw_score = EXCLUDED.raw_score, probability = EXCLUDED.probability,
             confidence_pct = EXCLUDED.confidence_pct,
             confidence_basis = EXCLUDED.confidence_basis,
             decision = EXCLUDED.decision, abstain_reason = EXCLUDED.abstain_reason,
             model_version = EXCLUDED.model_version, validation = EXCLUDED.validation,
             is_demo = EXCLUDED.is_demo, features_as_of = EXCLUDED.features_as_of""",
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
            load_boundaries(cur)     # needs wards, to attach outlines by ward_id
            load_cooperatives(cur)   # needs wards, to resolve ward names to ids
            load_dryers(cur)         # needs wards, for the ward_id foreign key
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
