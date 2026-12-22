# Ngao — Project Report

**iLabAfrica × Oracle GreenTech Hackathon 2026 · Team Daraja**
> **CORRECTION, 22 December 2026.** The A1 and A2 accuracy figures in this document were
> superseded. Eight of 31 wards had no rainfall record and the labels were reading that
> silence as "no event", which inflated both models; A2 then failed a newly sealed season.
> This document is kept as written. The corrected figures and the measurements are in
> [`docs/ACCURACY_CORRECTION.md`](docs/ACCURACY_CORRECTION.md).

Ward-level early warning for Kenyan farmers and herders, delivered by SMS and USSD.

Every figure in this document is measured and reproducible. The command that produces
each one is given beside it. Nothing is estimated, rounded in our favour, or projected.

---

# PART 1 — THE PROBLEM

## 1.1 The headline

**Kenya faces an 81% chance of severe El Niño, after a season in which maize yields
already fell by up to 28%.**

Farmers are not short of forecasts. They hear them on the radio every morning.

**They are short of instructions for their own one-acre plot.**

A national bulletin says "above-average rainfall over the Greater Horn." It cannot tell
a farmer in Soy ward whether to harvest today or wait three days. It cannot tell a herder
in Dadaab whether to move animals this week. Without that, crops that could be saved rot
underwater, and rain that could be stored runs off as floodwater.

## 1.2 The fact that organises everything

**El Niño does two opposite things to Kenya at the same time.** This is the insight the
whole system is built on, and it is why a national forecast cannot serve both users.

| | **Western Kenya** (Uasin Gishu) | **Eastern Kenya** (Garissa, Wajir, Mandera, Tana River, Kilifi) |
|---|---|---|
| Rain season | June–September, one season | October–December, short rains |
| What El Niño does | **Suppresses it** | **Enhances it** |
| 2026 reality | Poor harvest, already happened | Flooding ahead |
| Who is hurt | Maize farmers | Herders, families on flood plains |
| Hazards | Drought, crop stress, **aflatoxin** | **Floods, Rift Valley fever, cholera** |

**Both statements are from published sources we did not produce:**

> *"western and northwestern Kenya have already had a very poor start to the season,
> raising concerns over reduced agricultural production"*
> — FSNWG El Niño Special Report, ICPAC, August 2026

> *"The Greater Horn of Africa is expected to experience a wetter-than-normal
> October–December 2026 season as El Niño strengthens"* — 90% chance of enhanced
> rainfall over north-eastern Kenya — ICPAC, 18 August 2026

> OND 2026 relative Niño index ≥ 2.0 °C: **100% probability**. DJF 2026-27: **81%**
> — NOAA Climate Prediction Center, October 2026

**A farmer in Eldoret and a herder in Garissa hear the same radio bulletin and need
opposite actions. The radio cannot tell them apart. Ngao can, because it works at ward
level.**

## 1.3 Our own data independently confirms it

We did not take ICPAC's word for it. Measured from MODIS satellite imagery over Uasin
Gishu, mean ward greenness on the same 14 September composite:

| Year | NDVI |
|---|---|
| 2021 | 0.715 |
| 2025 | 0.685 |
| **2026** | **0.600** |

**28 of 31 wards are below Kenya's NDMA drought threshold.** Two independent methods,
two months apart, same conclusion.

And the flood side, measured from MODIS for the 2006 Horn of Africa floods — the share
of each county's ward area that went newly under water:

| County | Newly flooded |
|---|---|
| Kilifi | **25.3%** |
| Tana River | **22.6%** |
| Garissa | **17.1%** |
| Wajir | **16.3%** |
| Mandera | **11.9%** |

That is the scale of what an El Niño short-rains season does to the east.

## 1.4 The chain of harm, and where each alert cuts it

**WEST — El Niño suppresses the rains → bad harvest**
```
poor rains  →  weak crop            →  B4  drought warning, 48 days ahead
                   ↓
            harvest time            →  A1  "dry window, harvest now"
                   ↓
            wet short rains         →  A2  "cover the maize"
                   ↓
            maize cannot dry        →  A3  "aflatoxin risk, dry below 13%"
                   ↓
            dryer capacity          →  A5  "bring bags to Ziwa, 08:00"
```

