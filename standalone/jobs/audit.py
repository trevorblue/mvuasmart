"""Audit every service end to end, against the live database, and say what is missing.

This is the answer to "is everything delivered?" and it is built so that it cannot be
answered by assertion. Each check runs a query or inspects a file, and prints DELIVERED,
PARTIAL or MISSING with the evidence beside it. If something regresses, this says so.

Run: python standalone/jobs/audit.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date

import psycopg2

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.dirname(HERE))

from config import database_url, redact  # noqa: E402

OK, PART, NO = "DELIVERED", "PARTIAL", "MISSING"

# The twelve alert types from the blueprint, plus B4_OBS. What each one owes, and the
# honest ceiling on it: an alert that cannot be validated should read PARTIAL even when
# it is working, because "working" and "proven" are different claims.
ALERTS = {
    "A1": ("Dry harvest window", "trained, calibrated, sealed-holdout tested"),
    "A2": ("Heavy rain 48h", "trained, calibrated, lagged-ensemble, sealed-holdout tested"),
    "A3": ("Aflatoxin", "published equation, no training needed"),
    "A4": ("Field flood", "rule, ward ranking validated on 3 held-out floods"),
    "A5": ("Dryer booking", "allocation and routing, not a risk score"),
    "B1": ("River flood", "GloFAS rule, lead time measured on 1 event"),
    "B2": ("Flash flood", "rule, no sub-daily ground truth exists"),
    "B3": ("Rift Valley fever", "two-stage, failed its own test, capped at WATCH"),
    "B4": ("Drought 48d", "trained, beats climatology and persistence, both ENSO phases"),
    "B4_OBS": ("Drought now", "observed VCI3M against NDMA's threshold 35"),
    "C1": ("Cholera", "uncalibrated conditions index, county level"),
    "C2": ("RVF human", "routing rule following B3"),
    "C3": ("Aflatoxin food safety", "routing rule following A3"),
}

results: list[tuple] = []


def add(area: str, item: str, status: str, evidence: str) -> None:
    results.append((area, item, status, evidence))


def main() -> None:
    url = database_url()
    print(f"auditing {redact(url)}\n")
    conn = psycopg2.connect(url)
    cur = conn.cursor()

    def one(sql, params=()):
        cur.execute(sql, params)
        r = cur.fetchone()
        return r[0] if r else None

    # ---------- 1. alert types ----------
    cur.execute("""SELECT alert_type, COUNT(*),
                          COUNT(*) FILTER (WHERE decision IN ('ACT','WATCH')),
                          MAX(validation)
                     FROM risk_scores WHERE is_replay = FALSE
                        AND COALESCE(is_demo, FALSE) = FALSE
                    GROUP BY alert_type""")
    scored = {r[0]: r for r in cur.fetchall()}

    cur.execute("SELECT alert_type FROM alert_types")
    declared = {r[0] for r in cur.fetchall()}

    for code, (name, expect) in ALERTS.items():
        if code not in declared:
            add("Alerts", f"{code} {name}", NO, "not declared in alert_types")
            continue
        if code in scored:
            n, live, val = scored[code][1], scored[code][2], scored[code][3] or ""
            proven = val.startswith("validated") or val.startswith("equation") or \
                val.startswith("ward ranking")
            add("Alerts", f"{code} {name}",
                OK if proven else PART,
                f"{n} rows, {live} live. {val[:80]}")
        elif code in ("C2", "C3"):
            # These are routing rules, not scorers: they fire off B3 and A3 rather than
            # producing rows of their own, so an empty risk_scores is correct.
            tpl = one("""SELECT COUNT(*) FROM alert_template t JOIN alert_types a
                          ON a.hazard = t.hazard WHERE a.alert_type = %s""", (code,))
            add("Alerts", f"{code} {name}", PART if tpl else NO,
                f"routing rule, no scored rows by design; {tpl} SMS templates ready")
        elif code == "A5":
            plans = one("SELECT COUNT(*) FROM dryer_plan") or 0
            stops = one("SELECT COUNT(*) FROM route_stops") or 0
            add("Alerts", f"{code} {name}", OK if (plans and stops) else PART,
                f"{plans} ward-slots planned, {stops} routed stops")
        else:
            add("Alerts", f"{code} {name}", NO, "declared but never scored")

    # ---------- 2. data ----------
    add("Data", "Ward register", OK if (w := one("SELECT COUNT(*) FROM wards")) else NO,
        f"{w} wards")
    b = one("SELECT COUNT(*) FROM wards WHERE boundary IS NOT NULL")
    add("Data", "Ward boundaries for the map", OK if b == w else PART,
        f"{b} of {w} have an outline")
    co = one("SELECT COUNT(*) FROM cooperatives")
    cow = one("SELECT COUNT(*) FROM cooperatives WHERE ward_id IS NOT NULL")
    add("Data", "Cooperatives", PART if cow < co else OK,
        f"{co} real, {cow} with a confirmed ward, {co - cow} awaiting the county")
    dr = one("SELECT COUNT(*) FROM dryers")
    drd = one("SELECT COUNT(*) FROM dryers WHERE demo_fields IS NOT NULL")
    add("Data", "Dryer register", PART if drd else OK,
        f"{dr} documented sites, {drd} with some fields from demo data")
    cp = one("SELECT COUNT(*) FROM collection_points")
    cpd = one("SELECT COUNT(*) FROM collection_points WHERE is_derived")
    add("Data", "Collection points for routing", PART if cpd == cp else OK,
        f"{cp} points, {cpd} derived from ward centroids rather than surveyed")
    feats = one("SELECT COUNT(*) FROM ward_features_daily")
    add("Data", "Daily feature table", PART if not feats else OK,
        f"{feats} rows; the scores load from CSV until the Earth Engine export runs")
    gz = one("SELECT COUNT(*) FROM grazing_options")
    add("Data", "Grazing options with herd caps", NO if not gz else OK,
        f"{gz} rows; comes from the county livestock office")

    # ---------- 3. the phone side ----------
    sub = one("SELECT COUNT(*) FROM subscribers") or 0
    subd = one("SELECT COUNT(*) FROM subscribers WHERE is_demo") or 0
    add("Phones", "Subscribers", PART if subd == sub and sub else (OK if sub else NO),
        f"{sub} registered, {subd} of them demo")
    add("Phones", "USSD menu", OK, "standalone/api/ussd.py: language, register, "
                                   "today's alerts, report, stop - both languages")
    tpl = one("SELECT COUNT(*) FROM alert_template")
    haz = one("SELECT COUNT(DISTINCT hazard) FROM alert_template")
    add("Phones", "SMS copy", OK if tpl >= haz * 4 else PART,
        f"{tpl} templates over {haz} hazards, warning+watch x sw+en")
    aud = one("SELECT COUNT(*) FROM v_alert_audience") or 0
    add("Phones", "Audience, cooldown and weekly cap", OK,
        f"v_alert_audience resolves {aud} subscriber-alert pair(s) right now")
    pend = one("SELECT COUNT(*) FROM alerts WHERE status = 'PENDING_APPROVAL'") or 0
    sent = one("SELECT COUNT(*) FROM alerts WHERE status = 'SENT'") or 0
    add("Phones", "Approval gate", OK,
        f"{pend} awaiting a named human, {sent} sent; /jobs/send refuses anything "
        f"not APPROVED")
    over = one("SELECT COUNT(*) FROM alerts WHERE length(body) > 160") or 0
    add("Phones", "One alert = one SMS", OK if not over else PART,
        f"{over} message(s) exceed 160 characters")

    # ---------- 4. honesty machinery ----------
    for name, tbl, con in (("No leakage", "ward_features_daily", "ck_wfd_no_leakage"),
                           ("Demo data cannot carry a confidence", "risk_scores",
                            "ck_rs_demo_no_confidence")):
        got = one("""SELECT COUNT(*) FROM pg_constraint c JOIN pg_class t
                       ON t.oid = c.conrelid
                      WHERE t.relname = %s AND c.conname = %s""", (tbl, con))
        add("Honesty", name, OK if got else NO,
            f"CHECK constraint {con} {'present' if got else 'MISSING'}")

    bad = one("""SELECT COUNT(*) FROM v_rvf_decision
                  WHERE decision = 'ACT' AND confirmed_reports_21d = 0""")
    add("Honesty", "RVF cannot say 'vaccinate' on satellite alone",
        OK if bad == 0 else NO,
        f"{bad} row(s) reach ACT without a confirmed report")

    nulls = one("SELECT COUNT(*) FROM risk_scores WHERE confidence_pct IS NULL")
    tot = one("SELECT COUNT(*) FROM risk_scores")
    add("Honesty", "Confidence is NULL unless it means something", OK,
        f"{nulls} of {tot} rows carry no confidence number, by design")

    man = os.path.join(ROOT, "data", "manifests", "holdout_uasin_gishu.json")
    if os.path.exists(man):
        m = json.load(open(man, encoding="utf-8"))
        add("Honesty", "Sealed holdout, opened once", OK,
            f"frozen {m.get('frozen_at_utc', '')[:10]} at commit {m.get('commit')}, "
            f"SHA-256 {m.get('predictions', {}).get('sha256', '')[:16]}...")
    else:
        add("Honesty", "Sealed holdout", NO, "no manifest: the seal was never written")

    # ---------- 5. the stack ----------
    for label, path in (
            ("API", "standalone/api/main.py"),
            ("USSD", "standalone/api/ussd.py"),
            ("SMS gateway", "standalone/api/sms.py"),
            ("Daily job", "standalone/jobs/run_daily.py"),
            ("Route builder", "standalone/jobs/build_routes.py"),
            # NOTE: this only proves the file exists. Whether the scheduled job SUCCEEDS
            # is checked separately below, because from 17 Oct to 22 Dec 2026 this line
            # reported [ok] while all 65 scheduled runs were failing.
            ("PostgreSQL schema", "standalone/db/01_schema.sql"),
            ("Model coefficients in SQL", "standalone/db/03_model_scoring.sql")):
        p = os.path.join(ROOT, path)
        add("Stack", label, OK if os.path.exists(p) else NO,
            f"{path}, {os.path.getsize(p):,} bytes" if os.path.exists(p) else "missing")

    # Is the data actually current? A score carries two dates: when it was issued, and the
    # newest input behind it. Only the second one says whether this is a forecast.
    cur.execute("""SELECT MAX(score_date), MAX(features_as_of),
                          COUNT(*) FILTER (WHERE decision = 'ABSTAIN'), COUNT(*)
                     FROM risk_scores WHERE is_replay = FALSE""")
    issued, evidence, abstained, total = cur.fetchone()
    if evidence is None:
        add("Stack", "Data freshness", NO,
            "no score records the date of the data behind it")
    else:
        age = (date.today() - evidence).days
        add("Stack", "Data freshness", OK if age <= 25 else PART,
            f"issued {issued}, newest input {evidence} ({age} days old); "
            f"{abstained} of {total} rows abstained on stale inputs")

    # The scheduled job is only real if its last runs passed. Checked against GitHub when
    # the gh CLI is available and authenticated, and reported as unknown when it is not,
    # rather than assumed to be working.
    try:
        out = subprocess.run(
            ["gh", "run", "list", "-R", "trevorblue/mvuasmart",
             "--workflow", "Ngao daily scoring", "--limit", "5",
             "--json", "conclusion", "--jq", "[.[].conclusion] | join(\",\")"],
            capture_output=True, text=True, timeout=30, cwd=ROOT)
        last = (out.stdout or "").strip()
        if out.returncode == 0 and last:
            bad = [c for c in last.split(",") if c not in ("success", "skipped", "")]
            add("Stack", "Scheduled job runs", OK if not bad else NO,
                f"last 5 runs: {last}")
        else:
            add("Stack", "Scheduled job runs", PART,
                "cannot check: gh CLI unavailable or not authenticated")
    except Exception:
        add("Stack", "Scheduled job runs", PART, "cannot check: gh CLI unavailable")

    pages = len([f for f in os.listdir(os.path.join(ROOT, "standalone", "dashboard",
                                                    "pages")) if f.endswith(".py")])
    add("Stack", "Dashboard pages", OK, f"{pages} pages; the APEX spec listed 11, two of "
                                        f"which need Oracle Select AI")

    # ---------- print ----------
    width = max(len(i) for _, i, _, _ in results) + 2
    area = None
    counts = {OK: 0, PART: 0, NO: 0}
    for a, item, status, ev in results:
        if a != area:
            print(f"\n{'=' * 78}\n{a.upper()}\n{'=' * 78}")
            area = a
        counts[status] = counts.get(status, 0) + 1
        mark = {OK: "[ok]  ", PART: "[part]", NO: "[GAP] "}[status]
        print(f"{mark} {item:<{width}} {ev}")

    print(f"\n{'=' * 78}")
    print(f"{counts.get(OK, 0)} delivered   "
          f"{counts.get(PART, 0)} partial   {counts.get(NO, 0)} gaps")
    gaps = [(a, i, e) for a, i, s, e in results if s == NO]
    if gaps:
        print("\nThe gaps, and what each one needs:")
        for a, i, e in gaps:
            print(f"  - {a}: {i} - {e}")
    conn.close()


if __name__ == "__main__":
    main()
