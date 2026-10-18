<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/screens/hero-dark.png" />
    <img src="assets/screens/hero.png" width="100%"
         alt="One instruction. Not a forecast. A feature phone showing a Kiswahili alert beside the figures behind it." />
  </picture>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/wordmark-dark.svg" />
    <img src="assets/wordmark.svg" width="330" alt="Ngao" />
  </picture>
</p>

<p align="center">
  <em>ngao</em> &mdash; Kiswahili for <em>shield</em>
</p>

<p align="center">
  <a href="#what-it-sends"><img alt="10 of 13 alert types" src="https://img.shields.io/badge/alert_types-10_of_13-0b0b0b?style=flat-square" /></a>
  <a href="#how-we-know"><img alt="sealed holdout, opened once" src="https://img.shields.io/badge/holdout-sealed_and_opened-2a78d6?style=flat-square" /></a>
  <a href="#honesty-is-a-constraint-not-a-promise"><img alt="honesty as CHECK constraints" src="https://img.shields.io/badge/honesty-CHECK_constraints-2a78d6?style=flat-square" /></a>
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-898781?style=flat-square" /></a>
</p>

<p align="center">
  <a href="#the-problem">The&nbsp;problem</a> &nbsp;·&nbsp;
  <a href="#what-it-sends">What&nbsp;it&nbsp;sends</a> &nbsp;·&nbsp;
  <a href="#how-a-satellite-becomes-a-sentence">How&nbsp;it&nbsp;works</a> &nbsp;·&nbsp;
  <a href="#where-it-is">The&nbsp;map</a> &nbsp;·&nbsp;
  <a href="#honesty-is-a-constraint-not-a-promise">Honesty</a> &nbsp;·&nbsp;
  <a href="#how-we-know">Evidence</a> &nbsp;·&nbsp;
  <a href="#run-it">Run&nbsp;it</a> &nbsp;·&nbsp;
  <a href="docs/ARCHITECTURE.md">Architecture</a> &nbsp;·&nbsp;
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

<br/>

<table>
<tr>
<td width="46%" valign="top">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/screens/ussd-dark.gif" />
  <img src="assets/screens/ussd.gif" width="100%"
       alt="A feature phone walking the real USSD flow: dial, choose Kiswahili, register, and the alert arrives" />
</picture>

</td>
<td width="54%" valign="top">

<br/>

### It begins on a phone with no internet

Everything else here exists to make **one sentence** arrive on a handset like this one.

A farmer dials a short code. The first screen asks which language — the only bilingual
screen in the service, because somebody who reads Kiswahili should not have to read
English to say so. They pick their co-operative, their role, and consent.

Then the alerts come, in the language they chose, inside a single SMS:

> **Ngao Ainabkoi/Olare:** dirisha kavu limefika. Vuna na kausha mahindi SASA kabla mvua
> irudi.

*The dry window is here. Harvest and dry your maize NOW, before the rain returns.*

No app. No data bundle. No smartphone.

<br/>

> [!NOTE]
> **This animation is not a mock-up.** Every screen is the live response from
> `standalone/api/ussd.py` — the same function Africa's Talking calls — against the
> real database.

</td>
</tr>
</table>

---

## The problem

A farmer in Eldoret and a herder in Garissa hear the same radio forecast in the same
season. El Niño **dries the west** and **floods the east**. They need opposite actions,
and the radio cannot tell them apart.

The forecast is not the hard part. **The instruction for one person's own land is.**

<br/>

## What it sends

Ten of the thirteen defined alerts are live. Each one is a single action, in one SMS
segment, with a probability that was measured rather than asserted.