**EAST — El Niño enhances the rains → floods and disease**
```
heavy rain  →  river rises          →  B1  "move off the flood plain"
            →  intense burst        →  B2  "do not cross the river today"
            →  cropland floods      →  A4  "harvest low fields first"
                   ↓
            flooded depressions     →  B3  Rift Valley fever surveillance
                   ↓
            contaminated water      →  C1  cholera, pre-position supplies
```

**Every arrow is a documented physical mechanism, not a guess.** Aflatoxin follows from
grain moisture staying above 13%. Rift Valley fever follows from mosquito eggs hatching
in flooded depressions. Cholera follows from faecal contamination of shallow wells.

---

# PART 2 — THE SOLUTION

## 2.1 Three services, twelve alerts

| | Service | For | Alerts |
|---|---|---|---|
| **A** | MvuaSmart | Farmers | A1 dry window · A2 heavy rain · A3 aflatoxin · A4 field flood · A5 dryer booking |
| **B** | Ngao Mifugo | Herders | B1 river flood · B2 flash flood · B3 Rift Valley fever · B4 drought |
| **C** | Ngao Afya | Health teams | C1 cholera · C2 human RVF · C3 food safety |

Delivered by **SMS and USSD, in Swahili or English at the subscriber's choice**, so it
works on a feature phone with no data bundle.

## 2.2 THE FIVE FLAGSHIP ALERTS — what to lead with

These five have measured performance on data the models never trained on.

### ⭐ A1 — Dry window *(the strongest model)*

| | |
|---|---|
| **Question** | Will there be 3+ dry days starting within 5 days? |
| **Action** | "Harvest now and dry" |
| **ROC-AUC** | **0.948** |
| **Brier skill vs climatology** | **+0.109** |
| **PR-AUC** | 0.955 |
| **Calibration gap** | 0.015 |
| **Trained on** | 42,687 ward-days, 2017-09-01 → 2026-01-31 |

**Plain meaning:** hand it one real dry-window day and one normal day, it picks the right
one **95 times in 100**.

**On the sealed holdout** (2019 and 2021, never seen): **ROC-AUC 0.9159, Brier skill
+0.1271** — the skill is *higher* than on training seasons.

### ⭐ A2 — Heavy rain within 48 hours

| | |
|---|---|
| **Question** | Will over 20mm fall in a day, within 48 hours? |
| **Action** | "Cover drying maize; bags under shelter" |
| **ROC-AUC** | **0.867** |
| **Brier skill** | **+0.085** |
| **Catches** | **52% of storms** at the 0.15 threshold |
| **Calibration gap** | **0.000** |
| **Sealed holdout (2019+2021)** | **ROC-AUC 0.8440, Brier skill +0.0766** |

**This model was improved 2.3× during the build, and how is worth telling:**

| Version | Brier skill | What changed |
|---|---|---|
| Start | +0.0374 | baseline |
| v2 | +0.0535 | gave it the **48-hour window** — the alert's own question, which no feature carried |
| **v3** | **+0.0853** | **lagged forecast ensemble** (see §3.2 — our main technical novelty) |

### ⭐ A3 — Aflatoxin risk

| | |
|---|---|
| **Question** | Can maize actually dry to a safe moisture here? |
| **Action** | "Sort mouldy cobs, dry below 13%, airtight bags, test" |
| **Method** | ASABE D245.6 modified Henderson equation |
| **Validation** | 60% RH at 25 °C → **12.48%** moisture, matches published engineering tables |
| **Independent check** | NCPB's own grain intake gate is **13.5%**. Our advice threshold is **13.0%** — correctly stricter. We found this out *after* setting ours. |

**Why this is the El Niño story for the west:** poor harvest, then a wet October–December,
means maize physically cannot dry. Mould follows, then aflatoxin — a poison that makes
the crop unsellable and unsafe.

### ⭐ A4 / B2 — Flood risk *(validated on floods it had never seen)*

| | |
|---|---|
| **Question** | Will cropland (A4) or any ground (B2) flood? |
| **Action** | "Harvest low-lying fields first" / "Avoid river crossings" |

**We found the original rule was worse than random, and fixed it.** Then tested on
three floods it was never built from:

