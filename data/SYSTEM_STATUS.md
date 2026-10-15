# Ngao — system status: what works, how well, and how we know

Technical companion to `TEAM_BRIEFING.md` (for the team) and `FORMULAS.md` (every
formula and where it is used). Updated 14 Oct 2026.

---

## 1. What is trained, and what is not

Of twelve alert types, **two are trained machine-learning models**. Everything else is a
published formula or rule. This is deliberate, not a shortcut.

| | Trained | Why |
|---|---|---|
| **A1 dry window** | **Yes** | Nine harvest seasons of forecasts versus what happened: enough to learn from |
| **A2 heavy rain** | **Yes** | Same data |
| Calibration and abstention | Fitted | Isotonic regression on held-aside seasons |
| B3 Rift Valley fever | No, rule | **One outbreak in the record.** A model trained on one event would be meaningless |
| A3 aflatoxin | No, rule | No Kenyan laboratory samples. Risk class only, never a predicted level |
| A4, B2 floods | No, rule | No radar flood labels yet; trainable later |
| B1 river flood | No, rule | GloFAS publishes its own threshold |
| B4 drought | Not built | NDMA publishes its own indicator |
| C1 cholera | Not built | Needs Ministry of Health case records |
| A5 dryer routing | Optimiser | Not machine learning at all |

**Consequence:** every accuracy claim comes from A1 and A2. They carry the credibility for
the rest, which is why their measurement has to be beyond question.

---

## 2. Measured performance

Leave-one-season-out across training seasons: train on eight harvest seasons, predict the
ninth, rotate, repeat. **2019 and 2021 are sealed and have never been opened.**

| Metric | A1 dry window | A2 heavy rain | What it means |
|---|---|---|---|
| Brier skill vs "normal for this week" | **+0.2412** | +0.0203 | Above 0 beats the calendar |
| ROC-AUC | 0.894 | 0.855 | Ranking ability |
| PR-AUC | 0.943 | 0.316 | For rare events; A2 is 5.5× its base rate |
| Calibration gap | 0.050 | 0.019 | How far "70%" is from reality |
| Base rate | 68.6% | 5.7% | How often the event happens |
| At the shipping threshold | 17,010 right · 2,384 false · 2,503 missed | 229 right · 215 false · 1,390 missed | |
| Catches | **87%** | 14% | Share of real events warned about |
| Right when it alerts | **88%** | 52% | |

**A1 is deployment-grade.** **A2 is not**: it ranks risky days well but at a 60% threshold
stays silent too often. The blueprint notes that covering maize is cheap, so the threshold
should be far lower. Fixing the threshold is a cost decision made on training data, not a
model change.

Plain accuracy is deliberately excluded: always predicting "no heavy rain" would score 94%
and be useless.

---

## 3. The 20 blueprint solutions

### Working (7)

| # | Solution | Mechanism | Deployment-grade? |
|---|---|---|---|
| 1 | Harvest timing | A1 trained model | **Yes** |
| 4 | Aflatoxin risk | A3 weather rule | Directionally right, weights unverified |
| 5 | Field floods | A4 rule | Directionally right, weights unverified |
| 6 | Rain warning | A2 trained model | **No — threshold too cautious** |
| 10 | Disease warning | B3 rule + 2006 replay | **No as a predictor** — fires after the first case |
| 17 | One map for all teams | Shared scores table | **Yes** — structure, not prediction |
| 19 | Honest confidence | Forecast agreement | **Code yes, database no** |

### Partly working (4)

| # | Solution | Works | Missing | To finish |
|---|---|---|---|---|
| 2 | Dryer routing | Ranking and capacity fitting | Real NCPB dryers | Phone call |
| 7 | Two-way replies | Real confidence | Replies raising ward risk | ~1 h |
| 9 | Floods | Flash flood | River flood not joined to Tana data | ~1 h |
| 15 | Human disease risk | Shares the B3 signal | Routing to health roles | Script written |

### Not built (9)

| # | Solution | Reason | Could we? |
|---|---|---|---|
| 3, 8 | Tonnes saved | Not reached yet | **Yes, ~30 min** — two drying formulas |
| 11 | Drought | Blueprint: "if time" | Yes, ~1 h; data downloaded |
| 12 | Grazing options | Blueprint: "designed, not built" | Medium effort |
| 13 | Sell timing | Blueprint: designed | Trigger inside B4 |
| 14 | Cholera | Trained model needs MoH records | **Index version yes**, needs census tables |
| 16 | Market testing | Needs KALRO samples | Only as a risk class |
| 18 | Priority lists | Blueprint: designed | Small once B4 exists |
| 20 | Reaching people | Not role A | Louisa, Dennis |

