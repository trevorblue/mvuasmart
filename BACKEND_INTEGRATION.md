# Ngao — Backend Integration Guide

**Written for whoever wires the models to the dashboard, the API and the SMS bridge.**

> **CORRECTION, 22 December 2026.** The A1 and A2 accuracy figures in this document were
> superseded. Eight of 31 wards had no rainfall record and the labels were reading that
> silence as "no event", which inflated both models; A2 then failed a newly sealed season.
> This document is kept as written. The corrected figures and the measurements are in
> [`docs/ACCURACY_CORRECTION.md`](docs/ACCURACY_CORRECTION.md).

You should be able to do everything here without talking to anyone. If something is
missing, it is called out explicitly rather than left for you to discover.

**Fastest useful path:** read §0, run §2, then §3. That is about an hour and it replaces
every invented number on the dashboard with a real one.

---

# §0 — READ THIS FIRST ⚠️

## The dashboard is currently serving numbers that were made up

Verified against NgaoDB directly on 15 October 2026:

| Problem | The evidence |
|---|---|
| **`confidence_pct` is unrelated to risk** | Ward 27017: `probability = 0`, `confidence_pct = 84`, `decision = NONE` |
| It is the same at every risk level | `NONE` rows: confidence 55–84. `ACT` rows: 60–84. **Identical range** |
| **It is already in the messages** | **162 message bodies** carry a percentage that came from nowhere |
| **No trained model is in use** | `model_version` = `heuristic-v0.1-replay`, `heuristic-v0-demo` |
| **2006 replay rows look live** | 90 alerts, `sent_at` 2006-10-22 → 2006-11-19, `approved_by = REPLAY_DEMO`, status `SENT`, no demo flag |
| **B1 is mislabelled** | `alert_type = 'B1'` carrying `hazard = 'rvf'`. B1 is river flood; RVF is B3 |
| **Half the services do not exist** | Only 6 alert types in the table: A1–A5 and B1 |

**If a judge clicks a ward and sees "84% confidence" where the model says 0% risk, there
is no answer to "where does 84 come from?"**

**All four fixes are written, tested and waiting.** §2 applies them.

## Why I could not apply them myself

Our ORDS endpoint returned **403 Forbidden** on every request from about 19:00 on
15 October, including `select 1 from dual`. The same credentials in `.env` worked at
about 17:00 the same evening. Most likely the ADMIN password was rotated or REST access
for the `admin` schema was switched off.

**Nothing is wrong with the scripts. They need credentials that currently work.**

---

# §1 — THE SHAPE OF THE SYSTEM

```
  FREE SATELLITE + FORECAST DATA
  GFS · CHIRPS · MODIS · ERA5-Land · GloFAS · JRC · WorldCover · WorldPop
                    │
                    ▼
  data/pipelines/   01_wards  02_chirps  03_openmeteo  04_ee_export
                    05_gfd_flood_labels  06/07/08/09_cholera  db.py
                    │   (downloads to data/raw_exports/<county>/)
                    ▼
  data/models/      features.py  →  train.py  →  thresholds.py
                    rules.py  drought_forecast.py  cholera_risk.py
                    │
        ┌───────────┴────────────┐
        ▼                        ▼
  score_all_wards.py      export_scoring_sql.py
  (CSV of today's         (models as SQL, so Oracle
   scores, 475 rows)       scores with NO Python)
        │                        │
        ▼                        ▼
  db/load/*.csv            db/fixes/04_model_scoring.sql
        └───────────┬────────────┘
                    ▼
            ORACLE AUTONOMOUS DATABASE
            risk_scores → alerts → messages
                    │
        ┌───────────┼───────────┐
        ▼           ▼           ▼
      APEX        ORDS API    SMS / USSD
```

**The key design decision:** the models travel into Oracle **as data** — coefficients in
one table, a calibration lookup in another. Scoring is then one `SELECT`. **No Python
runtime, no OML4Py, no server to keep alive.** A logistic regression is a weighted sum
through a sigmoid; isotonic calibration is a step function. Both are just numbers.

---

# §2 — APPLY THE FIXES (about 1 hour) ⚠️

Run **in this order**. Each is idempotent — safe to run twice.

