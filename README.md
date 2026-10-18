<p align="center">
  <img src="assets/logo.png" alt="Ngao" width="250" />
</p>

<h1 align="center">Ngao</h1>

<p align="center">
  <strong>Ward-level early warning for Kenyan farmers and herders.</strong>
</p>

<p align="center">
  Free satellite and forecast data becomes one instruction, on a feature phone,<br/>
  in Kiswahili or English — chosen by the person receiving it.
</p>

<p align="center">
  <a href="#what-it-sends"><img alt="10 of 13 alert types" src="https://img.shields.io/badge/alert_types-10_of_13-0b0b0b?style=flat-square" /></a>
  <a href="#testing"><img alt="sealed holdout, opened once" src="https://img.shields.io/badge/holdout-sealed_and_opened-2a78d6?style=flat-square" /></a>
  <a href="#the-three-rules-the-database-enforces"><img alt="honesty as CHECK constraints" src="https://img.shields.io/badge/honesty-CHECK_constraints-2a78d6?style=flat-square" /></a>
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-898781?style=flat-square" /></a>
</p>

<br/>

<p align="center">
  <img src="assets/screens/ward-risk.png" width="100%"
       alt="171 wards across six Kenyan counties, each shaded by its most urgent alert" />
</p>

---

## The problem

A farmer in Eldoret and a herder in Garissa hear the same radio forecast and need
opposite actions. El Niño dries the west and floods the east in the same season.

The forecast is not the hard part. **The instruction for one person's own land is.**

Ngao turns the forecast into that instruction, and attaches a probability that has been
measured rather than asserted.

<br/>

## What it sends

Each alert is one sentence, one action, inside a single 160-character SMS.

| | Alert | The instruction | Warning | How it was tested |
|:--|:--|:--|:--|:--|
| **A1** | Dry harvest window | Harvest and dry now | 3 days | ROC-AUC **0.948**, and **0.916** on two sealed seasons |
| **A2** | Heavy rain | Cover the drying maize | 48 hours | **0.867**, catches 52% of storms, calibration gap **0.000** |
| **A3** | Aflatoxin | Dry below 13%, airtight bags | — | Matches published ASABE D245.6 tables |
| **A4** | Field flooding | Harvest low fields first | 3 days | Beat the ward average on **3 of 3** unseen floods |
| **A5** | Dryer booking | A dryer is free today | — | Allocation and routing over real NCPB sites |
| **B1** | River flooding | Move animals off the flood plain | **9 days** | Against the global standard's 2 |
| **B2** | Flash flooding | Avoid stream crossings | 2 days | Ward ranking validated; no sub-daily ground truth exists |
| **B3** | Rift Valley fever | Watch stock, report abortions | — | **Failed its own test. Published.** Rebuilt in two stages |
| **B4** | Drought and grazing | Arrange pasture, or sell early | **48 days** | Beats climatology **and** persistence, 6 counties, both ENSO phases |
| **C1** | Cholera conditions | Boil or treat drinking water | — | Uncalibrated index, county level |

Two of those are honest failures and say so on every row they produce. That is what the
last column is for.

<br/>

## What an officer sees

<p align="center">
  <img src="assets/screens/dashboard-head.png" width="100%"
       alt="The ward risk map: one hero figure, then the supporting numbers as a comparable set" />
</p>

One hero figure answers the only question that matters at 06:30 — *how many wards need
an instruction today* — and the band beneath carries the rest as a set that can be read
across. Sixteen pages, one per audience: officers, vets, health teams, co-operatives,
insurers, and a working USSD handset.

The decision colours are the only things on the page allowed to be red, amber or green.
Nothing in the furniture uses them, because a green button beside a green ward makes the
chrome read as a result.

<details>
<summary><strong>Why the map carries fill weight as well as colour</strong></summary>

<br/>

ACT (red) and NONE (green) measure **OKLab ΔE 4.1 apart under simulated deuteranopia**.
The floor is 8. Deuteranopia is the commonest colour-vision deficiency, so for roughly
one man in sixteen the most important distinction in the system — *act now* against
*nothing is happening* — was invisible by hue. Every other pair passes:

```
ACT vs WATCH      24.4        WATCH vs ABSTAIN    21.1
ACT vs ABSTAIN     9.1        WATCH vs NONE       11.3
ACT vs NONE        4.1  <--   ABSTAIN vs NONE     10.7
```

Lightness does not rescue it either: ACT sits at OKLCH L 0.575 and NONE at 0.621.

So the map carries two channels that are neither hue nor lightness. An ACT ward is
painted solidly and outlined; a quiet ward is barely tinted with a hairline. What a
colourblind reader sees is **painted against nearly blank**, which no simulation takes
away.

Reproduce the measurement:

```bash
python standalone/dashboard/validate_palette.py \
    "#d03b3b,#fab219,#898781,#0ca30c" --mode light --pairs all \
    --labels "ACT,WATCH,ABSTAIN,NONE"
```

