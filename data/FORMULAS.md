# Ngao — every formula, its expression, and where it is used

**Status labels are checked against the live database, not against memory.** Six entries
> **CORRECTION, 22 December 2026.** The A1 and A2 accuracy figures in this document were
> superseded. Eight of 31 wards had no rainfall record and the labels were reading that
> silence as "no event", which inflated both models; A2 then failed a newly sealed season.
> This document is kept as written. The corrected figures and the measurements are in
> [`docs/ACCURACY_CORRECTION.md`](docs/ACCURACY_CORRECTION.md).

here read NOT BUILT until 18 October 2026 and were by then producing rows; they are
corrected below. Anything still marked NOT BUILT genuinely is not.

Three categories run through this document, and the difference matters more than any
single formula:

| | What it means |
|---|---|
| **Fitted** | coefficients came out of a regression on data. A1, A2, B4 only. |
| **Published** | the threshold is somebody else's, cited. Most of the rules. |
| **Ours** | we chose the number. Said so explicitly wherever it appears. |

Counts as of 18 October 2026: **160** B4 rows, **160** B4_OBS, **171** C1, **102**
grazing options, **24** dryer slots.

**One formula remains unbuilt and will stay that way until somebody cuts grass:**
forage biomass (6.6) needs clipped-quadrat ground truth to turn NDVI into
kilograms per hectare, and no code substitutes for that measurement.

**Why some of these became trained models and most did not** is answered in
[`docs/WHY_THESE_MODELS.md`](../docs/WHY_THESE_MODELS.md), with the label counts,
the two separate reasons, and a comparison against the team's seasonal model.

## 1. Rainfall and dryness

### 1.1 Dry day and dry window — **IN USE**

```
dry_day      = ward-average rainfall < 2 mm
dry_window   = 3 or more consecutive dry days, starting within the next 5 days
```

Source: ETCCDI consecutive-dry-days index. The 2 mm ward-average cut-off is our own
choice, because averaging over a whole ward smooths out light showers; ETCCDI uses 1 mm
at a single point.

**What it is for:** this *is* the A1 alert. "Three dry days from Thursday" means exactly
this.

**Used in:** `models/features.py` → `dry_window_label()`, constants `DRY_DAY_MM = 2.0`,
`DRY_RUN_DAYS = 3`, `DRY_HORIZON = 5`. It produces the `y_dry_window` label that the A1
model is trained to predict.

### 1.2 Heavy rain day — **IN USE**

```
heavy_rain = any day in the next 48 hours with rainfall > 20 mm
```

Source: ETCCDI R20mm index.

**What it is for:** the A2 alert, "cover your drying maize".

**Used in:** `models/features.py` → `heavy_rain_label()`, constants `HEAVY_MM = 20.0`,
`HEAVY_HORIZON = 2`. Produces the `y_heavy_rain` label.

### 1.3 Standardized Precipitation Index — **TESTED, DROPPED**

```
1. Fit a gamma distribution to the ward's history of 30-day rainfall totals
2. SPI = inverse normal CDF of that fitted distribution at this period's total
```

Source: McKee, Doesken and Kleist 1993; WMO-No. 1090.

**What it is for:** says whether this is a wet year or a dry year overall, as a score
where 0 is normal, −1.5 is dry and +1.5 is wet. Rolling rainfall alone cannot say which
kind of year it is.

**Measured result:** lowered skill for both models (A1 +0.241 → +0.234, A2 +0.009 →
−0.002). Dropped from the feature set. The code stays for drought work (B4), where the
index is the standard measure.

**Used in:** `models/features.py` → `spi()`. Not in `EXTRA_FEATURES`.

### 1.4 Climatology, "normal for this week" — **IN USE**

```
clim_dry_window(ward, week) = share of past years, in this ward and this week,
                              where a dry window occurred
clim_heavy_rain(ward, week) = same, for heavy rain
```

**What it is for:** two jobs. It is a model input, and it is the **baseline every alert
must beat**. A forecast that cannot beat the calendar is not worth sending.

Computed from training years only, so it carries no information about a test season.

**Used in:** `models/features.py` → `climatology()`; as the comparison in
`models/evaluate.py` → `skill_block()` and `train.py`.

---

## 2. Grain drying and storage

### 2.1 Equilibrium moisture content — **IN USE, and it earned its place**

```
EMC_dry_basis(%) = [ ln(1 − rh) / ( −K · (T + C) ) ] ^ (1/N)

   K = 8.6541e-5,  N = 1.8634,  C = 49.810      (yellow dent maize)
   rh as a fraction, T in degrees Celsius

EMC_wet_basis(%) = EMC_dry_basis / (100 + EMC_dry_basis) × 100

emc_gap_to_safe  = 13.0 − EMC_wet_basis
```