| | Alert | The instruction | Warning | How it was tested |
|:--|:--|:--|:--|:--|
| **A1** | Dry harvest window | Harvest and dry now | 3 days | ROC-AUC **0.948** · **0.916** on two sealed seasons |
| **A2** | Heavy rain | Cover the drying maize | 48 hours | **0.867** · catches 52% of storms · calibration gap **0.000** |
| **A3** | Aflatoxin | Dry below 13%, airtight bags | — | Matches published ASABE D245.6 tables |
| **A4** | Field flooding | Harvest low fields first | 3 days | Beat the ward average on **3 of 3** unseen floods |
| **A5** | Dryer booking | A dryer is free today | — | Allocation and routing over real NCPB depots |
| **B1** | River flooding | Move animals off the flood plain | **9 days** | Against the global standard's 2 |
| **B2** | Flash flooding | Avoid stream crossings | 2 days | Ward ranking validated; no sub-daily ground truth exists |
| **B3** | Rift Valley fever | Watch stock, report abortions | — | **Failed its own test. Published.** Rebuilt in two stages |
| **B4** | Drought and grazing | Arrange pasture, or sell early | **48 days** | Beats climatology **and** persistence · 6 counties · both ENSO phases |
| **C1** | Cholera conditions | Boil or treat drinking water | — | Uncalibrated index, county level |

> [!WARNING]
> **Two of those are honest failures.** B3 failed its own pre-registered test — one day
> of warning instead of weeks — and C1 cannot be calibrated at all, because the only
> available outcome measures surveillance capacity as much as disease. Both still run,
> and both say so on every row they produce. That is what the last column is for.

<br/>

## How a satellite becomes a sentence

```mermaid
flowchart LR
  subgraph S[" Open data, free "]
    direction TB
    A["GFS · ECMWF<br/>forecast"]
    B["MODIS · CHIRPS<br/>ERA5 · GloFAS"]
  end
  subgraph M[" The models "]
    direction TB
    C["Features<br/>leakage-guarded"]
    D["Calibrated<br/>probability"]
  end
  subgraph D2[" The decision "]
    direction TB
    E["ACT · WATCH<br/>ABSTAIN · NONE"]
    F["Officer<br/>approves"]
  end
  G["One SMS<br/>Kiswahili or English"]

  A --> C
  B --> C
  C --> D
  D --> E
  E --> F
  F --> G

  style S fill:#f3f2ee,stroke:#e1e0d9
  style M fill:#f3f2ee,stroke:#e1e0d9
  style D2 fill:#f3f2ee,stroke:#e1e0d9
  style G fill:#2a78d6,stroke:#2a78d6,color:#ffffff
```

> [!IMPORTANT]
> **No model sends anything.** The daily job drafts; a named human approves; only then
> does an SMS leave. It is one design decision, and it is the one that keeps a model
> from texting a farmer unsupervised.

<br/>

## Where it is

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/screens/ward-risk-dark.png" />
    <img src="assets/screens/ward-risk.png" width="100%"
         alt="171 wards across six Kenyan counties, each shaded by its most urgent alert" />
  </picture>
</p>

Six counties, two services, one map. The west is maize; the east is livestock, flood
plain and drought. The gap between them in the middle of the image is real geography,
not a layout fault.

<br/>

## What an officer sees

<p align="center">
  <img src="assets/screens/dashboard-head.png" width="100%"
       alt="The ward risk map: one hero figure, then the supporting numbers as a comparable set" />
</p>

One figure answers the only question that matters at 06:30 — *how many wards need an
instruction today* — and the band beneath carries the rest as a set that reads across.
Sixteen pages, one per audience: officers, vets, health teams, co-operatives, insurers,
and the working handset above.

<details>
<summary><b>Why the map carries fill weight as well as colour</b></summary>

<br/>

ACT (red) and NONE (green) measure **OKLab ΔE 4.1 apart under simulated deuteranopia**.
The floor is 8. Deuteranopia is the commonest colour-vision deficiency, so for roughly
one man in sixteen the most important distinction in the system — *act now* against
*nothing is happening* — was invisible by hue. Every other pair passes:

```
ACT   vs WATCH      24.4        WATCH   vs ABSTAIN    21.1
ACT   vs ABSTAIN     9.1        WATCH   vs NONE       11.3
ACT   vs NONE        4.1  <--   ABSTAIN vs NONE       10.7
```