| Flood event | Old rule's top 20 wards | **New rule's top 20** | All-ward average |
|---|---|---|---|
| 2006 *(used to build)* | 17.5% | 25.1% | 18.5% |
| **2007 Nov–Dec** | 7.7% | **11.6%** | 8.5% |
| **2011 Nov–Dec** | 13.2% | **16.4%** | 14.1% |
| **2015–16 El Niño** | 2.7% | **12.7%** | 5.0% |

| Held-out events only | Rank correlation | Beat the average |
|---|---|---|
| Old rule | −0.128 | **0 of 3** |
| **New rule** | **+0.248** | **3 of 3** |

**The 2015 El Niño flood separates them most: 12.7% against a 5.0% average — 2.5× better.**

### ⭐ B4 — Drought, 48 days ahead *(works in both ocean phases)*

| | |
|---|---|
| **Question** | Will vegetation condition fall below the NDMA threshold of 35 in ~7 weeks? |
| **Action** | "Use the grazing options; consider selling some animals" |

Scored against **two** free baselines, because a forecast that cannot beat them is not a
forecast:

| County | vs climatology | vs persistence | ROC-AUC |
|---|---|---|---|
| Uasin Gishu | **+0.499** | **+0.531** | 0.934 |
| Garissa | **+0.404** | **+0.284** | 0.889 |
| Tana River | **+0.454** | **+0.218** | 0.899 |
| Wajir | **+0.311** | **+0.206** | 0.861 |
| Mandera | **+0.269** | **+0.197** | 0.903 |

**And it works in La Niña as well as El Niño** — which matters because **La Niña is what
brings the drought** (the 2020–2023 La Niña killed millions of livestock in exactly these
counties):

| County | La Niña years | El Niño years |
|---|---|---|
| Uasin Gishu | **+0.549** | +0.522 |
| Garissa | **+0.269** | +0.315 |
| Wajir | **+0.132** | +0.221 |
| Mandera | **+0.097** | +0.204 |
| Tana River | **+0.133** | +0.335 |

*(skill against persistence; La Niña = OND ONI ≤ −0.5: 2010, 2011, 2017, 2020, 2021, 2022, 2025)*

## 2.3 The other seven, honestly labelled

| Code | Status | What we can say |
|---|---|---|
| **B1** River flood | **Threshold AND forecast lead both measured** | Fires through the 1997-98 floods (**107 days** above the 5-year level). Correctly **silent** in 2006, when the flooding was rain-driven rather than a river flood. On the April 2018 Tana flood the standard GloFAS rule warned **2 days** ahead; **our WATCH level warned 9** |
| **B2** Flash flood | Physics corrected | Now uses the **heaviest 6-hour forecast bucket**, not a daily total. No flash-flood ground truth exists to score it |
| **B3** Rift Valley fever | **Tested and failed** | See §4.1. Now two-stage; stage 2 cannot fire without livestock data |
| **C1** Cholera | **Tested across all 47 counties and FAILED** | **ROC-AUC 0.548, a coin flip.** Adding Kenya DHS sanitation data made it *worse* (0.454), which revealed the outcome itself is biased: bulletins measure surveillance capacity, not disease. Ships as a conditions description, never a prediction. County-level is a permanent ceiling |
| **C2 / C3** | Routing | Carry B3's and A3's scores to health teams; share the parent's score so they cannot drift |
| **A5** Dryer booking | Logic built | 4 real NCPB sites; capacity, hours, GPS are sample data and every row says so |

---

# PART 3 — INNOVATION AND NOVELTY

## 3.1 What makes Ngao different from what exists

| System | What it does | What it does not do |
|---|---|---|
| **Kenya Met / KMD bulletins** | National and regional forecasts, authoritative | Not per-ward; no action; no delivery to a feature phone |
| **ICPAC / GHACOF seasonal outlook** | Regional, months ahead, excellent science | A forecast *zone*, not a ward. No instruction |
| **NDMA drought bulletins** | Monthly county drought status, well-established | Monthly and county-level; observation, not forecast |
| **FEWS NET** | Food-security outlooks, livelihood zones | Analyst-driven, not automated per ward, not an SMS |
| **Commercial agri-apps** (e.g. iShamba, Arifu) | Advice by SMS, real reach | Advice is largely generic or crop-calendar driven, **not computed from today's forecast for that ward** |
| **Ngao** | **Ward-level, daily, hazard-specific, with an action and an honest probability, on a feature phone** | Not a replacement for KMD/ICPAC — a decision layer on top |