Source: modified Henderson equation, ASABE Standard D245.6.

**What it is for:** maize left in the open gains or loses water until it settles at a
level set by the air's temperature and humidity. This gives that level. It turns a
weather forecast into a *drying* forecast: three dry days in cool, humid air may not dry
maize at all, while two warm dry days will.

Wet basis is water as a share of total weight, which is what grain standards and NCPB
dryers quote. Dry basis is water as a share of dry matter. They are different numbers for
the same grain, and confusing them is a real bug this code hit once.

Checked against published maize tables: 60% humidity at 25 °C gives 12.5% moisture
(safe); 70% gives 14.2% (too wet). Both match.

**Measured result: more than doubled A2's skill, +0.009 → +0.020.** Kept for A2.
Slightly lowered A1, so not used there.

**Used in:** `models/features.py` → `equilibrium_moisture_pct()`, columns `emc_pct` and
`emc_gap_to_safe`; `train.py` → `EXTRA_FEATURES["A2"]`.

### 2.2 Weight after drying — **BUILT** (`features.weight_after_drying`)

```
final_weight = start_weight × (100 − start_moisture) ÷ (100 − target_moisture)
```

Source: Purdue Extension NCH-61.

**Example:** a 90 kg bag at 20% moisture becomes 82.8 kg at 13%, so 7.2 kg of water comes
out.

**What it is for:** the drying fee a farmer pays, and sizing a dryer run, which is
quoted in tonnes of WET intake.

**What it must never be used for:** a tonnes-saved headline. The water was never
maize. Counting removed water as grain saved inflates the number by exactly the
thing that was taken out.

### 2.3 Drying fee — **IN USE** (NCPB 20 KES per moisture point per bag)

```
fee = moisture_points_removed × about KES 30 per 90 kg bag
```

Source: NCPB rate, reported by Business Daily. 20% → 13% is 7 points, about KES 210.

**What it is for:** the booking SMS quotes the expected cost.

### 2.4 Dryer capacity — **IN USE, DEMO FIGURES** (A5 routing)

```
bags_per_day = tonnes_per_hour × hours_per_day ÷ 0.09 tonnes per bag
```

**What it is for:** fitting collection points to a dryer's daily capacity.

### 2.5 Maize grade limits — **ADVICE ONLY**

```
moisture ≤ 13.5%;  total aflatoxins ≤ 10 µg/kg;  aflatoxin B1 ≤ 5 µg/kg
```

Source: East African Standard EAS 2. Ngao advises drying to **13%**, a margin below the
legal limit, following KALRO.

**Used in:** `models/features.py` → `SAFE_STORAGE_PCT = 13.0`.

---

## 3. Aflatoxin

### 3.1 Water activity thresholds — **ADVICE ONLY** (measured as useless to the model)

```
water_activity ≈ relative_humidity / 100   (grain in equilibrium with its air)

   ≥ 0.80  the mould Aspergillus flavus can grow
   ≥ 0.85  it starts producing aflatoxin
   fastest growth at 30–35 °C
```

Source: Toxins 2020, 12(12):768, Table 1.

**What it is for:** the published physics of when the poison forms, replacing a guessed
humidity cut-off.

**Measured result: no help as a model input, and the reason is instructive.** Water
activity correlates **1.000** with humidity, because it *is* humidity divided by 100. A
model that already has humidity gains nothing. Kept for the A3 risk class and for advice,
where the thresholds are meaningful to a person.

**Used in:** `models/features.py` → `water_activity()`, `AW_MOULD_GROWTH = 0.80`,
`AW_TOXIN = 0.85`; `models/rules.py` → `aflatoxin_risk()`.

### 3.2 Aflatoxin risk class — **IN USE**

```
risk = 0.45 × damp + 0.25 × warm + 0.30 × wet_grain

   damp      = (humidity − 60) / (85 − 60), clipped to 0–1
   warm      = (temperature − 25) / (37 − 25), clipped to 0–1
   wet_grain = 0.6 × (rain last 3 days / 20 mm) + 0.4 × (rain next 2 days / 20 mm)
```

Weights are **our choice**, to be tuned when Kenyan laboratory samples arrive.

**What it is for:** the A3 and C3 alerts. It outputs a **risk class, never a
contamination level**: no published model predicts micrograms per kilogram from weather
alone, and claiming one would be dishonest.

**Used in:** `models/rules.py` → `aflatoxin_risk()`.

---

