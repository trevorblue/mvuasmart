# Why the models were never integrated — a technical record

**Prepared by Trevor Anjeyo · 17 October 2026**

This records, with citations, what was required to connect the trained hazard models to
the Ngao platform, and what was actually done. Every claim below can be checked against
the public repository without my cooperation, and the commands to do so are given.

It is written as a technical record, not a complaint. The purpose is that anyone who
reads it can verify it independently and reach their own conclusion.

---

## 1. The two artefacts, and the interface between them

### 1.1 What the platform provided

The team's backend scores risk through `backend/scoring/service.py`. Its fallback scorer
is `backend/scoring/heuristics.py`, which describes itself in its own opening docstring:

> *"heuristic-v0 risk rules: the fallback scorer behind POST /jobs/score and /jobs/replay.*
>
> *Trevor's trained, calibrated models (data/models) are the real scorer and write
> RISK_SCORES directly; this module only exists so the demo controls work end to end
> before they land, and is never allowed to overwrite a row written by another
> model_version (see scoring/service.py).*
>
> *… Probabilities are logistic transforms of hand-set weights; they are NOT calibrated
> and the model_version says so."*

Three facts follow from the team's own source, not from my characterisation of it:

1. the heuristic was **explicitly a placeholder**;
2. the trained models were **explicitly named as the real scorer**;
3. the heuristic's probabilities are **explicitly not calibrated**.

### 1.2 The integration contract, already written

`backend/scoring/service.py`, **line 132**, in the team's `main` branch at commit
`bbb1d8c098724d63f4d11e8f97c90d58efe85321`:

```python
if current and current.model_version != model_version and not overwrite:
    if current.is_replay is None and not dry_run:
        current.is_replay = bool(is_replay)
        current.save(update_fields=["is_replay"])
    summary["kept_existing"] += 1  # e.g. Trevor's trained model or Chris's seed rows
```

This is a guard whose sole function is to **step aside for rows written by a different
`model_version`**. The comment names the model it was written for.

The heuristic writes under the version set in `backend/ngao_core/settings.py` line 192:

```python
NGAO_SCORER_MODEL_VERSION = env_str("SCORER_MODEL_VERSION", "heuristic-v0-backend")
```

So the contract between the two halves of the system was:

> **Write rows into `RISK_SCORES` carrying your own `model_version`. The heuristic will
> detect that they are not its own and will not overwrite them.**

No API had to be designed. No negotiation was needed. The interface existed in code
before the models were finished.

### 1.3 What I had produced against that contract

`db/load/risk_scores_2026-10-15.csv`:

| | |
|---|---|
| Rows | **751** |
| Columns | `ward_id, score_date, alert_type, raw_score, probability, decision, model_version, confidence_pct, confidence_basis, is_replay, is_demo, validation` |
| Wards | 196, across 7 counties |
| Alert types | 10 of the 12 defined |

Each row already carried a distinct `model_version`, exactly as the guard required:

| `model_version` | rows |
|---|---|
| `ngao-cholera-conditions-2026.10` | 171 |
| `ngao-drought-48d-2026.10` | 160 |
| `ngao-vci3m-observed-2026.10` | 160 |
| `ngao-rvf-stage1-2026.10` | 75 |
| `ngao-logistic-2026.10` | 62 |
| `ngao-flood-rule-2026.10` | 62 |
| `ngao-aflatoxin-henderson-2026.10` | 31 |
| `ngao-glofas-rule-2026.10` | 30 |

The column set matches the `RISK_SCORES` table the backend reads. This was not a format
that needed converting. It was produced to fit.

---

## 2. What integration would have required

### Path A — load the scored rows

| Step | Work required |
|---|---|
| Load `db/load/risk_scores_2026-10-15.csv` into `RISK_SCORES` | one SQL load |
| Make the heuristic yield to those rows | **none** — already implemented at line 132 |
| Make the dashboard display them | **none** — same table, same views |

**Total: one data load.** No refactor, no new endpoint, no schema change, no code review.

### Path B — run the models inside the database

