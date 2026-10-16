# Ngao, standalone

**Everything in this folder runs the whole project with no Oracle account, no wallet, no APEX, and no teammate.** Free tiers only.

---

## Why this can exist at all

The models were exported as **plain coefficients and a lookup table**, not as a serialised Python object or an Oracle Machine Learning model. That was done so Autonomous Database could score every ward in SQL without Python. The side effect is the one that matters now: `EXP`, `SUM` and `JOIN` are standard SQL, so the same numbers score identically on PostgreSQL.

Nothing about the models changes in this port. `standalone/db/03_model_scoring.sql` is generated from `db/fixes/04_model_scoring.sql` by a script, so the 38 coefficients and 102 calibration steps are copied byte-for-byte rather than retyped.

| Oracle piece | Replaced by | Cost |
|---|---|---|
| Autonomous Database | PostgreSQL 18, already on your machine | 0 |
| APEX pages | Streamlit dashboard (`standalone/dashboard/`) | 0 |
| ORDS REST endpoints | FastAPI (`standalone/api/`) | 0 |
| DBMS_SCHEDULER daily job | GitHub Actions cron (`.github/workflows/ngao-daily.yml`) | 0 on a public repo |
| Oracle Spatial `SDO_GEOMETRY` | ward centroids, which were already columns | 0 |
| SMS/USSD gateway | Africa's Talking sandbox | 0 |

The one thing genuinely lost is the filled-polygon choropleth, because the ward boundaries lived in `SDO_GEOMETRY`. The dashboard plots centroids instead. Adding PostGIS would restore it; it changes no number.

---

## What is in here

```
standalone/
  db/
    01_schema.sql           24 tables, 7 views. Port of db/schema.sql.
    02_alert_types.sql      All 12 alert codes + SMS copy, Swahili and English.
    03_model_scoring.sql    GENERATED. A1/A2 coefficients + isotonic calibration.
    04_rvf_syndromic.sql    B3 stage 2 from USSD reports, and v_rvf_decision.
    port_model_scoring.py   Regenerates 03 after any retrain. Run it, do not edit 03.
    load_data.py            Fills wards (196) and risk_scores (475) from the repo CSVs.
  api/
    main.py                 16 endpoints. The read contract and the approval gate.
    sms.py                  Africa's Talking, no SDK. Sandbox by default.
    ussd.py                 The feature-phone menu, Swahili first.
  jobs/
    run_daily.py            export -> score -> load -> draft. Logs to job_runs.
  dashboard/
    app.py                  6 tabs over the same views the API reads.
  setup.ps1                 One command for steps 1-4 below.
  requirements.txt
```

---

## Setup

### 0. Install the Python packages

```powershell
pip install -r standalone/requirements.txt
```

Three were missing and are installed now: `fastapi` 0.143.2, `uvicorn` 0.54.0, and `python-multipart` — the last one is not optional, because FastAPI cannot read the form bodies Africa's Talking posts without it, and the USSD endpoint returns a bare 500 if it is absent. `psycopg2`, `sqlalchemy`, `streamlit`, `requests` and `pandas` were already there.

### 1. Put your password in `.env`, not in a terminal

There is a `.env` file in the repository root. Open it and change one line:

```
DATABASE_URL=postgresql://ngao:PUT_YOUR_PASSWORD_HERE@localhost:5432/ngao
```

You are **choosing** that password, not looking it up. Anything you will remember is fine — no spaces, no `@`, no `:`.

`.env` is in `.gitignore`, so it cannot be committed. It is not encrypted: anyone who can read the file can read the password. That is the normal arrangement for a local database, and it keeps the password out of the two places it would actually leak — your shell history and GitHub. For the GitHub Actions runner the same values go in repository secrets instead, which *are* encrypted.

Check it was read (this prints names and never values):

```powershell
python -m standalone.config
```

### 2-4. Database, schema, data

```powershell
.\standalone\setup.ps1
```

It prompts for your **existing** `postgres` superuser password — the one you set when you installed PostgreSQL 18 — purely to create the `ngao` role. It does not store it. It then applies the four SQL files in order and loads the wards, cooperatives and scored rows.

If you would rather do it by hand:

