# Ngao data and models: handover for the dashboard team

> **CORRECTION, 22 December 2026.** The A1 and A2 accuracy figures in this document were
> superseded. Eight of 31 wards had no rainfall record and the labels were reading that
> silence as "no event", which inflated both models; A2 then failed a newly sealed season.
> This document is kept as written. The corrected figures and the measurements are in
> [`docs/ACCURACY_CORRECTION.md`](docs/ACCURACY_CORRECTION.md).

Written for the Ngao team — whoever is building the APEX dashboard, the USSD/SMS
bridge, and the slides. 15 October 2026.

This says what exists, what it is worth, exactly where to plug it in, and what is still
being worked on. Read §1 and §2 if you only read two sections.

---

## 1. The thing you need to know first

**I checked NgaoDB directly today. The dashboard is running on invented numbers.** Not
an accusation of anyone — the demo load was built before the models existed, and nobody
replaced it. But it must be replaced before Friday, and here is the proof:

| What I found | Query result |
|---|---|
| **Confidence is unrelated to risk** | Ward 27017: `probability = 0`, `confidence_pct = 84`, `decision = NONE` |
| Same spread at every risk level | `NONE` rows: confidence 55–84. `ACT` rows: confidence 60–84. **Identical.** |
| **No trained model is used** | `model_version` is `heuristic-v0.1-replay` and `heuristic-v0-demo` |
| **Alerts back-dated to 2006, marked SENT** | 90 rows, `sent_at` 2006-10-22 → 2006-11-19, `approved_by = REPLAY_DEMO` |
| **B1 is mislabelled** | `alert_type = 'B1', hazard = 'rvf'`. In the blueprint B1 is river flood and B3 is RVF |
| **Half the services are absent** | Only 6 alert types exist: A1–A5, B1. B2, B3, B4, C1, C2, C3 are not in the database |
| **A1 has no alerts at all** | A2 has 9, A3 66, A4 45, B1 90, A1 **zero** — and A1 is the strongest model we have |

**The risk:** a judge clicks a ward, sees "84% confidence" where the model says 0% risk,
and asks where 84 comes from. There is no answer. That number is already in **162
message bodies**.

**The fix is four SQL files, in order.** See §4.

---

## 2. What to load, in order, with one command each

Everything is in `db/`. Run them in this order against NgaoDB.

| # | File | What it does |
|---|---|---|
| 1 | `db/fixes/01_alert_types.sql` | Adds B2, B3, B4, C1, C2, C3. Moves RVF from B1 to B3 and makes B1 river flood. Adds Swahili and English templates. **Safe to re-run.** |
| 2 | `db/fixes/02_honest_demo_rows.sql` | Adds `is_demo` to alerts and messages, flags the invented rows, rebuilds `v_scorecard` to exclude them, adds `v_replay_scorecard`. |
| 3 | `db/fixes/03_c2_c3_routing.sql` | Wires C2 and C3. They derive from B3 and A3, share the parent's `score_id` and `probability`, and record `derived_from_alert_id` so they cannot drift. Ends with a drift check that must return **zero rows**. |
| 4 | `db/fixes/04_model_scoring.sql` | Creates `model_coefficients`, `model_intercept`, `model_calibration` and loads the trained A1 and A2 models **as data**. Oracle then scores every ward in pure SQL — no Python, no OML4Py. |

Then load the real scores:

| File | What it is |
|---|---|
| `db/load/risk_scores_2026-10-15.csv` | **475 rows, 163 wards, 7 alert types.** Real model output in the shape `risk_scores` already uses. Regenerate any day with `python data/models/score_all_wards.py --as-of YYYY-MM-DD`. |

### The confidence column — please read this before wiring it

`confidence_pct` is **NULL on purpose** in most rows, and `confidence_basis` says why.

There is no honest way to turn one calibrated probability into a separate confidence
number. **The probability already is the uncertainty.** A second number beside it can
only be decoration, and decoration is what we are removing.

Two alert types do carry a real measured value:

| Alert | Confidence means | Why it is real |
|---|---|---|
| **A2** | share of the last 5 GFS runs expecting a 20 mm day | A counted frequency of model agreement. Five runs agreeing really is more trustworthy than one. |
| **B4** | the blend weight for that county | Says how much of the forecast is model and how much is persistence. |

Everything else: `confidence_pct = NULL`, `confidence_basis = 'none: probability is the
uncertainty'`. **On screen, show the probability. Do not invent a confidence.**

---

## 3. What each alert is, what it is worth, and who it goes to

Validation status travels with the data, in the `validation` column of the scores CSV.

### Working, with a number you can defend on a slide