| # | File | What it does |
|---|---|---|
| 1 | `db/fixes/01_alert_types.sql` | Adds B2, B3, B4, C1, C2, C3. Moves RVF from B1 to B3; B1 becomes river flood. Swahili + English templates |
| 2 | `db/fixes/02_honest_demo_rows.sql` | Adds `is_demo` to `alerts` and `messages`, flags every unreal row, rebuilds `v_scorecard` to exclude them |
| 3 | `db/fixes/03_c2_c3_routing.sql` | Derives C2 from B3 and C3 from A3, sharing the parent's `score_id` so they cannot drift |
| 4 | `db/fixes/04_model_scoring.sql` | Creates `model_coefficients`, `model_intercept`, `model_calibration` and loads A1 and A2 |

### Option A — SQL Developer Web (easiest)

1. NgaoDB → **Database Actions** → **SQL**
2. Paste each file in order and run
3. For `db/load/risk_scores_2026-10-15.csv`: **Data Load → Load Data**, into a staging
   table, then insert into `risk_scores`

### Option B — the repo's own helper

Put working credentials in `.env`, then:

```bash
cd data/pipelines
python -c "import db; db.run(open('../../db/fixes/01_alert_types.sql').read(), quiet=False)"
python -c "import db; db.run(open('../../db/fixes/02_honest_demo_rows.sql').read(), quiet=False)"
python -c "import db; db.run(open('../../db/fixes/03_c2_c3_routing.sql').read(), quiet=False)"
python -c "import db; db.run(open('../../db/fixes/04_model_scoring.sql').read(), quiet=False)"
```

`.env` needs `NGAO_ADB_ADMIN_PASSWORD` (or a loader account) and `NGAO_ORDS_URL`.

### Verify after each step

```sql
-- after 01: expect 12 rows, B1 = river_flood, B3 = rvf
SELECT alert_type, hazard, name FROM alert_types ORDER BY alert_type;

-- after 02: expect ~90 rows flagged Y (the 2006 replay)
SELECT is_demo, COUNT(*) FROM alerts GROUP BY is_demo;

-- after 03: MUST RETURN ZERO ROWS (a non-zero result means a child drifted)
SELECT c.alert_id, c.alert_type FROM alerts c
  JOIN alerts p ON p.alert_id = c.derived_from_alert_id
 WHERE c.alert_type IN ('C2','C3')
   AND (c.probability <> p.probability OR c.score_id <> p.score_id);

-- after 04: expect A1 and A2
SELECT alert_type, COUNT(*) FROM model_coefficients GROUP BY alert_type;
```

### If you would rather not touch the schema tonight

**The minimum honest change is one reversible statement:**

```sql
UPDATE risk_scores SET confidence_pct = NULL WHERE model_version LIKE 'heuristic%';
COMMIT;
```

Then show `probability` on screen. That removes the only claim that cannot be defended.

---

# §3 — LOAD THE REAL SCORES

**File:** `db/load/risk_scores_2026-10-15.csv`
**Contents:** 475 rows · 163 wards · 7 alert types · **no schema change needed**

| Column | Meaning |
|---|---|
| `ward_id` | Joins to `wards.ward_id` |
| `score_date` | The day the score is for |
| `alert_type` | A1, A2, A3, A4, B2, B4, B4_OBS |
| `raw_score` | Model output before calibration |
| `probability` | **Calibrated probability — show THIS** |
| `decision` | ACT / WATCH / NONE |
| `model_version` | e.g. `ngao-logistic-2026.10` |
| `confidence_pct` | **NULL by design** unless a real measure exists |
| `confidence_basis` | Says why it is NULL, or what it means |
| `validation` | The honest status of that alert type |
| `is_replay`, `is_demo` | Both `N` — these are real |

**Regenerate for any date:**
```bash
python data/models/score_all_wards.py --as-of 2026-10-16
```

## ⚠️ The confidence column — read before wiring the UI

`confidence_pct` is **NULL on purpose** in most rows.

**There is no honest way to turn one calibrated probability into a separate confidence
number. The probability already *is* the uncertainty.** A second number beside it can
only be decoration — and decoration is exactly what we are removing.

Two alert types carry a **real measured** value:

| Alert | What it means there | Why it is real |
|---|---|---|
| **A2** | share of the last 5 GFS runs expecting a 20mm day | a counted frequency of model agreement |
| **B4** | the blend weight for that county | how much is model vs persistence |

**On screen: show `probability`. Show `confidence_basis` as a tooltip. Do not invent a
confidence.**

---

# §4 — WHAT TO EXPOSE IN THE API

`docs/API_CONTRACT.md` has the full contract. The essentials:

**Expose:** `ward_id`, `alert_type`, `probability`, `decision`, `model_version`,
`validation`, `confidence_basis`, `score_date`, `reason`

**Do not expose as a headline:** `confidence_pct` (NULL on most rows), `raw_score`
(uncalibrated)

**Always carry `validation` through to the response.** It is how a consumer knows that
B3 is unvalidated and A1 is not. Example:

```json
{
  "ward_id": 27025,
  "ward_name": "Soy",
  "alert_type": "A1",
  "probability": 0.82,
  "decision": "ACT",
  "model_version": "ngao-logistic-2026.10",
  "validation": "validated: ROC-AUC 0.948, Brier skill +0.109, leave-one-season-out",
  "confidence_pct": null,
  "confidence_basis": "none: probability is the uncertainty",
  "score_date": "2026-10-15"
}
```

**Because of `04_model_scoring.sql`, an ORDS endpoint can compute this live in SQL.** You
do not need to call Python to serve a prediction.

---

# §5 — ARE PREDICTIONS LIVE, AND DO THEY STAY CURRENT?

**Live: yes.** Oracle computes each ward's probability from that day's features using the
coefficient tables. Nothing is a stored fixed answer.

**Current: yes, *if* something refreshes the input data.**

| Layer | Automatic? |
|---|---|
| Scoring from stored features | ✅ Yes — one SQL SELECT |
| Serving over API / APEX / SMS | ✅ Yes |
| **Fetching tomorrow's GFS and NDVI** | ❌ **No — not scheduled** |
| Retraining | ❌ Manual, and should stay manual |

## ⚠️ The one job nobody has scheduled

The pipelines exist and run on command. **Nothing runs them on a schedule.** That is the
difference between "live" and "live if someone remembers."

**Daily, early morning (GFS 00z lands ~06:00 EAT):**
```bash
python data/pipelines/04_ee_export.py gfs --county uasin_gishu --seasons 2026-2026 --fetch
python data/models/score_all_wards.py --as-of $(date +%F)
# then load db/load/risk_scores_<date>.csv into risk_scores
```

**Every 16 days (new MODIS NDVI composite):**
```bash
python data/pipelines/04_ee_export.py ndvi_raw --county <county> --start <s> --end <e> --fetch
python data/models/drought_status.py --county <county> --as-of $(date +%F)
python data/models/drought_forecast.py --county <county>
```

**After any retrain:**
```bash
python data/models/train.py --county uasin_gishu
python data/models/export_scoring_sql.py --county uasin_gishu
# apply the regenerated db/fixes/04_model_scoring.sql
```

Either a cron job on a small VM, or an APEX Automation calling the load. **Until this
exists, scores are a snapshot of 15 October 2026.**

---

# §6 — WHERE EVERYTHING LIVES

| Path | What |
|---|---|
| `data/raw_exports/<county>/` | All downloaded data: GFS, ECMWF, CHIRPS, masked NDVI 2001–2026, ERA5-Land, GloFAS, static terrain/land cover, flood extent for 4 events, ward boundaries |
| `data/reference/climate_outlooks/` | ICPAC OND 2026, FSNWG El Niño report, NOAA ENSO, **ONI 1950–2026** |
| `data/reference/dryers/` | `dryer_sites.csv` (published facts only), `dryer_sites_demo.csv` (gaps filled, each named in `demo_fields`) |
| `data/reference/cholera/` | Extracted bulletin CSVs + `oew_pdfs/` (WHO regional bulletins) |
| **`data/models/artifacts/`** | **All measured results and trained coefficients** |
| `db/fixes/` | The four SQL files |
| `db/load/` | Real scored rows, ready to load |
| `db/RUNBOOK.md` | Apply order + verification queries |

**Not in git (deliberate):** `.env` (secrets), `data/reference/cholera/pdfs/` (367 MB,
re-downloadable), `__pycache__`.

## The result files worth reading

| File | What it proves |
|---|---|
| `artifacts/B4_ENSO_VALIDATION.md` | Drought forecast works in La Niña **and** El Niño, all 5 counties |
| `artifacts/B4_DROUGHT_FORECAST_RESULT.md` | The forecast result + the ablation that removed ocean indices |
| `artifacts/RVF_2018_RESULT.md` | **The honest failure.** Read before saying anything about RVF |
| `artifacts/replay_b1_river_flood.json` | B1's threshold test |
| `artifacts/flood_susceptibility_validation.csv` | The 3-of-3 held-out flood proof |
| `artifacts/model_shootout_uasin_gishu.json` | Why logistic beat XGBoost/LightGBM/CatBoost |
| `artifacts/thresholds_uasin_gishu.json` | The cost curve behind A2 = 0.15 |