```powershell
$env:PATH += ";C:\Program Files\PostgreSQL\18\bin"
psql -U postgres -c "CREATE ROLE ngao LOGIN PASSWORD 'your-password';"
psql -U postgres -c "CREATE DATABASE ngao OWNER ngao;"

$u = "postgresql://ngao:your-password@localhost:5432/ngao"
psql $u -v ON_ERROR_STOP=1 -f standalone/db/01_schema.sql
psql $u -v ON_ERROR_STOP=1 -f standalone/db/02_alert_types.sql
psql $u -v ON_ERROR_STOP=1 -f standalone/db/03_model_scoring.sql
psql $u -v ON_ERROR_STOP=1 -f standalone/db/04_rvf_syndromic.sql
python standalone/db/load_data.py
```

**Order matters.** `risk_scores.alert_type` references `alert_types`, so `02` must run before any score is loaded, and `04` reads `risk_scores`, so it runs last. `02` ends with a check that raises if any hazard is missing SMS copy — see the bug list below for why that check exists.

### 5. Run it

Everything reads `.env`, so there is nothing to set first:

```powershell
uvicorn standalone.api.main:app --reload --port 8000    # http://localhost:8000/docs
streamlit run standalone/dashboard/app.py               # http://localhost:8501
```

Check it is alive and honest about its own freshness:

```powershell
curl http://localhost:8000/health
```

`status` is `STALE` rather than `ok` once the newest scored row is more than two days old. A dashboard showing last week's probabilities while looking live is worse than one that is plainly down.

---

## Africa's Talking, free tier

### Get the credentials

1. Sign up at `africastalking.com`. No card.
2. The **sandbox** app exists already. Go to **Sandbox → Settings → API Key** and generate one.
3. Add your own phone in **Sandbox → Launch simulator**, or use the simulator's test number.

### Set it up

In `.env`, fill in the key and flip the last switch when you are ready:

```
AT_USERNAME=sandbox
AT_API_KEY=atsk_...
AT_ENVIRONMENT=sandbox
SEND_ENABLED=true
```

Test one message, which costs nothing and reaches only the simulator:

```powershell
python -m standalone.api.sms +254700000000
```

It prints the character count and how many SMS segments the message costs before it sends. That number is the unit economics: a template that quietly runs to 161 characters doubles the bill.

### Two switches, on purpose

`sms.py` refuses to post unless **both** `AT_ENVIRONMENT=live` and `SEND_ENABLED=true`. It also refuses the mismatched cases — a live environment still holding `AT_USERNAME=sandbox`, or a live app username with a sandbox environment — because posting to the wrong host is a silent failure, and posting real SMS to real farmers by accident is not recoverable.

### Callbacks

Africa's Talking has to reach your machine, so expose it:

```powershell
# install ngrok, then
ngrok http 8000
```

In the Africa's Talking dashboard:

| Setting | Value |
|---|---|
| USSD callback | `https://<your-ngrok>.ngrok.io/ussd` |
| SMS inbound callback | `https://<your-ngrok>.ngrok.io/sms/inbound` |
| Delivery reports | `https://<your-ngrok>.ngrok.io/sms/delivery` |

Then dial the sandbox USSD code in the simulator. The first screen is the language choice — the only bilingual screen in the system, because a farmer who reads Swahili should not have to read an English menu to say so.

---

## The daily job

```powershell
python standalone/jobs/run_daily.py                # everything
python standalone/jobs/run_daily.py --skip-export  # skip Earth Engine
```

Four steps: **export → score → load → draft**.

It **drafts**. It does not send. Every alert lands as `PENDING_APPROVAL`, and `/jobs/send` refuses anything that is not `APPROVED`. That is the one design decision that keeps a model from texting a farmer unsupervised, and it survives the port intact.

The Earth Engine step is allowed to fail. The models still score on yesterday's features, and `/health` reports the age so a stale day is visible rather than silent.

### On a schedule, free

`.github/workflows/ngao-daily.yml` runs it at **03:30 UTC**, which is 06:30 in Kenya. That time is chosen: the 00Z GFS run publishes around 03:30–04:00 UTC, so it is the earliest the job can use today's forecast, and it finishes before anyone would act on the morning.