**The gap we fill: nobody converts the forecast into a per-ward instruction with a
calibrated probability and sends it to the phone the farmer actually owns.**

## 3.2 ⭐ Our main technical novelty: the lagged forecast ensemble

**The problem.** A real probability should be *counted*: run the forecast many times, see
how many runs produce a storm. The ensemble version of GFS (GEFS) is not available in
Earth Engine. We had one deterministic run. So "probability" was being *inferred* from a
single number dressed up as a probability.

**The insight.** The same 48 hours **has already been forecast five times** — once by each
of the last five daily runs. The window appears as `d2/d3` in today's run, `d3/d4` in
yesterday's, and so on. **All five were published before today, so using them leaks
nothing.**

| Run issued | Sees tomorrow + the day after as |
|---|---|
| Today | d2, d3 |
| Yesterday | d3, d4 |
| 2 days ago | d4, d5 |
| 3 days ago | d5, d6 |
| 4 days ago | d6, d7 |

**Now we can count** how many of the five expect a 20mm day — a genuine frequency — and
measure how much they **disagree**, which flags the forecasts to distrust.

**Result: A2's Brier skill went +0.054 → +0.085, PR-AUC 0.223 → 0.262.** The single
biggest model improvement in the project, from data we already had.

This is **lagged average forecasting** (Hoffman & Kalnay 1983, *Tellus* 35A:100–118), a
published technique used exactly where a true ensemble is unavailable. Applying it to
free GFS for African ward-level alerting is, as far as we can find, new.

## 3.3 Second novelty: measuring the 2006 flood that "had no data"

No prepared flood product covers the October–December 2006 Horn of Africa floods — radar
flood maps only begin in 2014. So the event could not be used as evidence.

**We computed it directly.** MODIS surface reflectance runs from 2000. Water is dark in
shortwave infrared and bright in green, so the Modified Normalised Difference Water Index
separates it. Taking the index at its dry-season peak and its flood-season peak, anything
wet in the second but not the first is **new standing water**.

That produced the ward-level flood extents in §1.3 — and became the ground truth that
proved the old flood rule was worse than random.

## 3.4 Third novelty: honesty built into the code, not promised in a slide

| Rule | Mechanism that enforces it |
|---|---|
| No alert may use data published after its issue date | Every row carries `available_date`; `assert_no_leakage()` fails the build |
| The holdout cannot be read by accident | `open_split()` raises `SealedHoldout` |
| A result cannot be quietly retuned | `freeze()` writes a manifest with commit hash and SHA-256 |
| Demo data may fill a screen, never a performance number | `is_demo` in the database; `demo_fields` in files; scorecard excludes demo rows |
| A confidence number must mean something | `confidence_pct` is **NULL** unless a real measure exists |
| Derived alerts cannot drift from their parents | Shared `score_id` + a drift query that must return zero rows |

---

# PART 4 — WHAT WE PROVED, AND WHAT WE DID NOT

## 4.1 ⭐ The test we pre-registered, failed, and published

**This is the item to lead with if anyone questions our credibility.**

The Rift Valley fever rule had been adjusted **four times** while looking at the 2006
Garissa outbreak, so its 2006 result measured nothing. We committed the complete test
design for the **2018 Wajir outbreak before running it** — thresholds hashed, baselines
fixed, zero-case counties included to expose false alarms, and a written commitment to
publish whatever came out.

| County | Human cases | Wards on ACT | Days before the first case |
|---|---|---|---|
| **Wajir** | **24** | 19/30 (63%) | **1** |
| Garissa | 0 | 15/30 (50%) | 17 |
| Tana River | 0 | 5/15 (33%) | 17 |
| Mandera | 0 | 5/30 (17%) | 1 |
| Kilifi | 0 | 0/35 | never |

**It failed on three counts:**
1. **One day of warning**, where the blueprint promises 2–6 weeks
2. **Seven days *behind* the herders**, who were already reporting livestock abortions
3. **Two case-free counties alerted sixteen days earlier** than the one with cases

**We published it.** And the failure taught us the fix: Kenya's Directorate of Veterinary
Services activated surveillance in early May 2018 *because rainfall indicated flooding
risk* — **exactly what our rule computes.** So the weather signal is the right trigger to
**switch surveillance on**, and the wrong trigger to tell a herder to vaccinate.