**Totals: 7 working, 4 partly, 9 not.** Of the 9, five are states the blueprint planned
for, two are blocked by institutional data requests, and two are small tasks not yet
reached.

---

## 4. Trustworthiness tests

| Test | Status | Detail |
|---|---|---|
| **1. Traceable to source** | Partly | My code traces every figure to a satellite measurement. The loaded database still computes confidence as `55 + MOD(ward_id × 7, 30)` |
| **2. Tested on unseen data** | Partly | Training seasons yes. **The sealed 2019/2021 test has not been run** |
| **3. Rules fixed before testing** | Partly | A1, A2 yes — frozen and untouched. **B3 changed four times after seeing 2006**; disclosed, and presented as a demonstration not a skill claim |
| **4. No future information** | **Yes** | Every row carries the exact time it became knowable; tests fail the build on any leak |
| **5. Misses shown with hits** | Partly | The replay publishes false alarms and late timing. The dashboard scorecard still counts invented messages |

**Three of five pass. Both failures are in the loaded database, not the models.**

---

## 5. Known limitations to state openly

| Limitation | Effect |
|---|---|
| Nine harvest seasons is a small training set | Wide uncertainty on season-to-season performance |
| Satellite rainfall is an estimate, not a gauge | Labels carry error; two independent records are compared and disagreements reported as uncertain |
| One Rift Valley fever outbreak | B3 cannot be validated, only demonstrated |
| B3 fires after the first human case | The blueprint's "2–6 weeks" claim is not reproducible and should be corrected |
| Mandera alerts cannot be verified | Surveillance was passive; reported as unverified, not as a false alarm |
| Aflatoxin and flood weights are our choice | Not tested against measured contamination or radar flood maps |
| Tana 5-year flood level rests on ~9 years | The usable record starts 1997, not 1984; label as approximate |
| Vegetation sampled at ward centre in the inherited data | Our own export uses whole-ward averages |
| Dryers are placeholders | Routing logic is real; the three dryers are not |

---

## 6. Data holdings

| Dataset | Coverage | Rows |
|---|---|---|
| GFS forecast archive | Uasin Gishu, 9 harvest seasons 2017–2025 | 42,687 |
| ECMWF forecast archive | Uasin Gishu, Nov 2024 – Oct 2026 | 21,700 |
| ERA5-Land soil, temperature, humidity | Uasin Gishu 2017–2026; Garissa 2005–2007 and 2026 | 110,732 + |
| MODIS vegetation | 6 counties | 43,692 |
| Static layers (terrain, land cover, population) | 6 counties | 61 + |
| MODIS flood extent, Nov–Dec 2006 | 5 counties | 140 |
| CHIRPS rainfall | Garissa 2006–07; 4 replay counties 2006–07; monthly normals 1981–2007 | ~40,000 |
| GloFAS river flow | Uasin Gishu, Garissa, Tana reanalysis 1984–2007 | 59,000 |
| Ward boundaries | 7 counties | 61 wards, IDs match NgaoDB exactly |
| 2006 outbreak timeline | CDC MMWR 2007;56(4):73–76 | 10 events |

All public, free and Kenyan.

---

## 7. Bugs found and fixed

Seven, three of which would have produced false accuracy claims.

| # | Bug | Effect if unfixed |
|---|---|---|
| 1 | Rare-event class weighting inflated probabilities | A2 scored **−0.128**, worse than doing nothing |
| 2 | A2 scored against a flat average, not weekly climatology | Wrong baseline, so the comparison was unfair |
| 3 | Calibration fitted once on a fixed season | Probabilities did not transfer between wet and dry years |
| 4 | Single-band reducer named its output "mean" | **All vegetation values came back empty** |
| 5 | Rainfall script leaked a dataset per day | Silently dropped days once RAM ran out, leaving holes |
| 6 | Grain-moisture equation returns dry-basis percent | Gave "92% moisture"; now matches published maize tables |
| 7 | Label builder dropped partially labelable rows | Lost valid heavy-rain training rows |

---

## 8. What remains

| Order | Task | Time | Blocking what |
|---|---|---|---|
| 1 | Apply the four database fixes | 1 h | The invented confidence is still live |
| 2 | **Run the sealed 2019/2021 test** | 30 min | **The accuracy number for the slide** |
| 3 | Lower A2's threshold | 30 min | A2 misses 86% of heavy rain days |
| 4 | Daily scoring in SQL | 2 h | The "Run morning scoring" button |
| 5 | Drying weight and fee formulas | 30 min | The tonnes-saved headline |
| 6 | Wire replies into ward risk | 1 h | The two-way claim |
| 7 | Join river flood to Tana data | 1 h | B1 |
| 8 | Cholera conditions index | 1 h | C1, needs census tables |

Steps 1–3 close both failing trustworthiness tests.