| Code | Alert | Audience | Measured performance |
|---|---|---|---|
| **A1** | Dry window — harvest and dry now | farmers | **ROC-AUC 0.948, Brier skill +0.109** |
| **A2** | Heavy rain within 48 h — cover the maize | farmers, dryer operators | **ROC-AUC 0.867, Brier skill +0.085, catches 52% of storms** |
| **A3** | Aflatoxin risk — dry below 13%, sort, test | farmers, cooperatives | Henderson equation matches published ASABE D245.6 tables. **NCPB's own 13.5% intake gate independently corroborates our 13.0% advice.** |
| **A4 / B2** | Field flood / flash flood | farmers, herders | **Ward ranking validated on 3 held-out floods.** Its top-20 wards flooded 13.6% against a 9.2% all-ward average; the previous terrain term managed 7.8%, worse than random. |
| **B4** | Drought, 48 days ahead | herders, grazing committees, NDMA | **Beats both climatology and persistence in all six counties, and in both El Niño and La Niña years.** |

### Built, but do not claim performance

| Code | Alert | Honest status |
|---|---|---|
| **B1** | River flood at Garissa | **Threshold now tested.** Fires through the 1997-98 El Nino river floods (peak 1588 m3/s, 107 days above the 5-year level) and stays silent through 2006 (peak 692, 66% of the level) when the flooding was rain-driven, not a Tana main-channel flood. The *forecast lead time* is still untested, because the ensemble we hold covers only the next 30 days. See `artifacts/replay_b1_river_flood.json`. |
| **B3** | Rift Valley fever | **Failed its independent test.** See §5. Now two-stage, and stage 2 cannot fire at all without livestock reports, so every row is WATCH at most. |
| **C1** | Cholera | **Tested across all 47 counties and it FAILED: ROC-AUC 0.548, a coin flip.** Adding DHS sanitation data made it worse (0.454), which showed the outcome itself is biased - bulletins measure surveillance, not disease. Ships as a conditions description, not a prediction. `probability` null. Ward-level refused by the code. |
| **C2 / C3** | Human RVF / food safety | Pure routing of B3 and A3 to health audiences. **C2 inherits B3's failed test and must carry the same caveat.** |
| **A5** | Dryer booking | Allocation, not a risk score. Run `python data/models/dryer_booking.py`. Four real NCPB sites; five fields are demo-filled and every output row names them. |

---

## 4. Where the data lives

| Path | What |
|---|---|
| `data/raw_exports/<county>/` | Everything downloaded: GFS and ECMWF forecasts, CHIRPS rainfall, masked MODIS NDVI 2001–2026, ERA5-Land, GloFAS, static terrain and land cover, flood extent for 4 events, ward boundaries |
| `data/reference/climate_outlooks/` | ICPAC OND 2026 outlook, FSNWG El Niño report, NOAA ENSO probabilities, **ONI history 1950–2026** |
| `data/reference/dryers/` | `dryer_sites.csv` (published facts only) and `dryer_sites_demo.csv` (gaps filled, each named in `demo_fields`) |
| `data/reference/cholera/` | Extracted bulletin CSVs. The 52 source PDFs are git-ignored at 367 MB — `python data/pipelines/06_cholera_bulletins.py fetch` re-downloads them |
| **`data/models/artifacts/`** | **All measured results and trained coefficients.** Start with the three `.md` files |

### The results worth putting on slides

| File | What it proves |
|---|---|
| `artifacts/B4_ENSO_VALIDATION.md` | Drought forecast works in La Niña **and** El Niño, all six counties |
| `artifacts/B4_DROUGHT_FORECAST_RESULT.md` | The forecast result, and the ablation showing why ocean indices were removed |
| `artifacts/RVF_2018_RESULT.md` | **The honest failure.** Read before saying anything about RVF |
| `artifacts/flood_susceptibility_validation.csv` | The 3-of-3 held-out flood proof |
| `artifacts/model_shootout_uasin_gishu.json` | XGBoost, LightGBM, CatBoost, random forest and an ensemble all tested. Logistic won on Brier skill |
| `artifacts/thresholds_uasin_gishu.json` | The cost curve behind A2 = 0.15 |
| `data/GLOSSARY.md` | Every term in plain English. **Read this before the pitch.** |
| `data/SEASONAL_MODEL_v3.md` | **Team Daraja's seasonal model: where it goes, what it answers, what it must not be compared to.** Read before putting any AUC on a slide. |
| `artifacts/replay_b1_river_flood.json` | B1's threshold test: catches 1998, correctly silent in 2006 |

---

## 5. Two decisions the team has already taken, and must not drift from

### A2 fires at 0.15, not the blueprint's 60%