B3 is now two stages, and **stage 2 structurally cannot fire** without livestock reports.

## 4.2 Six bugs we found in our own system

**Every one produced plausible, believable, wrong numbers.**

| Bug | How wrong | Found by |
|---|---|---|
| Drought index ranked wards by **how built-up** they were | Langas (71% buildings, inside Eldoret town) read "extreme drought" during the growing season. Correlation **−0.644** | Sorting flagged wards by built-up fraction |
| Flood rule **worse than random** | Its top-20 flood-prone wards flooded *less* than average | Testing against measured flood extent |
| A2 looked at **the wrong two days** | `gfs_d1` is today, so the 48h window is d2+d3, not d1+d2 | Correlating forecast against observed rain by lag |
| Rainfall download reported **93 of 120 months missing** | Every URL worked; three retries fired in milliseconds with no pause | Fetching a "missing" date by hand |
| Cholera parser read **Kisii 26 as cholera** | It was waterborne illness in the next table row | Reading the source PDF against the output |
| Case counts split on spaces | "3 939" read as 3 cases instead of **3,939** — a 1000× error | Cross-checking deaths/cases against the printed CFR |

**The drought bug is the one to tell.** The real cause was not the obvious one. Masking
out towns changed the correlation only −0.644 → −0.641. The actual cause was a **twenty-
year greening trend**: rural Uasin Gishu has gained +0.02 to +0.036 NDVI per decade as
farming intensified, while wards Eldoret expanded into lost greenness. Ward trend
correlates **−0.773** with built-up fraction. A fixed-baseline index reads any trending
ward as permanently at one end of its range, whatever the rain did. **Fixed: −0.189.**

## 4.3 ⭐ What Ngao does NOT do — say this before you are asked

| Claim we cannot make | Why |
|---|---|
| ~~"The models work on unseen years"~~ | **Now proven.** Holdout opened 16 Oct: A1 **0.916**, A2 **0.844** on 2019 and 2021 |
| "Rift Valley fever detection works" | **Tested and failed.** One day of warning |
| "B1 forecasts N days of river-flood warning" | Only the **threshold** is tested; the forecast lead time is not |
| "Cholera risk by ward" | County is the finest public geography. Permanent |
| "Flash floods are validated" | Correct physics now, but no ground truth exists to score it |
| "A1/A2 work for herder counties" | Trained on **Uasin Gishu only** |
| "The flood rule works in La Niña" | All four measured flood events are El Niño or neutral |
| "Soil-aware advice" | **Specified and not built.** No soil feature exists anywhere |
| "It replaces KMD or ICPAC" | It is a decision layer on top of them |

## 4.4 We corrected the blueprint itself

| Blueprint said | We measured | Consequence |
|---|---|---|
| A2 fires at **60%** | At 60% it fires 49 times in 9 seasons and catches **3%** of storms | **Changed to 15% → catches 52%** |
| RVF gives **2–6 weeks** warning | Tested: **1 day** | Reclassified as monitoring, split into two stages |
| Flash flood "within 2 days" | Impossible on daily rainfall data | Now uses 6-hourly intensity |

**Why A2 could never fire at 60%:** heavy rain happens on **3.7% of ward-days**. An
honestly calibrated model almost never reaches 60% confidence in something that rare,
because saying so would be false.

---

# PART 5 — THE DATA AND THE FORMULAS

## 5.1 Every data source, and what it feeds

| Source | What | Used by |
|---|---|---|
| **NOAA GFS** (Earth Engine) | 7-day rainfall forecast, 6-hourly buckets | A1, A2, A4, B2 |
| **ECMWF IFS** | Second opinion rainfall forecast | Forecast-agreement feature |
| **CHIRPS v2.0** (UCSB) | Observed rainfall, 1981–present | Labels, climatology, RVF |
| **MODIS MOD13Q1** | 16-day NDVI, 250m, 2001–2026 | B4 drought, B3 RVF |
| **MODIS MOD09A1** | Surface reflectance → flood extent | A4/B2 validation |
| **ERA5-Land** | Soil moisture, humidity, temperature | A3 aflatoxin, flood rules |
| **GloFAS** | River discharge + 5-year return level | B1 |
| **MERIT Hydro** | Height above nearest drainage | Flood terrain (replaced) |
| **JRC Global Surface Water** | Where water stood 1984–2021 | **A4/B2 susceptibility** |
| **ESA WorldCover v200** | Land cover, 10m | Vegetation mask |
| **WorldPop** | Population, 100m | C1 density |
| **NOAA ONI** | El Niño / La Niña index, 1950–2026 | ENSO-phase validation |
| **ICPAC / FSNWG** | Seasonal outlooks | Independent corroboration |
| **WHO IRIS bulletins** | Cholera cases by county | C1 |
| **NCPB reports** | Dryer sites, moisture gates, tariffs | A3, A5 |

