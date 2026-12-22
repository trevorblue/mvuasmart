"""Ngao API. FastAPI over PostgreSQL, replacing Oracle ORDS and the APEX pages.

What this serves
----------------
  GET  /health                     is the database up, and how fresh is the data
  GET  /wards                      the ward register
  GET  /risk?ward_id=&alert_type=  scored rows, the read contract the dashboard uses
  GET  /risk/{ward_id}             everything known about one ward today
  GET  /alerts/pending             what the alert engine drafted, awaiting approval
  POST /alerts/{id}/approve        an officer approves one; only then can it be sent
  POST /jobs/send                  fan out approved alerts as SMS
  POST /ussd                       Africa's Talking USSD callback
  POST /sms/inbound                Africa's Talking inbound SMS callback
  POST /sms/delivery               Africa's Talking delivery report callback
  GET  /scorecard                  hits, false alarms, average lead time

Two rules the code enforces rather than documents
-------------------------------------------------
1. An alert is never sent straight from a model. It is drafted, a human approves it, and
   only an APPROVED row can become an SMS. /jobs/send refuses anything else.
2. confidence_pct is returned as null when it is null. It is not replaced with the
   probability, or with 0, or with a dash. A confidence number that means nothing is a
   liability, so the absence is reported as an absence.

Run: uvicorn standalone.api.main:app --reload --port 8000
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import date
from typing import Any, Optional

import psycopg2
import psycopg2.extras
from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse

from ..config import load_env, redact
from . import sms as sms_gateway
from . import ussd as ussd_flow

# Read .env before anything asks for a setting. uvicorn imports this module once, so this
# runs once, at startup.
load_env()
DATABASE_URL = os.environ.get("DATABASE_URL", "")

app = FastAPI(
    title="Ngao API",
    version="2026.10",
    description="Ward-level early warnings for floods, drought and disease in Kenya.",
)

# The dashboard is served from a different port, so it is a cross-origin caller.
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("ALLOWED_ORIGINS", "*").split(","),
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@contextmanager
def db():
    if not DATABASE_URL:
        raise HTTPException(500, "DATABASE_URL is not set. Put it in .env; see "
                                 "standalone/.env.example.")
    conn = psycopg2.connect(DATABASE_URL)
    try:
        conn.autocommit = False
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def rows(conn, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def one(conn, sql: str, params: tuple = ()) -> Optional[dict[str, Any]]:
    r = rows(conn, sql, params)
    return r[0] if r else None


# ===== Health =====

@app.get("/health")
def health() -> dict:
    """Up, and honest about staleness.

    A dashboard showing last week's probabilities while looking live is worse than one
    that is plainly down, so the age of the newest scored row is part of the answer and
    anything over two days old is reported as STALE.
    """
    with db() as conn:
        r = one(conn, """SELECT MAX(score_date) AS latest_score,
                                COUNT(*) AS score_rows,
                                COUNT(DISTINCT ward_id) AS wards_scored,
                                -- The newest EVIDENCE date, not the newest issue date.
                                -- A re-score of old data moves score_date and leaves
                                -- this behind, which is the case /health must catch.
                                MAX(features_as_of) AS latest_features,
                                COUNT(*) FILTER (WHERE decision = 'ABSTAIN') AS abstained
                           FROM risk_scores WHERE is_replay = FALSE""")
        w = one(conn, "SELECT COUNT(*) AS wards FROM wards")
        job = one(conn, """SELECT job_name, status, started_at, finished_at
                             FROM job_runs ORDER BY started_at DESC LIMIT 1""")

    latest = r["latest_score"] if r else None
    age = (date.today() - latest).days if latest else None
    feats = r["latest_features"] if r else None
    # Scores can be re-issued from old inputs, so freshness is the age of the EVIDENCE.
    # Measured against the slowest input a daily alert depends on: final CHIRPS rainfall
    # publishes about three weeks late, so 25 days is the floor for "current".
    feat_age = (date.today() - feats).days if feats else None
    fresh = age is not None and age <= 2 and feat_age is not None and feat_age <= 25
    return {
        "status": "ok" if fresh else "STALE",
        "wards": w["wards"] if w else 0,
        "latest_score_date": str(latest) if latest else None,
        "data_age_days": age,
        "latest_features_as_of": str(feats) if feats else None,
        "features_age_days": feat_age,
        "abstained_rows": r["abstained"] if r else 0,
        "score_rows": r["score_rows"] if r else 0,
        "wards_scored": r["wards_scored"] if r else 0,
        "last_job": job,
    }


# ===== Read =====

@app.get("/wards")
def list_wards(county: Optional[str] = None) -> list[dict]:
    sql = """SELECT ward_id, county, ward_name, centroid_lat AS lat, centroid_lon AS lon,
                    area_km2 FROM wards"""
    params: tuple = ()
    if county:
        sql += " WHERE lower(county) = lower(%s)"
        params = (county,)
    with db() as conn:
        return rows(conn, sql + " ORDER BY county, ward_name", params)


@app.get("/risk")
def risk(
    ward_id: Optional[int] = None,
    county: Optional[str] = None,
    alert_type: Optional[str] = None,
    score_date: Optional[date] = None,
    decision: Optional[str] = Query(None, description="ACT, WATCH, ABSTAIN or NONE"),
    include_demo: bool = False,
    limit: int = Query(2000, le=10000),
) -> list[dict]:
    """The read contract. Everything the dashboard draws comes through here.

    include_demo defaults to false. Demo rows exist so a screen is not empty during a
    pitch, and they are excluded from every default read so they cannot be mistaken for a
    measurement. Asking for them is explicit, and each row that comes back says is_demo.
    """
    where = ["1=1"]
    params: list = []
    if not include_demo:
        where.append("COALESCE(is_demo, FALSE) = FALSE")
    if ward_id:
        where.append("ward_id = %s")
        params.append(ward_id)
    if county:
        where.append("lower(county) = lower(%s)")
        params.append(county)
    if alert_type:
        where.append("alert_type = %s")
        params.append(alert_type.upper())
    if score_date:
        where.append("score_date = %s")
        params.append(score_date)
    if decision:
        where.append("decision = %s")
        params.append(decision.upper())
    params.append(limit)

    with db() as conn:
        return rows(conn, f"""
            SELECT ward_id, ward_name, county, lat, lon, service, alert_type, alert_name,
                   hazard, score_date, probability, confidence_pct, confidence_basis,
                   decision, abstain_reason, model_version, validation, is_demo, colour
              FROM v_ward_risk_map
             WHERE {' AND '.join(where)}
             ORDER BY score_date DESC,
                      CASE decision WHEN 'ACT' THEN 0 WHEN 'WATCH' THEN 1 ELSE 2 END,
                      probability DESC NULLS LAST
             LIMIT %s""", tuple(params))


@app.get("/risk/{ward_id}")
def ward_detail(ward_id: int) -> dict:
    """One ward, every alert type, newest score for each."""
    with db() as conn:
        ward = one(conn, """SELECT ward_id, county, ward_name,
                                   centroid_lat AS lat, centroid_lon AS lon
                              FROM wards WHERE ward_id = %s""", (ward_id,))
        if not ward:
            raise HTTPException(404, f"no ward {ward_id}")
        scored = rows(conn, """
            SELECT DISTINCT ON (alert_type)
                   alert_type, alert_name, service, hazard, score_date, probability,
                   confidence_pct, confidence_basis, decision, abstain_reason,
                   model_version, validation, is_demo
              FROM v_ward_risk_map
             WHERE ward_id = %s AND COALESCE(is_demo, FALSE) = FALSE
             ORDER BY alert_type, score_date DESC""", (ward_id,))
        feats = one(conn, """SELECT feature_date, available_date, rain_7d_mm, rain_30d_mm,
                                    gfs_rain_d1_mm, gfs_rain_d2_mm, gfs_rain_d3_mm,
                                    soil_moist_top, rh_mean_pct, ndvi, vci3m
                               FROM ward_features_daily
                              WHERE ward_id = %s AND available_date <= CURRENT_DATE
                              ORDER BY feature_date DESC LIMIT 1""", (ward_id,))
    return {"ward": ward, "alerts": scored, "latest_features": feats}


@app.get("/scorecard")
def scorecard() -> list[dict]:
    with db() as conn:
        return rows(conn, """SELECT alert_type, period, alerts_sent, hits, false_alarms,
                                    avg_lead_days FROM v_scorecard
                              ORDER BY period DESC, alert_type""")


# ===== Approval =====

@app.get("/alerts/pending")
def pending_alerts(limit: int = Query(200, le=1000)) -> list[dict]:
    with db() as conn:
        return rows(conn, """
            SELECT a.alert_id, a.alert_type, a.hazard, a.severity, a.lang, a.body,
                   a.created_at, w.ward_name, w.county, r.probability, r.confidence_pct,
                   (SELECT COUNT(*) FROM v_alert_audience v WHERE v.score_id = a.score_id)
                     AS would_reach
              FROM alerts a
              JOIN wards w ON w.ward_id = a.ward_id
              LEFT JOIN risk_scores r ON r.score_id = a.score_id
             WHERE a.status = 'PENDING_APPROVAL'
             ORDER BY a.created_at DESC LIMIT %s""", (limit,))


@app.post("/alerts/{alert_id}/approve")
def approve(alert_id: int, approved_by: str = Body(..., embed=True)) -> dict:
    """A named human approves one alert. Nothing is sent before this happens."""
    with db() as conn, conn.cursor() as cur:
        cur.execute("""UPDATE alerts SET status = 'APPROVED', approved_by = %s,
                              approved_at = now()
                        WHERE alert_id = %s AND status = 'PENDING_APPROVAL'
                        RETURNING alert_id, alert_type, ward_id""",
                    (approved_by, alert_id))
        r = cur.fetchone()
    if not r:
        raise HTTPException(409, f"alert {alert_id} is not pending approval")
    return {"approved": r[0], "alert_type": r[1], "ward_id": r[2], "by": approved_by}


@app.post("/alerts/{alert_id}/reject")
def reject(alert_id: int, approved_by: str = Body(..., embed=True),
           reason: str = Body("", embed=True)) -> dict:
    with db() as conn, conn.cursor() as cur:
        cur.execute("""UPDATE alerts SET status = 'REJECTED', approved_by = %s,
                              approved_at = now()
                        WHERE alert_id = %s AND status = 'PENDING_APPROVAL'
                        RETURNING alert_id""", (approved_by, alert_id))
        r = cur.fetchone()
    if not r:
        raise HTTPException(409, f"alert {alert_id} is not pending approval")
    return {"rejected": alert_id, "by": approved_by, "reason": reason}


# ===== Send =====

@app.post("/jobs/send")
def send_approved(dry_run: bool = Body(True, embed=True),
                  limit: int = Body(500, embed=True)) -> dict:
    """Fan out approved alerts, one SMS per subscriber in the ward.

    dry_run defaults to true. Sending real SMS to real phone numbers is not something to
    do by accident, so the caller has to say so.

    The audience, the cooldown and the weekly cap all come from v_alert_audience, so this
    function decides nothing about who gets a message.
    """
    sent, failed, skipped = 0, 0, 0
    detail: list[dict] = []
    with db() as conn:
        work = rows(conn, """
            SELECT a.alert_id, a.score_id, a.alert_type, a.ward_id, a.body, a.lang,
                   v.subscriber_id, v.phone, v.preferred_lang
              FROM alerts a
              JOIN v_alert_audience v ON v.score_id = a.score_id
             WHERE a.status = 'APPROVED'
               AND a.lang = v.preferred_lang
             LIMIT %s""", (limit,))

        for w in work:
            if dry_run:
                skipped += 1
                detail.append({"phone": w["phone"], "alert_id": w["alert_id"],
                               "would_send": w["body"]})
                continue
            res = sms_gateway.send(w["phone"], w["body"])
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO messages
                                 (direction, channel, phone, subscriber_id, alert_id, body,
                                  provider_msg_id, cost, status)
                               VALUES ('OUT','SMS',%s,%s,%s,%s,%s,%s,%s)""",
                            (w["phone"], w["subscriber_id"], w["alert_id"], w["body"],
                             res.get("messageId"), res.get("cost"),
                             "SENT" if res.get("ok") else "FAILED"))
            if res.get("ok"):
                sent += 1
            else:
                failed += 1
                detail.append({"phone": w["phone"], "error": res.get("error")})

        if not dry_run:
            with conn.cursor() as cur:
                cur.execute("""UPDATE alerts SET status = 'SENT', sent_at = now()
                                WHERE status = 'APPROVED'
                                  AND alert_id IN (SELECT alert_id FROM messages
                                                    WHERE status = 'SENT')""")
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO job_runs (job_name, params, status, summary,
                                                     finished_at)
                               VALUES ('send', %s, 'DONE', %s, now())""",
                            (psycopg2.extras.Json({"limit": limit}),
                             psycopg2.extras.Json({"sent": sent, "failed": failed})))

    return {"dry_run": dry_run, "candidates": len(work), "sent": sent,
            "failed": failed, "skipped": skipped, "detail": detail[:50]}


# ===== Africa's Talking callbacks =====

@app.post("/ussd", response_class=PlainTextResponse)
async def ussd(request: Request) -> str:
    """The USSD callback. Africa's Talking posts a form and expects CON or END text back."""
    form = await request.form()
    with db() as conn:
        return ussd_flow.handle(
            conn,
            session_id=form.get("sessionId", ""),
            phone=form.get("phoneNumber", ""),
            text=form.get("text", ""),
        )


