# Ngao — system status: what works, how well, and how we know

> **CORRECTION, 22 December 2026.** The A1 and A2 accuracy figures in this document were
> superseded. Eight of 31 wards had no rainfall record and the labels were reading that
> silence as "no event", which inflated both models; A2 then failed a newly sealed season.
> This document is kept as written. The corrected figures and the measurements are in
> [`docs/ACCURACY_CORRECTION.md`](docs/ACCURACY_CORRECTION.md).

Technical companion to `TEAM_BRIEFING.md` (for the team) and `FORMULAS.md` (every
formula and where it is used). Updated 15 Oct 2026.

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
| A4, B2 floods | No, rule | Limited mapped MODIS events now downloaded for review; not enough complete labels for training or validation |
| B1 river flood | No, rule | GloFAS publishes its own threshold |
| B4 drought | Observed ward-level VCI3M indicator built; forecast not built | Uses available MODIS NDVI and NDMA class threshold; not a 4–8 week forecast |
| C1 cholera | Not built | Needs Ministry of Health case records |
| A5 dryer routing | Optimiser | Not machine learning at all |

**Consequence:** every accuracy claim comes from A1 and A2. They carry the credibility for
the rest, which is why their measurement has to be beyond question.

---

## 2. Measured performance

Leave-one-season-out across training seasons: train on eight harvest seasons, predict the
ninth, rotate, repeat. **2019 and 2021 were sealed from the start and were opened once, on 16 October 2026, after the predictions were frozen with a SHA-256 and the commit hash. A1 scored ROC-AUC 0.9159 and Brier skill +0.1271; A2 scored 0.8440 and +0.0766. Both models are now final and may not be retuned.**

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
| Global Flood Database MODIS event catalog and ward summaries | 6 counties; events listing Kenya in country codes and intersecting project wards, 2002–2018 | 32 events; 5,472 ward-event rows, 1,697 with mapped data |
| CHIRPS rainfall | Garissa 2006–07; 4 replay counties 2006–07; monthly normals 1981–2007 | ~40,000 |
| GloFAS river flow | Uasin Gishu, Garissa, Tana reanalysis 1984–2007 | 59,000 |
| ENSO and seasonal outlook references | NOAA historical ONI + October 2026 outlooks; ICPAC OND 2026 outlook; FSNWG August 2026 report | Source snapshots; not wired into models |
| Ward boundaries | 7 counties | 61 wards, IDs match NgaoDB exactly |
| 2006 outbreak timeline | CDC MMWR 2007;56(4):73–76 | 10 events |

All public, free and Kenyan.

### Demo additions (15 Oct 2026)

- `models/seasonal_context.py` produces a structured, dated source context from
  `reference/climate_outlooks/ond_2026_context.json`. It does not downscale or
  infer a ward/plot rainfall probability.
- `models/drought_status.py` computes an observed ward VCI3M status only from
  NDVI composites available by the requested as-of date. Six composites are
  required. VCI3M below 35 is labelled `drought_watch`; the output carries no
  forecast probability and does not generate agronomic advice.
- The 15 Oct 2026 Uasin Gishu run produced 31 ward rows from a latest composite
  dated 14 Sep and available 7 Oct: 15 wards were below the VCI3M 35 threshold
  and 16 were not. This is an unvalidated monitoring indicator, not predicted
  drought occurrence. Outputs are in `models/artifacts/`.
- These Python outputs are not yet connected to APEX/API/USSD alert delivery.
- Global Flood Database (GFD) review export: 32 mapped event images whose catalog
  country-code list includes Kenya intersect the six selected county ward geometries
  (2002–2018); some are attributed to neighboring countries. There are 5,472
  ward-event rows, 1,697 with mapped data, and 31 ward-event samples with mapped
  flooded share >=1% across 13 events. Mapped positives are uneven (Uasin Gishu 1,
  Garissa 2, Tana River 9, Kilifi 18, Mandera 1, Wajir 0). These are event-map
  observations, not verified non-event labels; no trained or validated flood
  probability model follows from this data alone. CSVs are under
  `raw_exports/flood_labels/`.

### What the climate-risk demo is meant to provide

The immediate work focus is **drought condition and flood exposure**. A1/A2 remain
separate, near-term rainfall alerts in the farmer panel; neither is a flood model.
A2 heavy-rain information may be one input to a separately labelled flood-risk
heuristic, but rain over 20 mm is not itself flooding.

| Card | What a connected product should tell the user | Current state | Next required build |
|---|---|---|---|
| **Season outlook (context)** | What an attributed official source says about ENSO strength and seasonal rainfall, with issue/valid dates, uncertainty, and geography. | NOAA/ICPAC statements are saved. The ICPAC map is regional; no ward lookup or app display exists. NOAA ENSO strength is not a Kenya impact probability. | Keep as dated context, match a ward only if forecast-zone geometry supports it, and show seasonal preparation guidance only after review. |
| **A1 — dry window** | Chance of 3+ dry days starting within five days. | Existing near-term dry-window model; not a flood alert. | Keep its action ("harvest and dry") separate, with forecast scale, dates/source, and uncertainty. |
| **A2 — heavy rain** | Chance of >20 mm in a day within 48 hours. | Existing near-term heavy-rain model; not a flood forecast. It may contribute rainfall context to a distinct flood heuristic. | Keep its action ("cover maize already drying") separate and conditional on maize being in the drying process. |
| **Drought condition** | Observed vegetation condition such as VCI3M, with observation and availability dates. | Observed ward VCI3M is computed from MODIS. VCI3M <35 is a watch indicator, not proof or a future drought prediction. | Put the dated condition in the ward view and add an extension-reviewed response. Build the 4–8 week forecast only with suitable archived inputs and independent outcomes. |
| **Flood exposure** | Terrain, river, and observed-flood context associated with exposure; explain the measured factors without claiming a flood forecast. | Static HAND/low-ground/cropland layers, 2006 extent estimates, GloFAS data at selected river locations, and sparse GFD event maps exist. The A4/B2 score is heuristic, not validated probability. | Produce an evidence card with measured exposure factors and dates. Keep river overflow, surface/flash flood, historical extent, and heavy rain distinct. Label a forecast unavailable unless a validated forecast supports it. |
| **Plot-informed action and delivery** | Given consented location, crop, and growth stage, select a safe, reviewed action and deliver it. | Ward/grid-level forecasts and some rules exist. Plot profile and new climate outputs are not wired into delivery end-to-end. | Resolve the selected farm to supported area data, collect crop/stage with consent, use reviewed conditional actions, and connect to APEX/API/SMS/USSD without implying acre-resolution forecasts. |

Every card should show area, time horizon, status, action, data date/source, and
resolution. If inputs cannot support a forecast, say **forecast unavailable**; do not
replace the missing forecast with a risk score that looks probabilistic.

**Next build priority:** a ward-level drought-condition and flood-exposure evidence
panel, alongside distinct A1/A2 rainfall cards. Include seasonal context as attributed
background, not a ward prediction. Show dates, source resolution, and uncertainty;
only show approved actions matching the risk and crop-stage inputs. This is integration
and transparent decision support, not a new seasonal or flood ML model.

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