Scheduled Actions are free on a public repository. Your fork `trevorblue/NGAO` is public, so this costs nothing.

Add four repository secrets (**Settings → Secrets and variables → Actions**):

| Secret | What |
|---|---|
| `DATABASE_URL` | a **managed** Postgres, not `localhost` — the runner cannot reach your machine |
| `GEE_SA_KEY` | the Earth Engine service-account JSON, whole file pasted in |
| `AT_USERNAME` | `sandbox`, or the live app name |
| `AT_API_KEY` | from the Africa's Talking dashboard |

For `DATABASE_URL`, Neon and Supabase both have a free Postgres tier that is enough for 475 rows a day. Without it, run the job locally and the Actions cron is just a reminder.

---

## Sending, once something is approved

```powershell
# always dry run first: it shows the exact body and the exact recipients, sends nothing
curl -X POST http://localhost:8000/jobs/send -H "Content-Type: application/json" -d "{\"dry_run\": true}"

# approve one alert, by name, because the name is recorded
curl -X POST http://localhost:8000/alerts/1/approve -H "Content-Type: application/json" -d "{\"approved_by\": \"Trevor Anjeyo\"}"

curl -X POST http://localhost:8000/jobs/send -H "Content-Type: application/json" -d "{\"dry_run\": false}"
```

Who receives a message is decided by `v_alert_audience`, not by the sending code: the role match, the per-hazard cooldown, and the weekly cap of three that floods and disease are allowed to override. All three live in one view, so there is one place to read and one place to change.

---

## What the port enforces that the Oracle schema could not

Oracle has no boolean type, so the original schema carried `CHAR(1)` `'Y'`/`'N'` columns and the honesty rules lived in Python. Three of them are now database constraints:

1. **No leakage.** `ck_wfd_no_leakage` requires `available_date >= feature_date`. A feature row that could not have been known on its own date cannot be inserted at all. `data/models/leakage.py` asserts the same thing; now the database does too.

2. **Demo data may never produce a number.** `ck_rs_demo_no_confidence` refuses any row that is both `is_demo` and carries a `confidence_pct`. `load_data.py` catches it first with a message naming the offending ward, so the failure is readable instead of a constraint violation with a line number.

3. **A rumour cannot trigger a vaccination.** `v_rvf_syndromic` counts only `ACCEPTED`, `AUTO_ACCEPTED` and `CORRECTED` reports, and `v_rvf_decision` makes `ACT` unreachable without at least one confirmed livestock report in 21 days. That is a `CASE` expression, not a policy in a document.

`confidence_pct` is also returned as `null` when it is null — not as the probability, not as 0, not as a dash. The dashboard shows a blank cell with a tooltip saying why. The old NgaoDB dashboard showed confidence between 55 and 84 whether the decision was `NONE` or `ACT`, which is the specific failure this column now refuses to repeat.

---

## What is yours and what is not

The work in `data/` (373 files — every pipeline, model and validation), `db/` and `docs/` is yours: 42 commits, pushed to `trevorblue/NGAO` on both `main` and `data-models-trevor` at `9de37aa`.

`backend/`, `frontend/`, `ussd/` and `deploy/` in the original repository are teammates' work. This folder deliberately does not use them. `standalone/api/` and `standalone/dashboard/` are a fresh, smaller implementation of the same contract, written against the schema rather than against their code, so nothing here depends on anyone else's branch.

---

---

## How this was tested, and the six bugs it found

The whole stack was built and then run end to end against a **throwaway PostgreSQL cluster** created in a temp folder on port 55432 with `trust` authentication — a second, empty database, so no password was needed and the real one on 5432 was never touched. It was deleted afterwards.

That was worth doing, because a careful translation still had six real faults in it. All six are fixed; they are listed because each one would have cost an evening to find at 2am.