@app.post("/sms/inbound")
async def sms_inbound(request: Request) -> dict:
    """An inbound SMS. Stored, never auto-acted on.

    A report arrives as NEEDS_REVIEW and stays there until a human looks at it. That is
    what keeps a rumour from becoming a vaccination instruction.
    """
    form = await request.form()
    phone = form.get("from", "")
    body = form.get("text", "")
    with db() as conn, conn.cursor() as cur:
        cur.execute("""INSERT INTO messages (direction, channel, phone, body,
                                             provider_msg_id, status)
                       VALUES ('IN','SMS',%s,%s,%s,'RECEIVED')
                       RETURNING message_id""",
                    (phone, body, form.get("id")))
        message_id = cur.fetchone()[0]
        cur.execute("""SELECT ward_id FROM subscribers WHERE phone = %s""", (phone,))
        sub = cur.fetchone()
        if sub and sub[0]:
            cur.execute("""INSERT INTO reports (message_id, ward_id, report_type, source,
                                                review_status, payload)
                           VALUES (%s, %s, 'sms_text', 'SMS_KEYWORD', 'NEEDS_REVIEW', %s)""",
                        (message_id, sub[0], psycopg2.extras.Json({"text": body})))
    return {"received": message_id}


@app.post("/sms/delivery")
async def sms_delivery(request: Request) -> dict:
    """Delivery report. This is what makes the scorecard's reach column real."""
    form = await request.form()
    status = (form.get("status") or "").upper()
    mapped = {"SUCCESS": "DELIVERED", "SENT": "SENT", "SUBMITTED": "SENT"}.get(status, "FAILED")
    with db() as conn, conn.cursor() as cur:
        cur.execute("""UPDATE messages SET status = %s WHERE provider_msg_id = %s""",
                    (mapped, form.get("id")))
        n = cur.rowcount
    return {"updated": n, "status": mapped}
