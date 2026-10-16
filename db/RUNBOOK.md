# Runbook: apply the four fixes to NgaoDB

**Status: NOT APPLIED.** I tried at 21:40 EAT on 15 October 2026 and the ORDS endpoint
returned **403 Forbidden** on every request, including `select 1 from dual`. The same
endpoint and the same credentials in `.env` worked at about 19:00 the same evening, when
I read the alert and risk-score tables successfully. So something changed server side
between those times — most likely the ADMIN password was rotated, or REST access for the
`admin` schema was turned off.

Nothing is wrong with the scripts. They need someone whose credentials currently work.

---

## Why this matters, in one table

What a judge sees today if nothing is applied:

| Problem | Evidence from the live database |
|---|---|
| **Confidence is invented** | Ward 27017: `probability = 0`, `confidence_pct = 84`, `decision = NONE`. The confidence range is 55–84 whether the decision is NONE or ACT — identical |
| **It is in the messages** | **162 message bodies** carry a percentage that came from nowhere |
| **No trained model is used** | `model_version` is `heuristic-v0.1-replay` and `heuristic-v0-demo` |
| **2006 rows look live** | 90 alerts, `sent_at` 2006-10-22 → 2006-11-19, `approved_by = REPLAY_DEMO`, status SENT, no demo flag |
| **B1 is mislabelled** | `alert_type = 'B1'` carries `hazard = 'rvf'`. B1 is river flood; RVF is B3 |
| **Half the services are absent** | Only six alert types exist: A1–A5 and B1 |

---

## Apply in this order

Each is idempotent — safe to run twice.

```
db/fixes/01_alert_types.sql        adds B2,B3,B4,C1,C2,C3; moves RVF to B3; B1 becomes
                                   river flood; adds Swahili and English templates
db/fixes/02_honest_demo_rows.sql   adds is_demo to alerts and messages, flags every
                                   unreal row, rebuilds v_scorecard to exclude them
db/fixes/03_c2_c3_routing.sql      derives C2 from B3 and C3 from A3, sharing the
                                   parent's score_id so they cannot drift
db/fixes/04_model_scoring.sql      creates model_coefficients, model_intercept and
                                   model_calibration, and loads the trained A1 and A2
                                   models as data so Oracle scores in pure SQL
```

Then load the real scores:

```
db/load/risk_scores_2026-10-15.csv   475 rows, 163 wards, 7 alert types
```

### Option A — SQL Developer Web (simplest)

1. Open NgaoDB → **Database Actions** → **SQL**
2. Paste each file's contents in the order above and run it
3. For the CSV: **Data Load** → **Load Data** → upload into a staging table, then insert
   into `risk_scores`

### Option B — the repository's own helper

Put working credentials in `.env`, then:

```
cd data/pipelines
python -c "import db; db.run(open('../../db/fixes/01_alert_types.sql').read(), quiet=False)"
python -c "import db; db.run(open('../../db/fixes/02_honest_demo_rows.sql').read(), quiet=False)"
python -c "import db; db.run(open('../../db/fixes/03_c2_c3_routing.sql').read(), quiet=False)"
python -c "import db; db.run(open('../../db/fixes/04_model_scoring.sql').read(), quiet=False)"
```

`.env` needs `NGAO_ADB_ADMIN_PASSWORD` (or a loader account) and `NGAO_ORDS_URL`.

---

## Checks after each step

**After 01 — twelve alert types, and B1 is a river:**
```sql
SELECT alert_type, hazard, name FROM alert_types ORDER BY alert_type;
-- expect 12 rows; B1 hazard river_flood; B3 hazard rvf
```

**After 02 — demo rows flagged and off the scorecard:**
```sql
SELECT is_demo, COUNT(*) FROM alerts GROUP BY is_demo;
-- expect about 90 rows with is_demo = 'Y' (the 2006 replay)
SELECT COUNT(*) FROM v_scorecard;
-- must count only real graded alerts
```

**After 03 — C2 and C3 exist and have not drifted:**
```sql
SELECT c.alert_id, c.alert_type FROM alerts c JOIN alerts p
  ON p.alert_id = c.derived_from_alert_id
 WHERE c.alert_type IN ('C2','C3')
   AND (c.probability <> p.probability OR c.score_id <> p.score_id);
-- MUST RETURN ZERO ROWS
```

**After 04 — Oracle can score without Python:**
```sql
SELECT alert_type, COUNT(*) FROM model_coefficients GROUP BY alert_type;
-- expect A1 and A2
```

**The one that matters most — no invented confidence left:**
```sql
SELECT COUNT(*) FROM risk_scores
 WHERE confidence_pct IS NOT NULL
   AND model_version LIKE 'heuristic%';
-- should be zero once the real scores replace the heuristic rows
```

---

## The confidence column — please read before wiring the dashboard

In `db/load/risk_scores_*.csv`, `confidence_pct` is **NULL on purpose**, and
`confidence_basis` says why.

There is no honest way to turn one calibrated probability into a separate confidence
number. **The probability already is the uncertainty.** A second number beside it can
only be decoration, and decoration is exactly what we are removing.

Two alert types do carry a real measured value:

| Alert | What confidence means there | Why it is real |
|---|---|---|
| **A2** | share of the last five GFS runs expecting a 20 mm day | a counted frequency of model agreement |
| **B4** | the blend weight for that county | how much is model and how much is persistence |

Everything else: `confidence_pct = NULL`,
`confidence_basis = 'none: probability is the uncertainty'`.

**On screen, show the probability. Do not invent a confidence.**

---

## If you would rather not touch the database tonight

Then the **minimum** honest change is to stop displaying the invented number:

```sql
-- Hide, do not delete. Reversible.
UPDATE risk_scores SET confidence_pct = NULL
 WHERE model_version LIKE 'heuristic%';
COMMIT;
```

and have the dashboard show `probability` instead. That single statement removes the
claim that cannot be defended, and leaves everything else as it is.
