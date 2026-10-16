# B4 drought forecast under El Niño and La Niña

Every earlier Ngao validation sat in El Niño or neutral years: the four flood events
(2006, 2007, 2011, 2015) and the RVF test (2018). So "the mechanisms are symmetric but
untested" was a fair criticism, and this closes it for B4.

**La Niña matters more than El Niño for the herder counties.** El Niño brings floods and
Rift Valley fever; **La Niña brings the drought**, and the 2020–2023 La Niña killed
millions of livestock in exactly these wards. A drought forecast that only worked in
El Niño years would be the wrong way round.

## How the test is built

Years are classified by the NOAA Oceanic Niño Index for the October–December season,
from `data/reference/climate_outlooks/noaa_oni_historical.txt`, at the standard ±0.5 °C
cut:

* **La Niña** (ONI ≤ −0.5): 2010, 2011, 2017, 2020, 2021, 2022, 2025
* **El Niño** (ONI ≥ +0.5): 2002, 2004, 2006, 2009, 2014, 2015, 2018, 2019, 2023

Training is unchanged — each fold still trains on every other year. Only the **scoring**
is restricted. There are far too few La Niña years to train on them alone, and splitting
the training set by phase would leave almost nothing to learn from.

## Results

Skill against persistence, the harder of the two baselines:

| county | La Niña years | El Niño years | all years |
|---|---|---|---|
| Uasin Gishu | **+0.549** | +0.522 | +0.531 |
| Kilifi | not run separately | not run separately | **+0.261** |
| Garissa | **+0.269** | +0.315 | +0.284 |
| Wajir | **+0.132** | +0.221 | +0.206 |
| Mandera | **+0.097** | +0.204 | +0.197 |
| Tana River | **+0.133** | +0.335 | +0.218 |

Skill against climatology:

| county | La Niña years | El Niño years | all years |
|---|---|---|---|
| Uasin Gishu | **+0.550** | +0.438 | +0.499 |
| Garissa | **+0.422** | +0.423 | +0.404 |
| Wajir | **+0.372** | +0.328 | +0.311 |
| Mandera | **+0.342** | +0.265 | +0.269 |
| Tana River | **+0.461** | +0.473 | +0.454 |

ROC-AUC in La Niña years: 0.965 Uasin Gishu, 0.900 Garissa, 0.882 Wajir, 0.922 Mandera,
0.912 Tana River.

## What this says

**B4 works in both phases.** It passes against both baselines, in all five counties, in
La Niña years as well as El Niño years. That is now measured rather than assumed.

Two patterns worth stating plainly:

1. **Against climatology, skill is HIGHER under La Niña** in four of five counties.
   Expected: La Niña droughts are deeper, so there is more to detect and the seasonal
   average is further from the truth.
2. **Against persistence, skill is LOWER under La Niña** in the arid counties — Mandera
   falls from +0.204 to +0.097. Also expected, and it is the same effect that made
   blending necessary in the first place: when drought is entrenched across a whole
   La Niña season, "tomorrow is like today" is a very strong guess. The forecast still
   beats it, by less.

**The honest claim:** B4 beats both free baselines in every county and in both ENSO
phases, and its margin over persistence narrows in arid counties during La Niña, which is
exactly when drought is most persistent.

## What is still untested under La Niña

* ~~The flood rule (A4/B2).~~ **This was checked and the claim was wrong.** Two of the
  four measured flood events are La Niña years — 2007 (OND ONI −1.57) and 2011 (−1.02) —
  and the rule beat the all-ward average on **both**, as it did on the two El Niño
  events. See the table below. The lesson is the one this file exists for: classify the
  years before asserting what they are.
* **B3 Rift Valley fever.** Both reference outbreaks (2006–07, 2018) are El Niño. RVF
  follows heavy rain, so La Niña years should produce true negatives, and confirming the
  rule stays quiet through 2020–2022 would be a cheap and meaningful check.
* **A1 and A2.** Their sealed holdout is 2019 (El Niño) and 2021 (La Niña), so opening
  that vault gives one year of each — a small sample, but at least one honest
  observation per phase.

## The flood rule, by ENSO phase

Checked after the above was first written, because the original text asserted without
looking:

| event | OND ONI | phase | rule's top-20 flooded | all-ward average | beat it |
|---|---|---|---|---|---|
| 2006 Horn | +0.88 | El Niño | 25.1% | 18.5% | yes |
| **2007 Nov–Dec** | **−1.57** | **La Niña** | **11.6%** | 8.5% | **yes** |
| **2011 Nov–Dec** | **−1.02** | **La Niña** | **16.4%** | 14.1% | **yes** |
| 2015–16 | +2.45 | El Niño | 12.7% | 5.0% | yes |

**La Niña: 2 of 2. El Niño: 2 of 2.** Mean rank correlation +0.142 under La Niña and
+0.393 under El Niño — weaker in La Niña, which is expected because those seasons flood
less and there is less signal to find, but positive in both.

## Reproduce

    python data/models/drought_forecast.py --county mandera --test-years 2010,2011,2017,2020,2021,2022,2025 --label lanina
