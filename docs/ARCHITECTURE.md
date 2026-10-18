# Architecture

**Written for: an engineer picking this up — to understand it, run it, or extend it.**

The shape of the system, and why each piece is the way it is. Where a decision could
reasonably have gone the other way, the reason is given rather than assumed.

---

## 1. The whole thing in one diagram

```mermaid
flowchart TB
  subgraph SRC[" Open data "]
    direction LR
    GFS["GFS / ECMWF<br/><i>forecast, 16 days</i>"]
    SAT["MODIS / CHIRPS<br/>ERA5-Land / GloFAS<br/><i>observed</i>"]
    REF["geoBoundaries ADM3<br/>WorldPop / WorldCover<br/><i>static</i>"]
  end

  subgraph PIPE[" data/pipelines "]
    EE["Earth Engine export<br/><i>per county, per day</i>"]
    FEAT["features.py<br/><i>available_date on every row</i>"]
  end

  subgraph MOD[" data/models "]
    TRAIN["train.py<br/><i>logistic + isotonic</i>"]
    RULE["rules.py<br/><i>published thresholds</i>"]
    SCORE["score_all_wards.py<br/><i>751 rows a day</i>"]
  end

  subgraph DB[" PostgreSQL "]
    WFD[("ward_features_daily<br/><i>CHECK: no leakage</i>")]
    RS[("risk_scores<br/><i>CHECK: demo carries no confidence</i>")]
    AL[("alerts<br/><i>PENDING_APPROVAL</i>")]
  end

  subgraph OUT[" Reaching a person "]
    API["FastAPI<br/><i>16 endpoints</i>"]
    DASH["Streamlit<br/><i>16 pages</i>"]
    HUMAN{{"An officer<br/>approves"}}
    SMS["Africa's Talking<br/><i>SMS / USSD</i>"]
  end

  GFS --> EE
  SAT --> EE
  REF --> EE
  EE --> FEAT --> WFD
  WFD --> TRAIN --> SCORE
  WFD --> RULE --> SCORE
  SCORE --> RS --> AL
  AL --> DASH --> HUMAN
  HUMAN -->|approved| API --> SMS
  SMS -.->|reports back| RS

  style SRC fill:#f3f2ee,stroke:#e1e0d9
  style PIPE fill:#f3f2ee,stroke:#e1e0d9
  style MOD fill:#f3f2ee,stroke:#e1e0d9
  style DB fill:#f3f2ee,stroke:#e1e0d9
  style OUT fill:#f3f2ee,stroke:#e1e0d9
  style HUMAN fill:#fab219,stroke:#fab219,color:#0b0b0b
  style SMS fill:#2a78d6,stroke:#2a78d6,color:#ffffff
```

The dotted line back from SMS to `risk_scores` is not decoration. A herder replying with
*"abortions in my goats"* is the only thing that can raise B3 from WATCH to ACT, so the
system's own output loop closes through the people it serves.

---

## 2. The one idea everything else follows from

**A model is a list of numbers, not a running process.**

`train.py` fits a logistic regression and calibrates it with isotonic regression, then
exports the result as **38 coefficients, 2 intercepts and 102 calibration steps**. Not a
pickle. Not an ONNX graph. Three database tables.

That single decision produces most of this architecture:

| Because the model is coefficients… | …this follows |
|---|---|
| scoring is `EXP`, `SUM` and `JOIN` | the database can score every ward with **no Python running** |
| there is no model server | nothing to deploy, monitor, autoscale or keep alive |
| the artefact is readable | you can read what the model believes, in a text file |
| the SQL is standard | **moving off Oracle onto PostgreSQL changed no number** |
| versions are strings in a column | two models can coexist and a heuristic can defer to a trained one |

The cost is real and worth stating: a logistic regression cannot represent an interaction
the features do not already encode. `model_shootout.py` tried the alternatives under the
same cross-validation and the gains were inside the noise, so the simplest model that
matched was kept. If a future feature set needs a tree, this property is what you would
be giving up.

---

## 3. Leakage, and why it is a column

Every row in `ward_features_daily` carries two dates:

| | |
|---|---|
| `feature_date` | the day the value **describes** |
| `available_date` | the first day it **could have been known** |

CHIRPS rainfall publishes about three weeks late. MODIS NDVI is a 16-day composite. A
model trained on `feature_date` alone would quietly use information from the future and
score beautifully in testing and badly in the field.

So every query filters on `available_date <= as_of`, `leakage.py` asserts it in Python,
and the database refuses the row outright:

```sql
ALTER TABLE ward_features_daily
  ADD CONSTRAINT ck_wfd_no_leakage CHECK (available_date >= feature_date);
```

A constraint rather than a convention, because a convention is a thing people remember
until the night before a deadline.

---

## 4. The decision layer

Four words, and the whole service is built to be allowed to say any of them:

| | Means | Sends an SMS? |
|---|---|---|
| **ACT** | the threshold is crossed; take the action | yes |
| **WATCH** | conditions are building; prepare | yes |
| **ABSTAIN** | the model refuses, and records why | no |
| **NONE** | conditions are normal | no |

**ABSTAIN is the one that is unusual.** A system that must answer will answer badly when
the inputs disagree — so when GFS and ECMWF diverge past a threshold, or a ward has no
usable feature row, the rule declines and writes the reason into `abstain_reason`. An
honest refusal is worth more than a number produced to fill a column.

### Thresholds are not round numbers