## 4. Floods

### 4.1 Height above nearest drainage — **IN USE**

```
flood_prone = share of ward where height above nearest drainage < 5 m
```

Source: Nobre et al. 2011; the terrain layer is MERIT Hydro (Yamazaki et al. 2019). The
5 m cut-off is **our choice**.

**What it is for:** low ground floods first and holds water. Feeds field flooding (A4),
flash flooding (B2) and the Rift Valley fever habitat score (B3).

Measured for real: Garissa averages 2.5 m above drainage with 87% of its land below 5 m;
Mandera averages 8.5 m with 60%.

**Used in:** `pipelines/04_ee_export.py` → `static_image()`, columns `hand_m` and
`frac_hand_lt5m`; `models/rules.py` → `flood_risk()` and `habitat_amplifier()`.

### 4.2 Flood risk score — **IN USE**

```
risk = 0.50 × (rain forecast next 3 days / 80 mm)
     + 0.25 × (topsoil moisture / 0.45)
     + 0.25 × share of ward below 5 m above drainage

A4 (cropland) multiplies by (0.5 + 0.5 × cropland share); B2 (all land) does not.
```

Weights are **our choice**, to be replaced by a trained model once radar flood maps
provide labels.

**Used in:** `models/rules.py` → `flood_risk()`.

### 4.3 GloFAS river flood rule — **IN USE**

```
alert when more than 30% of the forecast ensemble members
exceed the 5-year return level
```

Source: GloFAS's own reporting-point rule. An ensemble is the same forecast run many
times from slightly different starting conditions; the share exceeding a threshold is
read as a probability. The 5-year return level is the river flow reached on average once
every five years.

**What it is for:** the B1 alert on the Tana at Garissa.

**Used in:** `models/rules.py` → `river_flood_risk()`, `GLOFAS_MEMBER_SHARE = 0.30`. Tana
reanalysis 1984–2007 is downloaded; note the usable record starts 1997, so the 5-year
level rests on about 9 years and should be labelled as approximate.

### 4.4 Observed flood extent — **IN USE** (this one replaced an "impossible")

```
MNDWI       = (green − shortwave infrared) / (green + shortwave infrared)
flooded     = MNDWI > 0 in the flood season AND MNDWI ≤ 0 in the dry season
```

MODIS bands: green = `sur_refl_b04`, shortwave infrared = `sur_refl_b06`.

**What it is for:** where water actually stood, rather than where it could have stood.
Radar flood maps only begin in 2014 and no prepared product covers the Oct–Dec 2006 Horn
of Africa floods, so this computes it directly from MODIS reflectance, which runs from
2000. Water is dark in shortwave infrared and relatively bright in green, so the index is
positive over water.

Measured for 2006: Tana River 22.6% of ward area newly flooded, Garissa 17.1%, Wajir
16.3%, Mandera 11.9%.

**Used in:** `pipelines/04_ee_export.py` → `flood_extent()`; `models/rules.py` →
`habitat_amplifier()`.

### 4.5 Global Flood Database mapped event labels — **DOWNLOADED FOR REVIEW**

The Earth Engine collection `GLOBAL_FLOOD_DB/MODIS_EVENTS/V1` contains mapped MODIS
flood events at approximately 250 m resolution. For each Kenya-attributed event whose
mapped footprint intersects the selected project wards, the export records the event
catalog metadata and each ward's mean `flooded` share after masking permanent water,
along with the product's `clear_perc` and `clear_views` quality bands.

The catalog is an inventory of events that were mapped, not a complete record of all
floods. An event absent from the catalog, an unmapped ward, or a ward with no valid
pixels is **not** a verified non-flood. The maps also do not supply the pre-event
rainfall, soil-wetness, river-level, or forecast-issue-time features needed to train a
forward-looking model. Treat these outputs as historical labels to inspect and align
with predictors, not as a ready-made supervised training table.

The current six-county extraction found 32 event maps whose catalog country-code list
includes Kenya and whose mapped footprints intersect the project ward geometries
(2002–2018). Some mapped positives come from events attributed in the catalog to a
neighboring country. Thirteen maps had at least one ward with mapped flood share of 1%
or more (31 ward-event samples at that descriptive cutoff). Positives are sparse and
geographically uneven: Wajir has no positive sample at this cutoff; a mapped zero is
not a reliable negative label. This evidence is not sufficient to fit or validate a
dependable ward-level flood probability model.

**Export:** `pipelines/05_gfd_flood_labels.py` writes
`raw_exports/flood_labels/gfd_kenya_event_catalog.csv` and
`raw_exports/flood_labels/gfd_kenya_ward_event_labels.csv`.

