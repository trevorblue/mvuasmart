# Dashboard audit: does what it displays match what we have?

> **CORRECTION, 22 December 2026.** The A1 and A2 accuracy figures in this document were
> superseded. Eight of 31 wards had no rainfall record and the labels were reading that
> silence as "no event", which inflated both models; A2 then failed a newly sealed season.
> This document is kept as written. The corrected figures and the measurements are in
> [`docs/ACCURACY_CORRECTION.md`](docs/ACCURACY_CORRECTION.md).

Checked against the live app at `https://158.180.57.75.sslip.io/ords/r/ngao/ngao-mvuasmart/`
on 16 October 2026. Every page fetched and read. Public, no login.

**Short answer: no, and the mismatch runs in both directions.** The dashboard shows things
we do not have, and does not show most of what we do have.

---

## 1. The most important thing: it is a different product

The blueprint describes **outbound hazard forecasting** — satellites and weather models
push a ward-level warning to a farmer.

The dashboard is built around **inbound disease reporting** — a co-op member dials USSD,
reports a sick animal, and a vet verifies it. Its own words:

> *"How alerts arrive: member dials USSD → picks co-op → enters member number → OTP
> verification → reports disease. Each report lands here as PENDING until a vet confirms
> or rejects it."*

**Those are opposite directions of data flow.** Neither is wrong, but they are not the
same system, and only three pages overlap with our models: **Ward Risk**, **Insurer
View** and **Rain & Soil**.

| Page | What it is | Uses our models? |
|---|---|---|
| Co-op Command Centre | Co-op KPIs, demo profit | No |
| Live Disease Alerts | **Inbound** USSD reports, vet-verified | No |
| Outbreak Map & Spread | Spread of reported cases | No |
| Vet Verification | Approval workflow | No |
| Send Co-op Alerts | Outbound messaging | Would consume ours |
| Yield, Profit & Partners | Pricing formulas | **Uses v3 seasonal, not ours** |
| Live Message Feed | SMS log | Would consume ours |
| USSD Phone Simulator | Demo handset | No |
| **Ward Risk** | **Risk per ward per alert** | **Should be ours. Is not.** |
| **Flood & Climate Risk Map** | Map of the same | **Should be ours. Is not.** |
| **Rain & Soil** | Weather series | **Should be ours. Is 2006 data.** |
| Members / Cooperatives | Registry | No |
| Alert Templates | Message text | Empty |
| Farmer View: My Ward Alerts | Per-ward view, EN/SW | Would consume ours |
| **Insurer View** | Ward risk sorted | **Should be ours. Is not.** |

---

## 2. What the dashboard shows that we do NOT have

### 2.1 A confidence number that is a property of the ward, not the risk

From **Ward Risk**, Ainabkoi/Olare, all six alerts on one day:

| Alert | Risk score | Decision | Confidence |
|---|---|---|---|
| A1 dry window | **0** | NONE | **62** |
| A2 heavy rain | **0.668** | **ACT** | **62** |
| B1 "RVF" | 0.1435 | NONE | **62** |
| A4 field flood | 0.3699 | WATCH | **62** |
| A5 dryer routing | 0.4048 | WATCH | **62** |
| A3 aflatoxin | 0.4056 | WATCH | **62** |

Risk runs 0 → 0.668. **Confidence is 62 on every row.** Cheptiret/Kipchamo: every alert
**69**. Checked across all 17 wards on the page: **17 of 17 have a single confidence
value shared by all their alerts.**

Insurer View confirms it ward by ward: Racecourse **82**, Soy **80**, Kiplombe **79**,
Huruma **76**, Ngeria **75**, Kipkenyo **72**, Tarakwa **71**, Langas **70**, Ngenyilel
**68**, Kapsaos **67**, Kimumu **65**, Ainabkoi **62**, Kapkures **60**, Kipsomba **56**,
Tulwet/Chuiyat **55**.

**It is not a measure of anything. We do not have this number and cannot produce it.**

