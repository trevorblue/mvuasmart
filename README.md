<p align="center">
  <img src="assets/logo.png" alt="Ngao / MvuaSmart" width="280" />
</p>

<h1 align="center">Ngao</h1>

<p align="center">
  <strong>Ward-level early warning for Kenyan farmers and herders.</strong><br>
  Free satellite and forecast data becomes one instruction, on a feature phone,<br>
  in Kiswahili or English — chosen by the person receiving it.
</p>

<p align="center">
  <code>196 wards</code> · <code>7 counties</code> · <code>10 alert types</code> ·
  <code>751 decisions a day</code>
</p>

---

## The problem

A farmer in Eldoret and a herder in Garissa hear the same radio forecast and need opposite
actions. El Niño dries the west and floods the east in the same season. The forecast is
not the hard part — **the instruction for one person's own land is.**

Ngao turns the forecast into that instruction, and attaches a probability that has been
measured rather than asserted.

---

## What it sends

Each alert is one sentence, one action, inside a single 160-character SMS.

| | Alert | The instruction | Warning | Evidence |
|---|---|---|---|---|
| **A1** | Dry harvest window | Harvest and dry now | 3 days | ROC-AUC **0.948**, and **0.916** on two sealed seasons |
| **A2** | Heavy rain | Cover the drying maize | 48 hours | **0.867**, catches 52% of storms, calibration gap **0.000** |
| **A3** | Aflatoxin | Dry below 13%, airtight bags | — | Matches published ASABE D245.6 tables |
| **A4** | Field flooding | Harvest low fields first | 3 days | Beat the ward average on **3 of 3** unseen floods |
| **A5** | Dryer booking | A dryer is free today | — | Allocation with real NCPB sites |
| **B1** | River flooding | Move animals off the flood plain | **9 days** | Against the global standard's 2 |
| **B2** | Flash flooding | Avoid stream crossings | 2 days | Ward ranking validated; no sub-daily ground truth exists |
| **B3** | Rift Valley fever | Watch stock, report abortions | — | **Failed its own test. Published.** Rebuilt in two stages |
| **B4** | Drought and grazing | Arrange pasture, or sell early | **48 days** | Beats climatology **and** persistence, 6 counties, both ENSO phases |
| **C1** | Cholera conditions | Boil or treat drinking water | — | Uncalibrated index, county level |

Two alert types are honest failures and say so on every row they produce. That is the
point of the column.

---

## How it is built

```
data/        the pipelines, models and validation      423 files
db/          schema, model coefficients as SQL
standalone/  the deployable stack
  db/        27 tables, 9 views, PostgreSQL
  api/       FastAPI, 16 endpoints, USSD and SMS
  jobs/      the daily job, routing, audit
  dashboard/ 16 pages
docs/        methodology, engineering record, evidence
```

| Layer | Choice | Why |
|---|---|---|
| Database | PostgreSQL | the models are 38 coefficients and a lookup table, so scoring is a `SELECT` |
| API | FastAPI | 16 endpoints; USSD and SMS callbacks included |
| Dashboard | Streamlit | 16 pages, one per audience |
| Scheduler | GitHub Actions | 03:30 UTC, after the 00Z forecast publishes |
| Phones | Africa's Talking | SMS and USSD, feature phones, no data bundle |

**No managed-service dependency.** The models export as plain coefficients, which is why
this moved off Oracle Autonomous Database without a single number changing.

---

## The three rules the code enforces

Not conventions — the first two are `CHECK` constraints, and no code path, including a
manual `INSERT`, gets round them.

| Rule | Where | If broken |
|---|---|---|
| No alert may use data published after its issue date | `ck_wfd_no_leakage` | the database **rejects the row** |
| Demo data may never produce a performance number | `ck_rs_demo_no_confidence` | the database **rejects the row** |
| A vaccination message needs ground confirmation | `v_rvf_decision` | ACT is **unreachable** without a vet-confirmed report |

And one convention that matters as much: **a confidence number is `NULL` unless it means
something.** 560 of 751 rows carry none, because a calibrated probability already *is* the
uncertainty and a second number beside it would be decoration.

---

## Running it

```bash
pip install -r standalone/requirements.txt

# one line in .env:  DATABASE_URL=postgresql://ngao:PASSWORD@localhost:5432/ngao
./standalone/setup.ps1

streamlit run standalone/dashboard/app.py        # the dashboard
uvicorn standalone.api.main:app --port 8000      # the API, /docs for the contract

python standalone/jobs/run_daily.py              # score, load, draft
python standalone/jobs/audit.py                  # is every service delivered?
```

`audit.py` checks all 13 alert types, the data, the phone side and the honesty
constraints against the live database, and prints `DELIVERED`, `PARTIAL` or `MISSING`
with the evidence beside each.

---

## Testing

The sealed holdout is the centre of it. Two seasons of Uasin Gishu — 2019 (El Niño) and
2021 (La Niña) — were reserved before any model was fitted and could not be read until
predictions were hashed. `seasons.open_split(..., "score")` raises `SealedHoldout` unless
a manifest exists, and the manifest is only written after the SHA-256 is taken.

The order was enforced by code, not intention: fit, calibrate, predict, **hash**, then
look.

```
Frozen        2026-10-16 09:16 UTC, commit a963d38
SHA-256       ef45ff190cfe4008cdecbf43e90ffcdc24cb6d4326a15bf518eb3a1e1b7574f2
A1            ROC-AUC 0.916   calibration gap 0.007
A2            ROC-AUC 0.844   calibration gap 0.020
```

It ran once. Every decision after it is contaminated by knowing the answer, so nothing
was retuned on it.

---

## Documentation

| | |
|---|---|
| [`DELIVERY.md`](DELIVERY.md) | what is delivered, checkable with one command |
| [`docs/ENGINEERING_RECORD.md`](docs/ENGINEERING_RECORD.md) | methodology, the test protocol, and all 14 bugs found in our own work |
| [`docs/INTEGRATION_RECORD.md`](docs/INTEGRATION_RECORD.md) | why the models were never connected to the original platform |
| [`standalone/README.md`](standalone/README.md) | deployment, Africa's Talking, the scheduled job |
| [`data/GLOSSARY.md`](data/GLOSSARY.md) | every term, in plain language |

---

## Data

All open, all free.

**GFS** and **ECMWF IFS** forecasts · **CHIRPS** rainfall · **MODIS** NDVI and surface
reflectance · **ERA5-Land** · **GloFAS** river discharge · **JRC Global Surface Water** ·
**MERIT Hydro** · **ESA WorldCover** · **WorldPop** · **geoBoundaries** ADM3 ·
**WHO IRIS** cholera bulletins

---

## Licence

[MIT](LICENSE). Use it, change it, build on it — keep the copyright notice.

The open datasets it reads carry their own terms, which are the publishers': GFS and
GloFAS, CHIRPS, MODIS, ERA5-Land, ESA WorldCover, WorldPop, geoBoundaries and WHO IRIS.

---

<p align="center">
  <sub>
    Built for the iLabAfrica and Oracle GreenTech Hackathon, Strathmore University, 2026.<br>
    Data, models, validation, API and dashboard by <strong>Trevor Anjeyo</strong>.
  </sub>
</p>