| # | What was wrong | How it showed up |
|---|---|---|
| 1 | `alert_type` was `VARCHAR(3)`, inherited from Oracle | The scorer emits **`B4_OBS`** — 6 characters, 160 rows. The load aborted with `value too long for type character varying(3)`. Widened to `VARCHAR(6)`, and `B4_OBS` is now a declared alert type with its own SMS copy. |
| 2 | **34 wards' alerts were silently dropped** | Only `watch` wording existed for `dry_window` and `drought`, so 23 A1 and 11 B4 wards at ACT joined to nothing and were never drafted — with no error. Fixed by completing the copy, and `02_alert_types.sql` now **raises** if any hazard lacks all four rows (warning + watch, × sw + en). The daily job reports orphans as a second line of defence. Drafted alerts went 142 → **210**. |
| 3 | A `%` inside a **SQL comment** crashed the drafting query | psycopg2 runs Python percent-formatting over the whole query string, comments included, and read `"Confidence %."` as a parameter placeholder. `IndexError: tuple index out of range`. |
| 4 | **The USSD menu was shifted by one** after the language screen | Africa's Talking resends the *whole* input history every step. Once the language was stored, its digit was still at the front of `text` but no longer skipped, so `2*2` (Register) landed on the role screen. Fixed with `ussd_sessions.lang_steps`, which records per session how many leading choices belong to the language screen. |
| 5 | **`v_model_scores` scored every ward in the country** | Its fallback branch joined to `wards` instead of to the wards that actually have a feature row, so 195 wards with no data at all came out at an identical, cheerful `0.66` and an **ACT** decision. It was telling wards to harvest on the strength of nothing. Now a ward with nothing measured produces **no row**. |
| 6 | `python-multipart` was missing | Every Africa's Talking callback returned a bare 500. It is not an optional extra; it is in `requirements.txt` for this reason. |

### What passed

- **203 SQL statements** parse as PostgreSQL, with no Oracle-only syntax left (`standalone/db/check_sql.py`)
- All four SQL files apply cleanly, and are **safe to re-run**
- **196 wards**, 14 cooperatives, **475 scored rows** across all 7 alert types load
- **210 alerts drafted**, every one under 160 characters — so one alert is one SMS — and **zero** with an unsubstituted `{ward}` or `{conf}`
- The full USSD flow in both languages: language → menu → cooperative → role → consent → registered, then today's alerts and a livestock report
- **The approval gate:** a dry run found **0** recipients before approval and **1** after; approving the same alert twice returns **409**
- **The send switches:** `SEND_ENABLED=false` returns what it *would* have sent and posts nothing; `AT_ENVIRONMENT=live` with `AT_USERNAME=sandbox` refuses outright
- **The leakage constraint:** a feature row dated as known before the day it describes is **rejected by the database**
- **The demo constraint:** a demo row carrying a confidence number is **rejected by the database**
- All 14 dashboard queries and all 9 views return without error

---

## Known limits, stated plainly

- **ERA5-Land is still missing for Mandera and Kilifi.** Earth Engine rate-limited those two exports. Their A1/A2 features fall back to the training median, which the scoring view does openly through `COALESCE(v, fill_value)`.
- **`ward_features_daily` is empty after setup.** The 475 scored rows load from the CSV the model exporter wrote; the feature table only fills once you run the Earth Engine export. Until then the dashboard's "what the models were looking at" panel says so rather than showing blanks, and `v_model_scores` returns nothing — correctly, per bug 5.
- **`v_model_scores` is a cross-check, not the live path.** It cannot compute the lagged-ensemble members from a single feature row, so those fall back to their training medians, exactly as the Oracle view did. On the one test ward the two paths agreed on the **decision** and differed on the probability (0.80 against 0.96) for precisely that reason. `score_all_wards.py` computes the full feature set, and its answer is what lands in `risk_scores`.
- **6 of the 14 cooperatives have no ward.** The county pages name a sub-county and stop. They load with `ward_id` NULL and `location_basis` saying `STATED` or `INFERRED`, and the USSD registration lists only the 8 whose ward is known — because a subscriber attached to a NULL ward would be registered, consented, and then receive nothing, which is worse than not appearing.
- **The scorecard is empty** until alerts have been sent and outcomes recorded. The dashboard says so rather than showing a plausible zero.
- **B1, B2, B3 and C1 remain unvalidated**, and every row of theirs carries the text saying which. That did not change in the port and should not.
- **The daily job's Earth Engine step needs a service-account key** to run unattended on GitHub Actions. Interactive `earthengine authenticate` works locally but not on a runner.