</details>

<br/>

## The three rules the database enforces

Not conventions. The first two are `CHECK` constraints, and no code path — including a
manual `INSERT` — gets round them.

| Rule | Where | If broken |
|:--|:--|:--|
| No alert may use data published after its issue date | `ck_wfd_no_leakage` | the row is **rejected** |
| Demo data may never produce a performance number | `ck_rs_demo_no_confidence` | the row is **rejected** |
| A vaccination message needs confirmation on the ground | `v_rvf_decision` | ACT is **unreachable** without a vet-confirmed report |

And one convention that matters as much: **a confidence number is `NULL` unless it means
something.** 560 of 751 rows carry none, because a calibrated probability already *is*
the uncertainty, and a second number beside it would be decoration.

<br/>

## Testing

Two seasons of Uasin Gishu — 2019 (El Niño) and 2021 (La Niña) — were sealed before any
model was fitted. `seasons.open_split(..., "score")` raises `SealedHoldout` unless a
manifest exists, and the manifest is only written once the predictions are hashed.

The order was enforced by code, not intention: **fit, calibrate, predict, hash, then
look.**

```
Frozen     2026-10-16 09:16 UTC, commit a963d38
SHA-256    ef45ff190cfe4008cdecbf43e90ffcdc24cb6d4326a15bf518eb3a1e1b7574f2

A1         ROC-AUC 0.916    calibration gap 0.007
A2         ROC-AUC 0.844    calibration gap 0.020
```

It ran once. Every decision afterwards is contaminated by knowing the answer, so nothing
was retuned on it.

<br/>

## Running it

```bash
pip install -r standalone/requirements.txt

# one line in .env:
#   DATABASE_URL=postgresql://ngao:PASSWORD@localhost:5432/ngao
./standalone/setup.ps1

streamlit run standalone/dashboard/app.py          # the dashboard
uvicorn standalone.api.main:app --port 8000        # the API, /docs for the contract

python standalone/jobs/run_daily.py                # score, load, draft
python standalone/jobs/audit.py                    # is every service delivered?
```

`audit.py` checks all 13 alert types, the data, the phone side and the honesty
constraints against the live database, and prints `DELIVERED`, `PARTIAL` or `MISSING`
with the evidence beside each one.

<details>
<summary><strong>How it is put together</strong></summary>

<br/>

```
data/        pipelines, models, validation             423 files
db/          schema, model coefficients as SQL
standalone/  the deployable stack
  db/          27 tables, 9 views
  api/         FastAPI - 16 endpoints, USSD and SMS callbacks
  jobs/        daily scoring, routing, audit
  dashboard/   16 pages
docs/        methodology, engineering record, evidence
```

| Layer | Choice | Why |
|:--|:--|:--|
| Database | PostgreSQL | the models are 38 coefficients and a lookup table, so scoring is a `SELECT` |
| API | FastAPI | 16 endpoints, USSD and SMS callbacks |
| Dashboard | Streamlit | 16 pages, one per audience |
| Scheduler | GitHub Actions | 03:30 UTC, after the 00Z forecast publishes |
| Phones | Africa's Talking | SMS and USSD, feature phones, no data bundle |

The models export as plain coefficients, which is why this moved off Oracle Autonomous
Database **without a single number changing**.

</details>

<br/>

## Documentation

| | |
|:--|:--|
| [`DELIVERY.md`](DELIVERY.md) | what is delivered, checkable with one command |
| [`docs/ENGINEERING_RECORD.md`](docs/ENGINEERING_RECORD.md) | methodology, the test protocol, and all 14 bugs found in our own work |
| [`docs/INTEGRATION_RECORD.md`](docs/INTEGRATION_RECORD.md) | why the models were never connected to the original platform |
| [`standalone/README.md`](standalone/README.md) | deployment, Africa's Talking, the scheduled job |
| [`data/GLOSSARY.md`](data/GLOSSARY.md) | every term, in plain language |

<br/>

## Data

All open, all free.

**GFS** and **ECMWF IFS** forecasts · **CHIRPS** rainfall · **MODIS** NDVI and surface
reflectance · **ERA5-Land** · **GloFAS** river discharge · **JRC Global Surface Water** ·
**MERIT Hydro** · **ESA WorldCover** · **WorldPop** · **geoBoundaries** ADM3 ·
**WHO IRIS** cholera bulletins

<br/>

## Licence

[MIT](LICENSE). Use it, change it, build on it — keep the copyright notice.

The datasets carry their publishers' own terms, which MIT does not and cannot cover.

<br/>

---

<p align="center">
  <sub>
    Built for the iLabAfrica and Oracle GreenTech Hackathon, Strathmore University, 2026.<br/>
    Data, models, validation, API and dashboard by <strong>Trevor Anjeyo</strong>.
  </sub>
</p>