| Threshold | Fires in 9 seasons | Storms caught |
|---|---|---|
| 0.60 (blueprint text) | 49 | **3%** |
| **0.15 (decided 15 Oct)** | 2,208 | **52%** |

Heavy rain falls on 3.7% of ward-days. A calibrated model almost never reaches 60%
confidence in something that rare, because saying so would be false. **At the published
threshold A2 effectively never fires.** The blueprint text needs updating to 15%.

### B3 Rift Valley fever is a demonstration, not a validated warning

The rule was adjusted **four times** while looking at the 2006 Garissa outbreak, so the
2006 figure of 13–29 days measures nothing. Tested on the 2018 Wajir outbreak it had
never seen, with the design committed beforehand:

| County | Human cases | Wards on ACT | Days before the first case |
|---|---|---|---|
| **Wajir** | **24** | 19/30 | **1** |
| Garissa | 0 | 15/30 | 17 |
| Tana River | 0 | 5/15 | 17 |

One day of warning in the outbreak county, **seven days behind the herders** who were
already reporting abortions, and two case-free counties alerted sixteen days earlier.

**Why, and the fix:** Kenya's Directorate of Veterinary Services activated syndromic
surveillance in early May 2018 *because rainfall reports indicated flooding risk* —
exactly what B3 computes. So the weather signal is the right trigger to **switch
surveillance on** and the wrong trigger to tell a herder to vaccinate.

B3 is now two stages:

| Stage | Trigger | Audience | Says |
|---|---|---|---|
| **WATCH** | rain + persistent greenness | vets, DVS | *start checking animals in these wards* |
| **ACT** | + a livestock abortion report | herders | *vaccinate now* |

**Never say:** "validated", "proven", or "2–6 weeks of warning".

---

## 6. How to regenerate anything

```
# train A1 and A2, write coefficients and calibration
python data/models/train.py --county uasin_gishu

# choose thresholds from the cost curve
python data/models/thresholds.py --county uasin_gishu

# export the models as SQL for Oracle to score natively
python data/models/export_scoring_sql.py --county uasin_gishu

# score every ward for a given day -> db/load/risk_scores_<date>.csv
python data/models/score_all_wards.py --as-of 2026-10-15

# drought: observed status, and the 48-day forecast
python data/models/drought_status.py --county garissa --as-of 2026-10-15
python data/models/drought_forecast.py --county garissa

# the honest RVF replays
python data/models/replay_rvf.py
python data/models/replay_rvf_2018.py

# A5 dryer route plan for tomorrow
python data/models/dryer_booking.py --county uasin_gishu --date 2026-10-16

# C1 cholera conditions index
python data/models/cholera_risk.py --as-of 2026-10-15

# tests
cd data/models && python -m pytest tests/ -q
```

---

## 7. Four bugs found, every one silently wrong

Worth knowing because each produced plausible numbers that were false.

1. **The drought index was ranking wards by how built-up they were.** Correlation −0.644
   with built-up fraction. Langas (71% buildings, inside Eldoret town) read "extreme
   drought" during the growing season. Cause was not the land-cover mask, which changed
   almost nothing: it was a twenty-year greening trend, which correlates −0.773 with
   built-up fraction. Fixed by removing each ward's trend and refusing to score wards
   below 40% vegetated. Now −0.189.
2. **The flood rule was worse than random.** Its top-20 "flood-prone" wards flooded
   17.5% in 2006 against an 18.5% all-ward average. Height above nearest drainage is
   saturated in flat terrain — median 0.72, and 32 of 140 wards above 0.95 — so it had
   no information left. Replaced with JRC surface-water history.
3. **A2 was looking at the wrong two days.** `gfs_d1` describes the issue day itself, so
   the 48-hour window is `d2+d3`, not `d1+d2`.
4. **CHIRPS reported 93 of 120 months missing when every URL was fine.** Three retries
   fired within milliseconds of each other with no pause, so a server briefly refusing
   connections refused all three. Would have silently corrupted any rainfall feature.

---

## 8. Proof that the system works

`EVIDENCE.md` is the document to read before the pitch, and to hand to anyone who asks
"how do you know this works?". It sets out five independent kinds of proof - out-of-
sample validation, held-out events, agreement with independent published sources, a
pre-registered test we failed and published, and the bugs we caught in our own work -
and then lists, plainly, the eight claims we CANNOT make.

Also in it: the soil work from NGAO_SOIL_LOCATION.md was **specified and never built**.
Nothing in the system claims soil awareness. Its one adopted idea - compute statistics
over cropland pixels only - is what fixed the drought indicator.

## 9. What we are still working on

See `WORK_IN_PROGRESS.txt` in the repository root. **Expect another push.** Nothing
listed there changes the schema or the four SQL files above, so you can wire the
dashboard now.