---

# §7 — RUN ANYTHING

```bash
# tests — expect 31 passed
cd data/models && python -m pytest tests/ -q

# train A1 and A2
python data/models/train.py --county uasin_gishu

# thresholds (the 0.15 decision)
python data/models/thresholds.py --county uasin_gishu

# export models as SQL for Oracle
python data/models/export_scoring_sql.py --county uasin_gishu

# score every ward
python data/models/score_all_wards.py --as-of 2026-10-15

# drought: observed, and the 48-day forecast
python data/models/drought_status.py --county garissa --as-of 2026-10-15
python data/models/drought_forecast.py --county garissa

# La Niña-only validation
python data/models/drought_forecast.py --county mandera \
    --test-years 2010,2011,2017,2020,2021,2022,2025 --label lanina

# the honest replays
python data/models/replay_rvf_2018.py
python data/models/replay_river_flood.py

# A5 dryer plan
python data/models/dryer_booking.py --county uasin_gishu --date 2026-10-16

# C1 cholera index
python data/models/cholera_risk.py --as-of 2026-10-15

# model family comparison
python data/models/model_shootout.py --county uasin_gishu
```

---

# §8 — THINGS THAT WILL BITE YOU

**Learned the hard way. Each produced plausible, wrong numbers.**

1. **`gfs_d1_mm` is TODAY, not tomorrow.** Verified by lag correlation (0.381 at lag 0,
   0.276 at lag 1). The 48-hour window is `d2+d3`.
2. **`confidence_pct` must stay NULL** unless `confidence_basis` names a real measure.
3. **Demo data may fill a screen, never a performance number.** `is_demo` and
   `demo_fields` exist to enforce this; `v_scorecard` excludes demo rows.
4. **Never read the sealed holdout.** `open_split()` raises `SealedHoldout`. 2019 and
   2021 for Uasin Gishu are reserved.
5. **Every row has an `available_date`.** Nothing may be used before it. `assert_no_leakage()`
   fails the build if violated.
6. **CHIRPS downloads need backoff.** Without it, 93 of 120 months silently came back
   "missing" while every URL was fine.
7. **Windows globs are case-insensitive.** `*.pdf` and `*.Pdf` return the same files and
   will double-count.
8. **C1 is county-level, permanently.** The code refuses to emit a ward-level cholera
   figure. Do not add one in the UI.
9. **B3 cannot reach ACT** without livestock data. That is deliberate, not a bug.

---

# §9 — WHAT IS NOT FINISHED

| Item | State | Owner |
|---|---|---|
| **Apply the 4 SQL files** | Written, tested, **not applied** | Whoever has working DB credentials |
| **Daily scheduled job** | Commands exist, **not scheduled** | Backend |
| **Open the sealed holdout** | Never opened; preconditions met | Team decision |
| C1 calibration | Case data obtained (3,939–12,172 cases, 14 counties); parser ~1h | Data side |
| B1 forecast lead time | CDS key configured; reforecast pending | Data side |
| **B3 stage 2** | **No public dataset exists.** KABS is partner-run | Needs a data partnership |
| A1/A2 for herder counties | Uasin Gishu only | Needs GFS export per county |
| Soil layer | Specified, never built. **Nothing claims soil awareness** | Deferred |

---

# §10 — IF SOMETHING IS WRONG

1. **A number looks implausible** → check `validation` and `model_version` on that row.
   `heuristic-*` means it is still an old demo row.
2. **An alert fires everywhere** → that is often correct for regional hazards (B3 stage 1
   is *meant* to be regional). Check `stage` and `audience`.
3. **Scores are stale** → nothing is scheduled. See §5.
4. **A C2/C3 row disagrees with its parent** → run the drift query in §2. It must return
   zero rows.
5. **You do not know what a term means** → `data/GLOSSARY.md` explains every one in plain
   English, with the bug it caused here.

---

**Start at §0. Run §2. Then §3. Everything else can wait.**

Other documents: `PITCH_REPORT.md` (the full project story and figures) ·
`EVIDENCE.md` (how we know it works) · `WORK_IN_PROGRESS.txt` (open items) ·
`data/GLOSSARY.md` (every term) · `db/RUNBOOK.md` (SQL detail).