**And it is not cosmetic — it drives a label.** Kipsomba (56) and Tulwet/Chuiyat (55)
display risk level **UNCERTAIN**, while wards above ~57 show LOW/MEDIUM/HIGH. So an
invented number is deciding whether a ward is shown as uncertain.

### 2.2 Aflatoxin risk in the middle of Eldoret town

Insurer View ranks **aflatoxin MEDIUM** for **Racecourse, Huruma, Langas, Kipkenyo** —
the built-up Eldoret wards. Those are the same wards our drought work had to exclude
because they are 66–71% buildings with almost no farmland.

**We have no maize-drying risk for a town ward, and would refuse to emit one.**

### 2.3 Weather pages serving 2006

**Rain & Soil**, first rows:

```
Abakaile  Garissa  12/23/2006  rain_1d 0  rain_7d 14.35  rain_30d 79.82  ndvi .6598  OBSERVED
Abakaile  Garissa  12/24/2006  ...                                        ndvi .6598
Abakaile  Garissa  1/3/2007    ...                                        ndvi .6598
```

Two problems. The dates are **December 2006 and January 2007** — the Rift Valley fever
replay window, presented as the weather feed. And **NDVI is `.6598` on every row**, so it
is one static value per ward, not a time series.

**We have CHIRPS complete to 2026 (457/457 days, 444/444 months) and masked MODIS NDVI
2001–2026 for seven counties.** None of it is in there.

### 2.4 A1 reading zero everywhere

**Every A1 row on Ward Risk: risk score 0.000.** Our strongest model — ROC-AUC 0.948 —
displays nothing at all.

### 2.5 B1 still labelled "Rift Valley fever risk"

The blueprint has B1 as river flood and B3 as RVF. The dashboard shows
`B1 — Rift Valley fever risk`. This is the exact bug `db/fixes/01_alert_types.sql` fixes.

---

## 3. What we have that the dashboard does NOT show

| Ours | Status | On the dashboard? |
|---|---|---|
| **B4 drought forecast**, 48 days, validated in 5 counties and both ENSO phases | Our strongest validated asset | **Absent entirely** |
| **B4 observed VCI3M**, bias-corrected, agrees with ICPAC | Working | **Absent** |
| **B2 flash flood**, 6-hourly intensity | Built | **Absent** |
| **B3 RVF two-stage** | Built, honestly limited | **Absent** (B1 carries the name) |
| **C1 cholera** county index | Built | **Absent** |
| **C2 / C3** health routing | SQL written | **Absent** |
| **A1 calibrated probability** | ROC-AUC 0.948 | Shows **0** |
| **A2 calibrated probability** | ROC-AUC 0.867, catches 52% | Shows a heuristic |
| **A4 flood rule** validated on 3 held-out floods | Working | Shows a heuristic |
| **A3 Henderson equation** | Validated vs published tables | Shows a heuristic |
| **A5 dryer routing** with 4 real NCPB sites | Built | Shows a heuristic score |
| **475 scored rows, 163 wards, real model output** | Ready in `db/load/` | **Not loaded** |
| **Honest confidence** (NULL, or a counted measure for A2/B4) | Ready | Replaced by the ward constant |

**Six of the twelve blueprint alerts do not exist in the database at all:** B2, B3, B4,
C1, C2, C3.

---

## 4. What the dashboard gets right

This matters and should be said plainly.

1. **Demo data is labelled.** Twelve cooperatives all read "(demo)". Disease reports are
   tagged `DEMO`. Yield & Partners carries an explicit note:
   > *"DEMO DATA: co-ops, members, disease reports, harvests, prices and seed trials
   > shown here are seeded demonstration records (marked SYNTHETIC / DEMO). Climate
   > data, ward boundaries and the v3 seasonal outlook model output are real."*

   That is exactly the discipline we argued for.

2. **The v3 seasonal model IS wired in, and properly.** The pricing rules are stated on
   the page:
   > premium = 4% + 6% × P(wet) + 1% per confirmed outbreak (max 5)
   > loan rate = 12% + 4% × P(wet) + 0.5% per confirmed outbreak
   > *"P(wet) is the real v3 seasonal model probability for OND 2026"*

   **So one of the team's two models is integrated. It is not ours.**