Lightness does not rescue it either: ACT sits at OKLCH L 0.575 and NONE at 0.621.

So the map carries two channels that are neither hue nor lightness. An ACT ward is
painted solidly and outlined; a quiet ward is barely tinted with a hairline. What a
colourblind reader sees is **painted against nearly blank**, which no simulation takes
away.

```bash
python standalone/dashboard/validate_palette.py \
    "#d03b3b,#fab219,#898781,#0ca30c" --mode light --pairs all \
    --labels "ACT,WATCH,ABSTAIN,NONE"
```

</details>

<br/>

## Honesty is a constraint, not a promise

The first two are `CHECK` constraints. No code path — including a manual `INSERT` — gets
round them.

| Rule | Where | If broken |
|:--|:--|:--|
| No alert may use data published after its issue date | `ck_wfd_no_leakage` | the row is **rejected** |
| Demo data may never produce a performance number | `ck_rs_demo_no_confidence` | the row is **rejected** |
| A vaccination message needs confirmation on the ground | `v_rvf_decision` | ACT is **unreachable** without a vet-confirmed report |

And one convention that matters as much: **a confidence number is blank unless it means
something.** 560 of 751 rows carry none, because a calibrated probability already *is*
the uncertainty — a second number beside it would be decoration.

<br/>

## How we know

Two seasons of Uasin Gishu — **2019** (El Niño) and **2021** (La Niña) — were sealed
before a single model was fitted. `seasons.open_split(..., "score")` raises
`SealedHoldout` unless a manifest exists, and the manifest is only written once the
predictions have been hashed.

The order was enforced by code, not by intention: **fit → calibrate → predict → hash →
look.**

```
Frozen     2026-10-16 09:16 UTC, commit a963d38
SHA-256    ef45ff190cfe4008cdecbf43e90ffcdc24cb6d4326a15bf518eb3a1e1b7574f2

A1         ROC-AUC 0.916     calibration gap 0.007
A2         ROC-AUC 0.844     calibration gap 0.020
```

> [!TIP]
> It ran **once**. Every decision afterwards is contaminated by knowing the answer, so
> nothing was retuned on it. `check_frozen()` refuses a rerun whose predictions differ
> from the hashed ones.

<br/>

## Run it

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
constraints against the live database, then prints `DELIVERED`, `PARTIAL` or `MISSING`
with the evidence beside each.

<details>
<summary><b>How it is put together</b></summary>

<br/>

```
data/        pipelines, models, validation            423 files
db/          schema, model coefficients as SQL
standalone/  the deployable stack
  db/          27 tables, 9 views
  api/         FastAPI — 16 endpoints, USSD and SMS callbacks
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
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | the shape of the system, and why each piece is the way it is |
| [`docs/WHY_THESE_MODELS.md`](docs/WHY_THESE_MODELS.md) | why three alerts are trained and five are cited, and how the team's seasonal model compares |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | how to build on it, and the six rules that are not negotiable |
| [`DELIVERY.md`](DELIVERY.md) | what is delivered, checkable with one command |
| [`docs/ENGINEERING_RECORD.md`](docs/ENGINEERING_RECORD.md) | methodology, the test protocol, and all 14 bugs found in our own work |
| [`docs/INTEGRATION_RECORD.md`](docs/INTEGRATION_RECORD.md) | why the models were never connected to the original platform |
| [`standalone/README.md`](standalone/README.md) | deployment, Africa's Talking, the scheduled job |
| [`data/GLOSSARY.md`](data/GLOSSARY.md) | every term, in plain language |

<br/>

## Data

All open, all free.

**GFS** · **ECMWF IFS** · **CHIRPS** · **MODIS** NDVI and surface reflectance ·
**ERA5-Land** · **GloFAS** · **JRC Global Surface Water** · **MERIT Hydro** ·
**ESA WorldCover** · **WorldPop** · **geoBoundaries** ADM3 · **WHO IRIS**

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