---

## 5. Rift Valley fever

### 5.1 The outbreak rule — **IN USE**

```
rain_signal = 30-day rainfall ≥ 1.5 × the ward's 1981–2005 normal for that month
veg_signal  = vegetation anomaly ≥ +0.10 for 3 consecutive 16-day composites

weather     = 0.55 × veg_signal × veg_strength + 0.45 × rain_signal × rain_strength
risk        = weather × habitat
```

Source: Anyamba et al. 2002 and 2009 (PNAS). Rainfall is read only after the three-week
publication lag, and vegetation after its 23-day lag, so the rule can never use
information that did not exist yet.

**Used in:** `models/rules.py` → `rvf_risk()`, constants `RVF_NDVI_ANOM = 0.10`,
`RVF_NDVI_WEEKS = 3`, `RVF_RAIN_RATIO = 1.5`, `RAIN_LAG_DAYS = 21`.

### 5.2 Habitat amplifier — **IN USE**

```
habitat = 0.50 × (flooded share / 0.20)
        + 0.35 × (share of ward below 5 m above drainage)
        + 0.15 × (how often satellites see standing water / 2%)
```

Weights are **our choice**. Built only from terrain, water history and observed flooding
— deliberately **not** from where the 2006 cases were, because using the answer to
predict the answer proves nothing.

**What it is for:** rain and greenness say conditions are right somewhere in the region;
they cannot say where. The virus comes from mosquito eggs lying dormant in shallow
depressions that hatch when those depressions flood.

**Used in:** `models/rules.py` → `habitat_amplifier()`.

---

## 6. Drought and grazing

### 6.1 Vegetation Condition Index — **IN USE** (B4_OBS, and the B4 target)

```
VCI   = 100 × (NDVI − NDVI_min) / (NDVI_max − NDVI_min)
VCI3M = average VCI over the last 3 months (6 composites)
```

Minimum and maximum are per pixel for the same week of year, from the baseline years
only. Source: Kogan; implemented for Kenya's NDMA by Klisch and Atzberger 2016.

**Drought classes (NDMA):** 50+ wet · 35–50 normal · 21–34 moderate · 10–20 severe ·
under 10 extreme.

**Used in:** `models/features.py` → `ndvi_anomaly_vci()`, columns `vci` and `vci3m`.

### 6.2 Drought status and forecast — **BOTH IN USE** (B4_OBS and B4)

```
observed drought watch when the latest available VCI3M < 35
```

Source: NDMA's own threshold for moving to drought alert and releasing contingency funds
(Barrett et al.). County thresholds differ (Bowell et al. 2021), so it should be tuned
per county. `models/drought_status.py` uses the ward's six most recent *available*
MODIS NDVI composites and the existing `ndvi_anomaly_vci()` implementation. It applies
the availability cutoff before calculating status and returns the NDMA condition class.
This is a current vegetation-condition indicator, not a forecast, probability, or
plot-level diagnosis. No seasonal rainfall or soil-moisture forecast is inferred.

The dated NOAA/ICPAC source snapshot is `reference/climate_outlooks/ond_2026_context.json`.
NOAA ENSO-strength probabilities are Pacific index probabilities; ICPAC rainfall
statements apply to regional forecast zones. The two are not interchangeable and neither
is translated into an automatic farm recommendation.

### 6.3 Tropical Livestock Unit — **IN USE** (grazing caps)

```
1 TLU = 250 kg live weight
cattle 0.7 · sheep 0.1 · goats 0.1 · camels 1.0
```

Source: FAO (Jahnke). **What it is for:** counting mixed herds on one scale, for the vet
priority list and grazing maths.

### 6.4 Carrying capacity — **IN USE, ESTIMATED** (102 grazing options)

```
capacity = (available_forage × use_factor) ÷ (daily_intake × days)

   daily_intake = 2.5% of body weight = 6.25 kg dry matter per TLU per day
   use_factor   = 30% (leave the rest so the pasture recovers)
```

Sources: NMSU Extension B-829; East African rangeland application (Tropentag 2008, citing
Hocking and Mattick 1993; Guevara et al. 1996).

### 6.5 Grazing pressure and option score — **PARTLY BUILT** (caps stored, allocation not)

```
pressure     = TLU present ÷ carrying capacity        (above 1 = overgrazed, dropped)
option_score = weighted sum of forage, water distance, pressure, conflict
```

The option weights are **our choice** and not yet validated; the blueprint says they must
be agreed with grazing committees and NDMA.

### 6.6 Forage biomass — **NOT BUILT**

