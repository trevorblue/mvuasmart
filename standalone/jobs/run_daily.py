"""The daily job. One command, start to finish, and it records whether it worked.

What it does, in order
----------------------
  1. export   pull today's forecast and satellite data from Google Earth Engine
  2. score    run the trained models and the rules over every ward
  3. load     write the scored rows into PostgreSQL
  4. draft    turn ACT and WATCH rows into alerts, PENDING_APPROVAL
  5. report   print what changed, and leave a job_runs row behind

Step 4 drafts. It does not send. Sending is a separate call that a human triggers after
approving, which is the one design decision in this whole system that keeps a model from
texting a farmer unsupervised.

Every step is skippable, because they fail for different reasons and you rarely want to
redo all of them. Earth Engine rate-limits; the models do not.

Usage
-----
  python standalone/jobs/run_daily.py                   everything
  python standalone/jobs/run_daily.py --skip-export     models and database only
  python standalone/jobs/run_daily.py --as-of 2026-10-15
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
from datetime import date

import psycopg2
import psycopg2.extras

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PY = sys.executable
sys.path.insert(0, os.path.dirname(HERE))

from config import database_url, redact  # noqa: E402


def run(label: str, args: list[str], cwd: str) -> tuple[bool, str]:
    print(f"\n--- {label} ---")
    print("  " + " ".join(os.path.basename(a) if os.sep in a else a for a in args))
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    out = (p.stdout or "") + (p.stderr or "")
    for line in out.strip().splitlines()[-25:]:
        print("  " + line)
    if p.returncode != 0:
        print(f"  FAILED (exit {p.returncode})")
    return p.returncode == 0, out


def connect():
    url = database_url()
    print(f"connecting to {redact(url)}")
    return psycopg2.connect(url)


def draft_alerts(conn, as_of: str) -> dict:
    """Turn today's ACT and WATCH scores into alerts awaiting approval.

    One alert per (score, language), because a ward has Swahili and English speakers in it
    and the body differs. The audience is not resolved here: v_alert_audience does that at
    send time, so the cooldown and the weekly cap are evaluated against the moment of
    sending rather than the moment of drafting.

    ON CONFLICT is not available here (alerts has no natural key), so the NOT EXISTS
    guard is what makes a second run of the day a no-op instead of a duplicate.
    """
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO alerts (score_id, alert_type, ward_id, hazard, severity, lang,
                                body, status)
            SELECT r.score_id, r.alert_type, r.ward_id, t.hazard,
                   CASE r.decision WHEN 'ACT' THEN 'warning' ELSE 'watch' END,
                   tpl.lang,
                   -- {ward} and {conf} filled here; a null confidence has its whole
                   -- sentence removed rather than left as a bare "Confidence".
                   --
                   -- The per-cent signs are doubled because psycopg2 runs Python
                   -- percent-formatting over the whole query string, comments included,
                   -- and treats a lone per-cent sign as a parameter placeholder. They
                   -- are single characters by the time PostgreSQL sees them.
                   replace(
                     CASE WHEN r.confidence_pct IS NULL
                          THEN replace(replace(replace(replace(tpl.body,
                                 ' Uhakika {conf}%%.', ''), ' Confidence {conf}%%.', ''),
                                 'Uhakika {conf}%%.', ''), 'Confidence {conf}%%.', '')
                          ELSE replace(tpl.body, '{conf}',
                                       round(r.confidence_pct)::text)
                     END,
                     '{ward}', w.ward_name),
                   'PENDING_APPROVAL'
              FROM risk_scores r
              JOIN wards w        ON w.ward_id = r.ward_id
              JOIN alert_types t  ON t.alert_type = r.alert_type
              JOIN alert_template tpl
                     ON tpl.hazard = t.hazard
                    AND tpl.severity = CASE r.decision WHEN 'ACT' THEN 'warning'
                                                       ELSE 'watch' END
             WHERE r.score_date = %s
               AND r.is_replay = FALSE
               AND COALESCE(r.is_demo, FALSE) = FALSE
               AND r.decision IN ('ACT','WATCH')
               AND NOT EXISTS (SELECT 1 FROM alerts a
                                WHERE a.score_id = r.score_id AND a.lang = tpl.lang)
            RETURNING alert_id""", (as_of,))
        drafted = len(cur.fetchall())

    with conn.cursor() as cur:
        cur.execute("""SELECT alert_type, COUNT(*) FROM alerts
                        WHERE status = 'PENDING_APPROVAL'
                        GROUP BY alert_type ORDER BY alert_type""")
        pending = dict(cur.fetchall())

    # A score at ACT or WATCH whose hazard has no matching SMS copy joins to nothing and
    # is dropped without any error at all. On the first run of this port that silently
    # lost 34 wards. 02_alert_types.sql now refuses to install an incomplete set, and this
    # is the second line of defence: if any score still finds no wording, say so here.
    with conn.cursor() as cur:
        cur.execute("""
            SELECT r.alert_type, r.decision, COUNT(*)
              FROM risk_scores r
              JOIN alert_types t ON t.alert_type = r.alert_type
             WHERE r.score_date = %s
               AND r.is_replay = FALSE
               AND COALESCE(r.is_demo, FALSE) = FALSE
               AND r.decision IN ('ACT','WATCH')
               AND NOT EXISTS (
                     SELECT 1 FROM alert_template tpl
                      WHERE tpl.hazard = t.hazard
                        AND tpl.severity = CASE r.decision WHEN 'ACT' THEN 'warning'
                                                           ELSE 'watch' END)
             GROUP BY r.alert_type, r.decision ORDER BY r.alert_type""", (as_of,))
        orphans = cur.fetchall()
    if orphans:
        lost = sum(n for _, _, n in orphans)
        print(f"  WARNING: {lost} scores at ACT or WATCH have no SMS copy and were "
              f"NOT drafted:")
        for code, decision, n in orphans:
            print(f"    {code} {decision}: {n} wards")

    # A ward whose weather says ACT but which has no confirmed livestock report must not
    # be told to vaccinate. The B3 decision view decides that; this reports it so the
    # number is visible in the log rather than only in the database.
    with conn.cursor() as cur:
        cur.execute("""SELECT COUNT(*) FROM v_rvf_decision
                        WHERE abstain_reason IS NOT NULL""")
        held = cur.fetchone()[0]

    print(f"  drafted {drafted} alerts; {sum(pending.values())} now pending")
    if pending:
        print("  by type: " + ", ".join(f"{k} {v}" for k, v in pending.items()))
    if held:
        print(f"  {held} B3 wards held at WATCH: weather favours RVF but no confirmed "
              f"livestock report")
    return {"drafted": drafted, "pending": pending, "b3_held_at_watch": held,
            "undrafted_for_missing_copy": [
                {"alert_type": c, "decision": d, "wards": n} for c, d, n in orphans]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default=date.today().isoformat())
    ap.add_argument("--skip-export", action="store_true",
                    help="skip Earth Engine; score from whatever is already exported")
    ap.add_argument("--skip-score", action="store_true")
    ap.add_argument("--skip-draft", action="store_true")
    ap.add_argument("--counties", default="uasin_gishu,garissa,wajir,mandera,"
                                          "tana_river,kilifi,kajiado")
    a = ap.parse_args()

    summary: dict = {"as_of": a.as_of, "steps": {}}
    conn = connect()
    with conn, conn.cursor() as cur:
        cur.execute("""INSERT INTO job_runs (job_name, params, status)
                       VALUES ('daily', %s, 'RUNNING') RETURNING job_id""",
                    (psycopg2.extras.Json(vars(a)),))
        job_id = cur.fetchone()[0]
    print(f"job_runs id {job_id}, as of {a.as_of}")

    failed: list[str] = []
    # Set before the try, because the finally block writes it back to job_runs and an
    # unexpected exception must still leave an honest FAILED row rather than crash on an
    # unbound name and leave the job RUNNING for ever.
    status = "FAILED"
    try:
        # 1. Refresh the inputs. Allowed to fail per source: the scorers abstain on any
        # input that is too old and say so, instead of dating stale data as today's.
        #
        # FIXED 22 Dec 2026. This used to call
        #     04_ee_export.py --county X --as-of Y
        # but that script takes a SUBCOMMAND (gfs, ndvi, static...) and has no --as-of, so
        # the call failed every single day and the job silently re-scored whatever was
        # already on disk. The newest forecast on disk was 31 January 2026.
        if not a.skip_export:
            ok, _ = run("refresh inputs",
                        [PY, os.path.join("data", "pipelines", "10_live_refresh.py"),
                         "--as-of", a.as_of], cwd=ROOT)
            if not ok:
                failed.append("refresh")
            summary["steps"]["refresh"] = {"ok": ok}

        # 2. Score. This is the step that must not fail silently.
        if not a.skip_score:
            ok, out = run("score all wards",
                          [PY, os.path.join("data", "models", "score_all_wards.py"),
                           "--as-of", a.as_of], cwd=ROOT)
            if not ok:
                raise SystemExit("scoring failed; nothing was loaded")
            summary["steps"]["score"] = {"ok": True}

        # 3. Load.
        csv = os.path.join(ROOT, "db", "load", f"risk_scores_{a.as_of}.csv")
        if not os.path.exists(csv):
            found = sorted(glob.glob(os.path.join(ROOT, "db", "load", "risk_scores_*.csv")))
            if not found:
                raise SystemExit("no scored CSV to load")
            csv = found[-1]
            print(f"\n  no CSV for {a.as_of}; loading {os.path.basename(csv)}")
        ok, _ = run("load into postgres",
                    [PY, os.path.join("standalone", "db", "load_data.py"),
                     "--scores", csv], cwd=ROOT)
        if not ok:
            raise SystemExit("load failed")
        summary["steps"]["load"] = {"csv": os.path.basename(csv)}

        # 4. Draft.
        if not a.skip_draft:
            print("\n--- draft alerts ---")
            with conn:
                summary["steps"]["draft"] = draft_alerts(conn, a.as_of)

        status = "DONE"
        summary["export_failures"] = failed

    except SystemExit as exc:
        summary["error"] = str(exc)
        print(f"\nFAILED: {exc}")
    except Exception as exc:
        # Anything unexpected is still recorded, with the type, so the job_runs row says
        # what went wrong instead of only that something did.
        summary["error"] = f"{type(exc).__name__}: {exc}"
        print(f"\nFAILED: {type(exc).__name__}: {exc}")
        raise
    else:
        print("\ndone")
    finally:
        with conn, conn.cursor() as cur:
            cur.execute("""UPDATE job_runs SET status = %s, summary = %s,
                                  error_text = %s, finished_at = now()
                            WHERE job_id = %s""",
                        (status, psycopg2.extras.Json(summary),
                         summary.get("error"), job_id))
        conn.close()

    print(json.dumps(summary, indent=2, default=str))
    sys.exit(0 if status == "DONE" else 1)


if __name__ == "__main__":
    main()