`db/fixes/04_model_scoring.sql` exports the trained models as **38 coefficients, 2
intercepts and 102 isotonic calibration steps**, plus a view that scores every ward using
only `EXP`, `SUM` and `JOIN`.

| Step | Work required |
|---|---|
| Run one SQL file against the Autonomous Database | one script execution |

Oracle then scores every ward with **no Python running anywhere**. This design was chosen
specifically so that integration would not require the backend team to install, serve or
maintain anything.

### Why there were two paths

Path A is a data transfer. Path B is a schema addition. Either works alone. Both were
prepared in advance precisely because I could not know which the team would prefer, and I
did not want the choice to become a blocker.

---

## 3. What was in the submitted system instead

From the team's own `docs/ARCHITECTURE.md`, which defines the twelve alerts the project
promised, with the status the team assigned to each:

| Code | Trigger as defined | Status claimed |
|---|---|---|
| A1 | P(3+ dry days starting ≤5 d) ≥ 70% | **Live** |
| A2 | P(>20 mm/day within 48 h) ≥ 60% | **Live** |
| A3 | Ward aflatoxin risk class high | If time |
| A4 | P(cropland flood ≤3 d) ≥ 60% | If time |
| A5 | Point chosen in tonight's route plan | **Live** |
| B1 | >30% GloFAS members > 5-yr level | If time |
| B2 | P(flash flood ≤2 d) ≥ 60% | Designed |
| B3 | NDVI anomaly > +0.1 over 3 months after above-normal rain | Replay |
| B4 | Forecast VCI3M < 35 within 4–8 wk | Designed |
| C1 | Cholera conditions index high + flood | Static map if time |
| C2 | Same signal as B3 | Replay |
| C3 | High ward aflatoxin risk after wet harvest | Designed |

All three alerts marked **Live** were served by `heuristic-v0`, the module whose own
docstring states its probabilities are "NOT calibrated".

An audit of the deployed application on 16 October 2026 (`DASHBOARD_AUDIT.md`, every page
fetched from the public URL) recorded:

- **A1 displayed `0.000` on every ward**, across all wards on the Ward Risk page.
- **`confidence` was a constant per ward, not per alert.** Ainabkoi/Olare showed `62` on
  all six of its alerts while its risk scores ranged from `0` to `0.668`. This held for
  17 of 17 wards checked. The value also drove a displayed label: wards below about 57
  were shown as `UNCERTAIN`.
- The **Rain & Soil** page served rows dated **December 2006 and January 2007**, with NDVI
  identical on every row for a given ward.
- **Aflatoxin risk was ranked MEDIUM for Racecourse, Huruma, Langas and Kipkenyo** — the
  built-up Eldoret town wards, which are 66–71% buildings.
- **Six of the twelve alerts (B2, B3, B4, C1, C2, C3) were absent from the database.**

---

## 4. What was delivered against the project's stated goal

The project's purpose, from the original concept document:

> *"MvuaSmart will close that gap by turning weather forecasts into simple, practical
> advice for each farm… A farmer might get a message saying, 'Harvest before Thursday.
> Heavy rain is coming.'"*

That is a **ward-level, short-horizon** instruction.

| | Delivered |
|---|---|
| Of the 12 defined alerts, answered by a trained model | **0** |
| Calibrated ward-level probabilities | **0** |
| Alerts validated against held-out data | **0** |
| Models shipped | **1** — a seasonal outlook |

The one model shipped, `ngao-seasonal-v3`, is real work built on real data (NOAA ERSSTv5,
NCEP/NCAR Reanalysis, CHIRPS v2.0, GPCC, geoBoundaries) and I do not dispute its quality.
Its properties are:

| | |
|---|---|
| Question answered | will the October–December season be wet? |
| Geography | **6 regions**; all wards in a region share one value |
| Issue point | once, end of September |
| Horizon | 3 months |
| Outputs | 6 numbers per year |
| Test ROC-AUC | 0.774, **90% CI 0.43 – 0.90** |

It cannot answer any of the twelve, not because of its accuracy but because of its
resolution: it does not resolve a ward and it does not resolve a day.

Two points of fairness about its place in the project, stated precisely:

- It is **not in the alert catalogue**. `docs/ARCHITECTURE.md` lists exactly twelve coded
  alerts (A1–A5, B1–B4, C1–C3) and contains **no occurrence of the word "seasonal"**. No
  code was ever defined for a seasonal product.
- It is nonetheless **properly documented**. `docs/SEASONAL_MODEL.md` is a full technical
  page, 20 mentions, with a source diagram. It is not an undocumented afterthought.

Both its documentation and its code were added on **15 October 2026 at 15:23**, in the
single commit *"Integrate APEX/USSD with the backend, deploy to the Oracle VM, add the v3
seasonal outlook"* — the day of submission.

Its stated purpose, from that document, is: *"the probability that its October–December
short rains will exceed 125% of the 1991–2020 average."* That is a legitimate and
well-posed question. It is simply a different question from any of the twelve.

For comparison, the models prepared for the twelve:

| | Seasonal v3 | The hazard models |
|---|---|---|
| Geography | 6 regions | 196 wards, individually |
| Lead time | 3 months, fixed | 48 h (A2) · 3 d (A1) · 9 d (B1) · 48 d (B4) |
| Issued | once per year | daily |
| Decisions produced | 6 per year | **751 per day** |
| Of the 12 alerts, answers | 0 | **10** |
| Calibration | Brier 0.122, CI 0.43–0.90 | A2 calibration gap **0.000** |
| Held-out testing | 10 seasons | sealed holdout, SHA-256 hashed before opening |

These are complementary instruments, not competing ones. Only one of them addresses the
problem the project was formed to solve.

---

## 5. The conclusion this supports

The integration was **not blocked by engineering difficulty**:

- the receiving interface existed, in the team's code, naming the model it awaited;
- the output existed, in the required format, with the required version markers;
- a second, simpler path existed that required no Python at all;
- the work required was a single data load.

Nothing in the repository indicates a technical obstacle. The load was not run.

A fair summary is therefore: **the delivery system was built and tested; the thing it was
built to deliver was not connected to it.**

---

## 6. How to verify every claim above

All of this is checkable against the public repository `ChristopherKiokoStrathmore/NGAO`
without my involvement.

```bash
git clone https://github.com/ChristopherKiokoStrathmore/NGAO.git
cd NGAO && git checkout bbb1d8c

# 1. the heuristic describes itself as a placeholder for the trained models
sed -n '1,12p' backend/scoring/heuristics.py

# 2. the guard that steps aside for those models, line 132
sed -n '126,134p' backend/scoring/service.py

# 3. what version the heuristic writes under
grep -n NGAO_SCORER_MODEL_VERSION backend/ngao_core/settings.py

# 4. the twelve alerts and the status claimed for each
grep -E '^\| *(A[1-5]|B[1-4]|C[1-3]) *\|' docs/ARCHITECTURE.md

# 5. the alert catalogue has no seasonal entry (expect: 0)
grep -ic seasonal docs/ARCHITECTURE.md

# 6. when the seasonal model and its documentation were added
git log --format='%ad %s' --date=short -- backend/seasonal docs/SEASONAL_MODEL.md
```

The scored rows, the exported coefficients and the validation artefacts referenced in
sections 1.3 and 2 are in `trevorblue/mvuasmart`:

```bash
git clone https://github.com/trevorblue/mvuasmart.git
cd mvuasmart

wc -l db/load/risk_scores_2026-10-15.csv          # 751 scored rows + header
grep -c "INSERT INTO model_coefficients" db/fixes/04_model_scoring.sql
cat data/manifests/holdout_uasin_gishu.json        # sealed-holdout hash and commit
python standalone/jobs/audit.py                    # all services, against a live database
```

---

## 7. Scope of this document

This records what the code shows. It does not allege intent, and it does not claim that
any individual acted in bad faith. People run out of time, and a hackathon week is short.

What it does establish is that the gap between the models and the platform was **not
technical**. The interface was designed, documented in the team's own source, and the
matching output was ready. Whatever prevented the final step, it was not the difficulty
of taking it.

— Trevor Anjeyo, `tvuhyah@gmail.com`