A2 fires at **0.15**, not 0.5. That is the operating point its measured 52% catch rate
belongs to, chosen from the precision-recall curve. B1's WATCH sits at **70% of the
5-year return level**, because the Tana sits at that level for a median 45 days before
crossing it — which is what converts two days of warning into nine.

---

## 5. Nothing sends itself

```
run_daily.py  ->  drafts alerts as PENDING_APPROVAL
                  (never SENT, never APPROVED)

an officer    ->  POST /alerts/{id}/approve  {"approved_by": "a name"}

POST /jobs/send -> refuses anything that is not APPROVED
                   dry_run defaults to TRUE
                   and sends nothing at all unless SEND_ENABLED=true
```

Three gates, deliberately redundant. The cost of a false "vaccinate your herd" message is
not a bad metric; it is money a herder does not have, spent on the strength of a
satellite image.

`v_alert_audience` decides **who** receives it — the role match, the per-hazard cooldown,
and a weekly cap of three that floods and disease may override. All three live in one
view so there is one place to read and one place to change.

---

## 6. The two-stage rule

B3 is the only alert built in two stages, and the reason is that it failed:

```mermaid
flowchart LR
  W["Satellite:<br/>rain, then persistent NDVI"] -->|"can only reach"| WATCH["WATCH"]
  R["A vet confirms<br/>sick animals"] --> AND{{"both"}}
  WATCH --> AND
  AND -->|"only now"| ACT["ACT: vaccinate"]
  style WATCH fill:#fab219,stroke:#fab219,color:#0b0b0b
  style ACT fill:#d03b3b,stroke:#d03b3b,color:#ffffff
```

Stage 1 is capped at WATCH **in `risk_scores` itself**, not merely in a view, so a screen
reading the table directly still cannot show "vaccinate". Stage 2 arrives through the
USSD report flow: a herder reports, a vet confirms, `v_rvf_syndromic` counts only
confirmed reports, and `v_rvf_decision` is the `CASE` expression that makes ACT reachable.

An unreviewed report is a rumour. A rumour must not vaccinate a herd.

---

## 7. Where the code lives

```
data/
  pipelines/     Earth Engine exports, CHIRPS, Open-Meteo, cholera bulletins
  models/
    features.py        the lagged ensemble, leakage-guarded
    train.py           logistic + isotonic, leave-one-season-out
    rules.py           published thresholds, cited in the docstring
    seasons.py         the sealed holdout and freeze()
    score_all_wards.py 751 rows a day
    artifacts/         every measured result, as JSON
  manifests/     the holdout seal: commit + SHA-256
  raw_exports/   per county, per source

db/
  schema.sql     the original Oracle DDL, kept for reference
  fixes/         the model exported as SQL
  load/          scored rows, ready to load

standalone/      the deployable stack, no Oracle
  db/            PostgreSQL port, 27 tables, 9 views
  api/           FastAPI, USSD, the SMS gateway
  jobs/          daily job, route builder, audit, seeds
  dashboard/     16 pages, the component library, the palette validator

docs/            this file, the engineering record, the integration record
```

---

## 8. Extending it

### Adding a county

1. `python data/pipelines/01_wards.py --county <name>` — ward register and boundaries
2. `python data/pipelines/04_ee_export.py --county <name>` — features
3. `python standalone/db/load_data.py` — into PostgreSQL
4. `python standalone/jobs/run_daily.py` — score

A1 and A2 will not appear outside Uasin Gishu: they need a forecast archive to train
against, and only that county has one. The rules (A3, A4, B2) and B4 work anywhere the
features exist. **The system should stay silent where it has no basis, rather than
produce a number.**

### Adding an alert type

1. a row in `alert_types` with its thresholds and audience
2. **four** rows in `alert_template` — warning and watch, Kiswahili and English.
   `02_alert_types.sql` raises if any hazard has fewer; an incomplete set silently
   discards alerts, which is how 34 wards once lost theirs
3. a scorer in `score_all_wards.py` writing a distinct `model_version`
4. a `validation` string that is honest, including "not validated" if that is the truth

### Retraining

```bash
python data/models/train.py --county uasin_gishu
python data/models/export_scoring_sql.py        # regenerates db/fixes/04
python standalone/db/port_model_scoring.py      # regenerates the PostgreSQL port
```

The port is generated, never hand-edited, so the coefficients cannot drift between the
two databases.

**The sealed holdout may not be rerun.** `check_frozen()` refuses a rerun whose
predictions differ from the hashed ones. It was opened once; everything since is
contaminated by knowing the answer.

---

## 9. What this architecture is bad at

Stated so nobody has to discover it the hard way.

- **It is a batch system.** One scoring run a day. A convective storm forming in three
  hours is outside what it can see, and A2's 48-hour window is the floor, not a choice.
- **It assumes a ward is the unit.** A farm on a ward boundary gets its ward's answer.
  Finer resolution needs plot registration, which needs a different consent model.
- **Earth Engine is a single point of failure for new data.** If an export is
  rate-limited, that county scores on stale features — which `/health` reports as an age
  in days rather than hiding.
- **One county carries the trained models.** Calibration outside Uasin Gishu is
  unestablished, and the dashboard says so rather than extrapolating.
- **There is no feedback loop on outcomes yet.** `outcomes` exists and `v_scorecard`
  reads it, but until alerts are sent and graded the hit rate is unknown. The scorecard
  says it is empty rather than showing a zero.