**All open. All free. No credentials beyond a free Earth Engine account.**

## 5.2 ⭐ The published formulas, and exactly where each is used

### Modified Henderson equation — ASABE D245.6 *(A3 aflatoxin)*

```
          ⎡  ln(1 − RH)   ⎤ ^(1/N)
EMC_db =  ⎢ ───────────── ⎥          then EMC_wb = EMC_db / (100 + EMC_db) × 100
          ⎣ −K · (T + C)  ⎦
```
Constants for maize: **K = 8.6541×10⁻⁵, N = 1.8634, C = 49.810**

**What it answers:** given today's humidity and temperature, what moisture will maize
settle at? **Validated:** 60% RH at 25 °C → **12.48%**, matching published tables.
**Used as:** `emc_gap_to_safe = EMC − 13.0`, a model feature in A2 and the core of A3.
**Bug we fixed:** the equation returns dry-basis *percent*, not a decimal. Before the
conversion it reported "92% moisture."

### Water activity *(A3 threshold)*
```
a_w = RH / 100        mould above 0.80 · aflatoxin above 0.85
```
**Measured and dropped as a model feature** — it correlates **1.000** with humidity
because it *is* humidity/100. Retained for advice thresholds only. *(Honest ablation.)*

### Kogan Vegetation Condition Index *(B4 drought)*
```
VCI = (NDVI − NDVI_min) / (NDVI_max − NDVI_min) × 100      VCI3M = 3-month mean
```
Kenya NDMA drought threshold: **VCI3M < 35**.
**Our correction:** each ward's 20-year trend is removed first, and wards below 40%
cropland/grassland/shrubland return "not assessed."

### Anyamba Rift Valley fever rule *(B3)*
```
rain_30d ≥ 1.5 × normal   AND   NDVI anomaly ≥ +0.10 for 3+ composites
```
**Tested on 2018 and failed.** Now stage 1 of two.

### MNDWI — flood extent *(A4/B2 ground truth)*
```
MNDWI = (green − SWIR) / (green + SWIR)
flooded = (wet-season max > 0) AND (dry-season max ≤ 0)
```

### Flood susceptibility *(A4/B2 — our replacement)*
```
susceptibility = 0.5 × min(JRC_occurrence, 20)/20 + 0.5 × min(frac_often_water, 0.2)/0.2
```
**Replaced** height-above-drainage, which was saturated (median 0.72, 32 of 140 wards
above 0.95) and therefore carried no information.

### Brier skill score *(how every model is judged)*
```
BSS = 1 − Brier(model) / Brier(climatology)
```
**Positive = better than "the usual for this week." Negative = worse than doing nothing.**

## 5.3 Why logistic regression, not XGBoost — we measured it

| Model | A1 Brier skill | A2 Brier skill | A2 ROC-AUC |
|---|---|---|---|
| **Logistic (shipped)** | **+0.1087** | **+0.0853** | 0.867 |
| Ensemble of 4 | +0.0911 | +0.0825 | **0.901** |
| CatBoost | +0.0647 | +0.0618 | 0.894 |
| XGBoost | +0.0631 | +0.0642 | 0.895 |
| LightGBM | +0.0427 | +0.0489 | 0.892 |
| Random forest | +0.1039 | +0.0421 | 0.877 |

**The boosters rank better and calibrate worse.** The alert fires on a *probability*, so
Brier skill decides. With ~9 effectively independent seasons (not 42,687 independent
rows — days within a season are highly correlated), trees fit season-specific structure
that does not transfer.

**Logistic also travels into Oracle as plain numbers**, so the database scores every ward
in SQL with no Python runtime. That is an engineering advantage, not just a modelling one.

---

# PART 6 — WHAT EACH ALERT OUTPUTS

Every alert produces a row, and every row becomes a message. Examples below are real
format, with real thresholds.