3. **61 wards, both counties, correct names**, Garissa and Uasin Gishu, English and
   Kiswahili on the farmer view. The ward layer matches ours exactly.

4. **The app itself is good**: USSD simulator, vet verification workflow, outbreak map,
   insurer view, installable PWA.

---

## 5. Against the blueprint: what we set out to do, and where each part stands

| # | Blueprint alert | We built | In the database | On the dashboard |
|---|---|---|---|---|
| A1 | Dry window | **Validated model, AUC 0.948** | heuristic | shows **0** |
| A2 | Heavy rain 48h | **Validated model, AUC 0.867** | heuristic | heuristic |
| A3 | Aflatoxin | **Henderson, validated** | heuristic | heuristic, fires in town wards |
| A4 | Field flood | **Validated on 3 held-out floods** | heuristic | heuristic |
| A5 | Dryer booking | Routing logic, 4 real sites | heuristic score | heuristic score |
| B1 | River flood | **Threshold tested, 45-day watch** | **mislabelled as RVF** | **mislabelled as RVF** |
| B2 | Flash flood | 6-hourly physics | **absent** | **absent** |
| B3 | Rift Valley fever | Two-stage, failure published | **absent** | **absent** |
| B4 | Drought | **Validated, 5 counties, both phases** | **absent** | **absent** |
| C1 | Cholera | County index + case data | **absent** | **absent** |
| C2 | Human RVF | SQL written | **absent** | **absent** |
| C3 | Food safety | SQL written | **absent** | **absent** |

**Scorecard: 12 of 12 designed. 11 of 12 built on our side. 6 of 12 exist in the
database. 0 of 12 are being served from our models.**

---

## 6. Why this is a problem in both directions

**Things on screen we cannot defend:**
- A confidence number that is constant per ward and drives an UNCERTAIN label
- Aflatoxin risk for wards that are 70% buildings
- A weather page dated 2006 with a frozen NDVI value
- B1 labelled as a disease when the blueprint says river flood
- A1 showing 0 everywhere

**Things we can defend that nobody can see:**
- The drought forecast, which is our single best-validated model
- Calibrated probabilities on A1–A4
- The honest confidence design
- Six alert types

**If a judge opens Ward Risk and sorts by Confidence, they will see 62 against both a
0.000 risk and a 0.668 risk in the same ward.** That is the question with no answer.

---

## 7. What closes the gap

Nothing new has to be built. It is the four SQL files and one CSV, all written and tested:

| Step | File | Fixes |
|---|---|---|
| 1 | `db/fixes/01_alert_types.sql` | Adds B2, B3, B4, C1, C2, C3; B1 becomes river flood; RVF becomes B3 |
| 2 | `db/fixes/02_honest_demo_rows.sql` | Flags demo rows, keeps them off the scorecard |
| 3 | `db/fixes/03_c2_c3_routing.sql` | Wires C2 and C3 |
| 4 | `db/fixes/04_model_scoring.sql` | Loads A1 and A2 so Oracle scores in SQL |
| 5 | `db/load/risk_scores_2026-10-15.csv` | **475 real rows, 163 wards, 7 alert types** |

Then `confidence_pct` goes NULL except where a real measure exists, and the UNCERTAIN
label needs re-deriving from the probability instead.

**Blocked on one thing: our database access has returned 403 since the evening of
15 October.** Steps, verification queries and a one-line reversible fallback are in
`db/RUNBOOK.md`.

---

## 8. If the SQL cannot be applied before the pitch

Say this, and it is defensible:

> *"The dashboard you are seeing runs on seeded demonstration data, and it is labelled
> as such throughout. The forecasting models behind it are validated separately — the
> dry-window model scores 0.948, the flood rule was tested on three floods it had never
> seen, and the drought forecast beats both baselines in five counties. Connecting them
> is four SQL scripts; they are written, tested and in the repository."*

**What must not be said** is that the Ward Risk numbers or the confidence column are
model output. They are not.