```
Dry Matter Productivity, kg dry matter per hectare per day, every 10 days at 300 m
```

Source: Copernicus Land Monitoring Service. Gives available grass without training a
model.

---

## 7. Cholera

### 7.1 Neighbour effect — **BUILT** (`neighbour_effect.py`, borrowed not fitted)

```
an outbreak in a neighbouring area ≈ doubles the odds here (odds ratio 1.9, CI 1.4–2.5)
each step up in flood-risk decile raises the odds by about 10%
```

Source: Johns Hopkins (Buczak et al.); supported by the Uganda hotspots study, PLoS NTD
2017.

### 7.2 Conditions index — **IN USE, UNCALIBRATED** (C1, 171 wards)

```
index = weighted sum of heavy rain, flooding, share of households without safe water,
        share without sanitation, population density, displacement
```

Weights are **our choice** until Ministry of Health case records allow a trained model.
Needs the 2019 census water and sanitation tables, which are not downloaded yet.

---

## 8. Weather and statistics

### 8.1 Relative humidity from dew point — **IN USE**

```
RH = 100 × exp(17.625 × Td / (243.04 + Td)) ÷ exp(17.625 × T / (243.04 + T))
```

T and Td in °C. Source: Magnus form, coefficients from Alduchov and Eskridge 1996.

**What it is for:** satellites give air temperature and dew point; this converts them to
humidity, which feeds aflatoxin risk and grain drying.

**Used in:** the ERA5-Land ingestion (`pipelines/03_openmeteo.py` requests humidity
directly; `NGAO_DATA_PIPELINE.md` section 6.4 documents the equivalent in Earth Engine).

### 8.2 Honest probabilities — **IN USE**

```
isotonic regression: a non-decreasing step function mapping raw score -> true probability
```

Source: Zadrozny and Elkan 2002.

**What it is for:** making "70% sure" true 70% of the time. Fitted inside each
cross-validation fold, never on the data it is applied to — fitting it once on a single
season produced probabilities that did not transfer, because a wet year and a dry year
have different base rates.

**Measured result:** A1's promised probability is within **5.0 percentage points** of
reality; A2's within **1.9**.

**Used in:** `models/train.py` → `leave_one_season_out()` and the shipped calibration
table; exported to SQL by `models/export_scoring_sql.py`.

### 8.3 Knowing when to stay silent — **IN USE** (ABSTAIN, with a recorded reason)

```
abstain when the two weather services disagree on wet-versus-dry
for too many of days 1–7
```

The blueprint specifies split conformal prediction (Angelopoulos and Bates 2021); the
forecast-agreement test is in place, the conformal prediction set is not yet.

**Used in:** `models/features.py` → `forecast_agreement()`; `models/evaluate.py` →
`abstention_report()`.

### 8.4 Brier score and skill — **IN USE**

```
Brier  = mean((forecast probability − outcome)²)        0 is perfect
skill  = 1 − Brier_model / Brier_climatology            positive means better
         than knowing what is normal for the time of year
```

Source: Brier 1950; Wilks, *Statistical Methods in the Atmospheric Sciences*.

**Measured result:** A1 **+0.241**, A2 **+0.020**. Both positive, so both add value over
the calendar; A1 strongly, A2 slightly.

**Used in:** `models/evaluate.py` → `skill_block()`, `verdict()`.

### 8.5 Correcting forecasts for each place — **IN USE**

```
train a statistical model on past forecasts versus what was observed
```

Source: Model Output Statistics, Glahn and Lowry 1972.

**What it is for:** this is what A1 and A2 *are*. A global weather model does the physics;
we learn, per ward, how its forecasts relate to what actually happened.

**Used in:** `models/train.py`.

---

## 9. What the measurements showed

Each candidate formula was tested as a model input on **training seasons only**. 2019 and
2021 were never looked at.

| Feature set | A1 skill | A2 skill |
|---|---|---|
| Baseline, no formulas | **+0.2412** | +0.0087 |
| + grain moisture gap | +0.2373 | **+0.0203** |
| + water activity | +0.2414 | +0.0089 |
| + SPI | +0.2344 | −0.0023 |
| + all three | +0.2323 | +0.0012 |

**Shipped:** A1 uses the baseline set; A2 adds the grain moisture gap.

**The lesson worth repeating:** a formula being published and correct does not make it a
useful model input. Water activity is exactly humidity ÷ 100, so a model holding humidity
already knows it. Its value is in *explaining* risk to a person, not in predicting. The
grain moisture gap is different: it combines humidity and temperature in a way the model
could not infer by itself, and it doubled A2's skill.