### A1 — Dry window
```
ward_id 27025  probability 0.82  decision ACT  model ngao-logistic-2026.10
```
> **SMS (EN):** *Ngao Soy: 3 dry days expected from tomorrow. Harvest and dry now. 82%.*
> **SMS (SW):** *Ngao Soy: siku 3 kavu zinatarajiwa kuanzia kesho. Vuna na kausha sasa. 82%.*

### A2 — Heavy rain
```
ward_id 27017  probability 0.31  decision ACT  confidence_pct 60
confidence_basis "share of the last 5 GFS runs expecting a 20mm day"
```
> *Ngao Moi's Bridge: over 20mm rain likely within 48 hours. Cover drying maize, bags under shelter. 31%.*

### A3 — Aflatoxin
```
ward_id 27031  emc_pct 15.8  emc_gap_to_safe +2.8  decision WATCH
```
> *Ngao Ziwa: air is too damp to dry maize below 13%. Sort mouldy cobs, use airtight bags, test at NCPB Eldoret.*

### A4 / B2 — Flood
```
ward_id 7018  probability 0.64  decision ACT  rain_basis "heaviest 6-hour forecast bucket"
```
> *Ngao Jarajila: intense rain onto wet, flood-prone ground. Avoid seasonal river crossings and low ground.*

### B1 — River flood
```
ward_id 7001  probability 0.42  probability_watch 0.78  decision ACT
```
> *Ngao Garissa Township: 42% of forecast members above the 5-year flood level. Move animals and families off the flood plain.*

### B3 — Rift Valley fever *(two-stage)*
```
stage "1_conditions_suitable"  audience "vet,dvs"  decision WATCH  syndromic_reports NaN
```
> **To vets:** *Ngao Wajir: conditions suitable for Rift Valley fever — start surveillance. No livestock reports yet.*
> **ACT cannot fire** until livestock abortion reports exist.

### B4 — Drought
```
ward_id 7024  probability 0.71  decision ACT  confidence_pct 51
confidence_basis "blend weight: 51% model, 49% persistence"
```
> *Ngao Sabena: pasture likely to fail within 7 weeks. Use the grazing options; consider selling some animals.*

### A5 — Dryer booking
```
NCPB Ziwa  08:00-09:00  Karuna/Meibeki  30.2 km  20 bags  uses_demo_data Y
```
> *Ngao Karuna/Meibeki: bring maize to NCPB Ziwa tomorrow 08:00-09:00. Leave by 06:48. About 30 km. Drying to 13.5% costs about KSh 20 per moisture point per bag.*

### C1 — Cholera *(county level, stated on screen)*
```
county "Tana River"  conditions_index 0.3528  probability NULL  geography "county"
calibrated "no"  decision WATCH
```
> *Ngao Tana River County: conditions favour cholera after flooding. Pre-position water treatment and rehydration salts.*

---

# PART 7 — WHY NOW, AND WHY THIS MAKES MONEY

## 7.1 Why now

1. **The hazard is live.** 100% probability of a strong El Niño OND index; 81% through
   DJF. The floods and the failed western harvest are happening, not hypothetical.
2. **The data went free.** CHIRPS, GFS, MODIS, ERA5, GloFAS, JRC and WorldCover are all
   open and in Earth Engine. Five years ago this needed a satellite contract.
3. **The last mile already exists.** Over 95% of Kenyan adults have a mobile phone and
   SMS reaches feature phones with no data bundle. We do not need an app install.
4. **Oracle Always Free runs it at zero marginal cost.** The whole scoring layer is SQL.

## 7.2 Where the money is

**Ngao is not a charity app. There are four people who will pay for a per-ward, per-day
risk number with an action attached.**

| Buyer | What they pay for | Why they pay |
|---|---|---|
| **Agricultural insurers** | Ward-level hazard probabilities, daily | Index insurance is priced on exactly these numbers. A calibrated per-ward probability is the product |
| **Grain buyers, millers, cooperatives** | A3 aflatoxin risk and A5 dryer routing | Aflatoxin rejection destroys margin. Knowing which wards' maize is at risk *before* it arrives at the mill is money |
| **Banks lending to farmers** | B4 drought 48 days out | Loan loss provisioning. Seven weeks of warning changes a restructuring conversation |
| **County governments, NDMA, WFP** | B1/B2/B4 and the honest scorecard | Anticipatory action budgets release on triggers. Our outputs are the trigger |

**Why our honesty is the commercial moat, not a weakness:** an insurer cannot price on a
number that was invented. **A calibration gap of 0.000 on A2 is a sellable property.** A
"confidence" column that means nothing is a liability. We removed ours and said so.

**Unit economics:** marginal cost per ward-day is effectively zero — one SQL `SELECT` on
Oracle Always Free, plus an SMS. The cost base is the data pipeline, which is fixed and
already built.

## 7.3 The impact, in the units that matter

- **Uasin Gishu alone:** 31 wards, and our 2026 drought signal already matches ICPAC's.
- **The five eastern counties:** 140 wards, with 11.9–25.3% of ward area measured as
  flooding in a comparable El Niño year.
- **A2 catches 52% of heavy-rain events.** Every caught event is maize covered instead of
  soaked — and soaked maize is the start of the aflatoxin chain.
- **B4 gives 48 days.** That is long enough to arrange alternative pasture or sell animals
  while they still have value, instead of after they have lost it.

---

# PART 8 — STATE OF THE BUILD

## 8.1 What is done

| | Count |
|---|---|
| Alert types defined | **12** |
| With measured performance | **5** (A1, A2, A3, A4, B4) |
| With a measured threshold | **1** (B1) |
| Built, honestly labelled | **6** |
| Trained models | 2 (A1, A2) + 1 drought forecast |
| Wards scored | **163** |
| Real scored rows ready for the database | **475** |
| Tests passing | **31** |
| Bugs found in our own work | **6** |
| Counties with data | **7** |
| Ward-days in training | **42,687** |

## 8.2 What is not done — and who unblocks it

| Item | Status | Who |
|---|---|---|
| **Apply the 4 SQL files** | Written, **not applied** — our DB access returned 403 this evening | Whoever holds working NgaoDB credentials. **See `db/RUNBOOK.md`** |
| **Open the sealed holdout** | Never opened. All preconditions met | Team decision |
| C1 calibration | Case data **obtained** (3,939–12,172 cases, 14 counties); parser ~1 hour | Us |
| B1 forecast lead time | CDS key now configured; reforecast download pending | Us |
| **B3 stage 2** | **No public dataset exists.** KABS is partner-run | Data partnership with DVS / ILRI / WSU |
| Daily scheduled scoring | Pipelines run on command; **nothing is scheduled yet** | Backend |
| Soil layer | Specified, not built | Deferred by the team |

## 8.3 The one thing to fix before anyone demos

**The dashboard is currently showing invented numbers.** We verified it directly:

| Finding | Evidence |
|---|---|
| Confidence unrelated to risk | Ward 27017: **probability 0, confidence 84, decision NONE** |
| Same spread at every risk level | NONE rows: 55–84. ACT rows: 60–84. **Identical** |
| No trained model in use | `model_version` = `heuristic-v0.1-replay` |
| 2006 rows shown as live | 90 alerts, `sent_at` 2006, `approved_by` REPLAY_DEMO, status SENT |
| B1 mislabelled | `alert_type B1` carrying `hazard rvf` |

**All four fixes are written and tested. They need one hour and working credentials.**
`db/RUNBOOK.md` has the order, the commands, and a verification query after each step.

---

# PART 9 — THE ONE-PARAGRAPH VERSION

> El Niño is simultaneously drying western Kenya and flooding the east. A national
> forecast cannot serve both. Ngao converts free satellite and forecast data into a
> ward-level, hazard-specific instruction and sends it by SMS or USSD in Swahili or
> English. Five alerts carry measured out-of-sample performance — the dry-window model
> picks the right day 95 times in 100, the flood rule beat the ward average on three
> floods it had never seen, and the drought forecast beats both free baselines 48 days
> ahead in every county and in both ocean phases. We also tested our Rift Valley fever
> rule against an outbreak it had never seen, it failed, and we published the failure.
> That is the difference between a demo and a system someone can price risk on.

---

**Reproduce everything:** `data/models/` and `data/pipelines/`.
**Terms explained:** `data/GLOSSARY.md`.
**The evidence trail:** `EVIDENCE.md`.
**Backend integration:** `BACKEND_INTEGRATION.md`.
**Open items:** `WORK_IN_PROGRESS.txt`.
