# Ngao — data & models build log (role A, Trevor)

What has been built, why it exists, and what it proves. Updated as work lands.
Specs: `NGAO_DATA_PIPELINE.md` (repo root of the brief) and the blueprint PDF.

**Deadlines:** merge to `main` Thu 15 Oct 14:00 EAT · submit 16:00 · pitch Fri 16 Oct 09:30.

---

## 15 Oct 2026 — Global Flood Database event-label acquisition

- Added `pipelines/05_gfd_flood_labels.py` to export the GFD event catalog and
  250 m ward summaries (mapped flooded share, clear percentage, and clear views)
  for the project's six target counties.
- Earth Engine returned 32 mapped event footprints whose catalog country-code list
  includes Kenya and intersects the selected wards, with event periods from 2002
  through 2018. Some are attributed to neighboring countries. The ward summary
  contains 5,472 event/ward combinations; 1,697 have valid mapped values.
- Thirteen event maps contain at least one ward with mapped flooded share of 1% or
  more (31 ward-event samples). Positive samples are sparse and uneven: Uasin
  Gishu 1, Garissa 2, Tana River 9, Kilifi 18, Mandera 1, Wajir 0 at that
  descriptive cutoff.
- This does not produce trusted negatives: the GFD is a mapped-event catalog and
  missing coverage is not evidence of no flood. The set is not enough to train or
  validate an operational flood-probability model. Pre-event, issue-time rain,
  soil-moisture, and river predictors still need to be paired against a broader,
  independently verified set of flood and non-flood periods.

## 1. What this half of the project is responsible for

Everything that turns satellite data into a number in the database. The APEX pages
(Chris), the alert engine and SMS (Dennis) and USSD (Louisa) read those numbers; they do
not compute them.

| Produces | Consumed by |
|---|---|
| `WARD_FEATURES_DAILY` rows | model scoring, APEX charts |
| `RISK_SCORES` (probability, confidence, decision, abstain reason) | Dennis's alert engine, Chris's maps |
| Replay results (Garissa 2006, Uasin Gishu 2021) | Chris's replay pages, Esther's slides |
| `OUTCOMES` + calibration data | the public scorecard |

---

## 2. Built so far

### 2.1 `pipelines/01_wards.py` — ward boundaries
Builds ward tables for Uasin Gishu, Garissa, Tana River, Wajir, Kilifi, Mandera, Kajiado
from geoBoundaries ADM3, assigning each ward to a county by point-in-polygon.

`ward_id = KNBS county code × 1000 + alphabetical index`, which **reproduces the ids
already loaded into NgaoDB**. Verified: all 61 Uasin Gishu + Garissa ids and names match
the database exactly, 0 mismatches. Nothing has to be remapped.

*Open issue:* Uasin Gishu returns **31** polygons where IEBC lists **30** wards —
"Tarakwa" appears twice (33 km² and 308 km²). Being checked; it affects ward ids, so no
change will be made without telling Chris.

### 2.2 `pipelines/02_chirps.py`, `03_openmeteo.py` — history without Earth Engine
Reused from the bot's export (public, no-auth sources) so rain and ground data could
start downloading before Earth Engine access was sorted.

### 2.3 `pipelines/04_ee_export.py` — Earth Engine exports
The piece the honest models depend on. Datasets: `gfs`, `ecmwf`, `ndvi`, `static`.

Three details that silently break the models if wrong, now implemented and verified:

1. **GFS precipitation is a 1–6 hour bucket, not a running total.** A day total sums only
   forecast hours that are multiples of 6. Summing every hour double counts. A day is
   emitted only when all 4 buckets exist (`gfs_dk_n == 4`) — never a partial sum.
2. **ECMWF precipitation is cumulative since hour 0 and in metres.** A day total is a
   difference of two steps × 1000. The collection also holds AIFS images, so it is
   filtered to `model == 'ifs'`.
3. **Vegetation baselines must exclude test years** or the anomaly leaks. Uasin Gishu uses
   2001–2018 (the brief's 2001–2020 would have leaked the 2019 test season); the Garissa
   replay uses 2000–2005, strictly before the 2006 outbreak.

Every row carries `feature_date`, `available_date` and `available_ts` (exact UTC moment
the value could first have been known).

`--fetch` downloads results straight to disk instead of queueing a Google Drive export,
so no one has to shuttle files out of Drive by hand.

### 2.4 `models/seasons.py` — the sealed holdout
Download every year, but lock the test seasons away until the predictions are frozen.

| County | Train | Calibration | Sealed |
|---|---|---|---|
| Uasin Gishu | 2017, 2018, 2022–2025 | 2020 | **2019, 2021** |
| Garissa | 1981–2005 | — | **2006** |

A season block runs 1 July → 30 June so a whole Oct–Jan harvest stays together.
`open_split()` is the only way to read data: training code asking for holdout raises an
error. Holdout *answers* can only be opened once `freeze()` has written a manifest with
the git commit hash and SHA-256 of the predictions; `check_frozen()` refuses to score if
the predictions changed afterwards.

**Why this matters:** the demo data already loaded into NgaoDB was retuned *after* the
2006 answer was known, then reported as "39 days of warning". That number cannot go on a
slide. This machinery makes the honest version impossible to fake.

### 2.5 `models/features.py` — features and labels
**Labels** (answers only, never features), from observed CHIRPS rain:
- `y_dry_window`: a run of 3+ days under 2 mm ward-average starts within the next 5 days.
- `y_heavy_rain`: over 20 mm on any of the next 2 days (ETCCDI R20mm).

**The key design decision — recent rain does not come from CHIRPS.** Final CHIRPS lands
weeks late, so at 09:00 on the day of scoring it does not exist. Recent rain is built from
**day-1 forecasts of earlier runs**, which were available each morning. Training uses the
same proxy, so the live system and the replay behave identically. Today's own run is
excluded from "recent" rain, because that day has not happened yet.

Other features: forecast days 1–7, GFS–ECMWF agreement, soil moisture and humidity
(as-of joined on availability), vegetation anomaly and VCI, week of year, and the
climatological chance of a dry window built **from training years only**.

### 2.6 `models/tests/test_features.py` — 14 tests, all passing
Leakage tests come before the models, as the blueprint requires. They cover label
timing, the dry-window horizon, the recent-rain proxy excluding today's run, the season
blocks, and every sealed-split rule. **Two real bugs were caught by these tests and
fixed**, including one that silently dropped rows labelable for heavy rain.

### 2.7 `pipelines/db.py` — database access
Runs SQL against NgaoDB through the ORDS REST endpoint. Credentials come from `.env`
(git-ignored) and are never printed.

---

## 3. Data collected

| Dataset | Area | Period | Status |
|---|---|---|---|
| Ward boundaries | 7 counties | current | done, ids match NgaoDB |
| Daily rain | Tana River | Jun 2006 – Feb 2007 | done, 4,095 rows |
| Daily rain | Uasin Gishu | 2017 – Oct 2026 | running |
| Daily rain | Wajir, Kilifi, Mandera | Jun 2006 – Feb 2007 | running |
| Soil, temperature, humidity | Uasin Gishu | 2017 – Oct 2026 | done, 110,732 rows, 0.1% missing |
| **GFS forecast archive** | Uasin Gishu | 9 harvest seasons 2017–2025 | fetching |
| ECMWF forecast archive | Uasin Gishu | Nov 2024 – Oct 2026 | queued |
| Vegetation + VCI | Garissa (2000–05 baseline) | 2005–2007 | queued |
| Vegetation + VCI | Uasin Gishu (2001–18 baseline) | 2017–2026 | queued |

Mandera carries no 2006 human cases, so it measures **false alarms** — whether the rule
stays quiet where nothing happened. Without it the replay can only show hits.

---

## 4. Problems found in the data already loaded into NgaoDB

Found by reading `ngao-data/adbload/*.sql`. These matter because judges would see them.

| # | Problem | Fix |
|---|---|---|
| 1 | **Confidence is invented.** `scores.sql` computes it from the ward id (`55 + MOD(ward_id*7,30)`). Some wards therefore show "ABSTAIN — forecasts disagree" when no forecasts were compared | Replace with real GFS–ECMWF agreement, which `features.py` already computes |
| 2 | **The replay was tuned after the answer was known.** `retune.sql` changed the formula, then reported "39 days of warning" | Re-run sealed: thresholds committed first, manifest written, then scored |
| 3 | **Replay data delays are unrealistic** (`available_date = date + 2 days`; real CHIRPS takes weeks), so the lead time is overstated | Use the real availability rules |
| 4 | **Replay alerts are filed as `B1` (river flood)** when they are Rift Valley fever | Migrate: `B1` = river flood, `B3` = RVF, per the blueprint |
| 5 | **Demo rows look real** — 122 messages "DELIVERED", 32 alerts "SENT", approvals assigned by random id arithmetic | Label as demo and exclude from the scorecard |

---

## 5. Still to build

1. A1/A2 trainer: logistic → XGBoost, isotonic calibration, abstain on disagreement.
2. Rules: B3 Rift Valley fever (NASA method), A3 aflatoxin, A4 field flood, B2 flash
   flood, B1 river flood.
3. Daily scoring written as SQL so the APEX button can run it with no server.
4. Garissa 2006 replay (sealed) and Uasin Gishu 2021 replay; 2023 dryer simulation.
5. Scorecard rows and calibration data.
6. The five SQL fixes above.
7. From the blueprint's 20 problems, the small pieces: replies raising ward risk, rain
   urgency for the dryer router, the tonnes-saved counter, the vet priority list.

---

## 6. Decisions still needed from the team

| From | Question |
|---|---|
| Chris | Database access: the ADMIN password, or better a limited loader account. **The APEX workspace logins shared in the group chat are not this password.** |
| Chris | Does OML4Py work on Always Free? If not, models ship as coefficients scored in SQL (free, certain) |
| Chris | Confirm alert-code migration `B1` river flood / `B3` RVF |
| Dennis | Boundary: this code writes probability + confidence + abstain; thresholds live in `alert_types`; his engine does cooldowns, caps, templates, sending |
| Trevor + Chris | Tarakwa: keep 31 polygons or merge to the official 30 |

---

## 7. Session log

### 14 Oct 2026 — session 1 (crashed during the rainfall download)

**Accomplished**
- Earth Engine access confirmed working on project `climate-data-kenya`.
- Ward tables for 7 counties; all 61 Uasin Gishu + Garissa ward ids verified against
  NgaoDB, 0 mismatches, so no remapping is needed anywhere.
- **GFS forecast archive downloaded: 9 harvest seasons, 42,687 rows.** This was the
  critical path — without past forecasts the models cannot be trained honestly.
- ECMWF archive (21,700 rows), soil/temperature/humidity (110,732 rows), river flow,
  and 2006 rainfall for the four comparison counties.
- Pipeline, features, labels, sealed holdout and hazard rules written and committed;
  commit `04066ff` froze the thresholds before any holdout season was scored.
- 14 tests passing. They caught two real bugs in this code.
- SQL fixes 1 and 2 written.

**Lost to the crash and needing a re-run:** the Uasin Gishu rainfall history and the
vegetation fetches. Exact commands are in `RESUME.md` section 3.

**Bugs found and fixed in this session**
1. Vegetation returned 100% nulls: Earth Engine names a single-band mean output `mean`,
   not after the band. Fixed with `setOutputs`.
2. The inherited rainfall script leaked a rasterio dataset per day, exhausted memory and
   silently dropped days as MISSING. Rewritten to rasterise wards once and reduce by
   index.
3. Computing the vegetation baseline inside Earth Engine timed out; moved to pandas,
   where the leakage rule is also testable.
4. `build_labels` dropped rows labelable for heavy rain but not yet for the dry window.

**Still blocked:** database access. The password supplied returns 401. See `RESUME.md`
section 5.

---

## 8. Documents in this folder

| File | What it is for |
|---|---|
| `TEAM_BRIEFING.md` | **For the group meeting.** The dummy-data position, progress, what remains, what I need from each person |
| `SYSTEM_STATUS.md` | What works, how well it is measured, the trustworthiness tests, known limitations |
| `FORMULAS.md` | All 20+ blueprint formulas: expression, source, plain explanation, status, and the exact function that uses each |
| `RESUME.md` | **Read first after a crash or on a new machine.** Exact state and the commands to continue |
| `BUILD_LOG.md` | This file: what each piece of code does and why, plus the session history |

## 9. Session log, continued

### 14 Oct 2026 — session 2

**Formulas added and measured.** Each candidate was tested as a model input on training
seasons only; 2019 and 2021 were never opened.

- Grain moisture (ASABE D245.6) **kept for A2**: skill +0.0087 to +0.0203, more than
  doubled. It combines humidity and temperature into a curve a straight-line model could
  not have found by itself.
- Water activity **dropped as an input**: correlates 1.000 with humidity because it *is*
  humidity / 100. Kept for aflatoxin advice, where the thresholds mean something to a
  person.
- SPI **dropped**: lowered both scores. It is nearly flat within a single season, so it
  cannot distinguish one day from another.

**The general rule learned:** a formula helps a model only if it combines existing columns
in a way the model cannot work out on its own. Being published and correct is not enough.

**Rift Valley fever amplifiers.** The first replay failed its own test: it flagged Garissa
26 days *after* the index case and fired in 28 of 30 Mandera wards. Diagnosis was not
"thresholds too high" — the 2006 rains greened the whole region, so rain plus greenness
cannot say *where*.

- Added the habitat amplifier from terrain and water history.
- **Computed 2006 flood extent from MODIS reflectance**, after confirming no prepared
  product covers those floods (radar starts 2014; the Global Flood Database jumps from
  2002 to May 2007 over Garissa). Mandera false alarms fell from 28/30 to 16/30 wards.
- Applied the real three-week rainfall publication lag, which makes warnings look *later*,
  the honest direction.

**Disclosure recorded:** the B3 rule was changed four times after seeing the 2006 result.
Each change fixed a genuine implementation gap, but 2006 is therefore no longer a clean
test of that rule. It is presented as a published method demonstrated on a real outbreak
with its misses shown, not as validated forecast skill. A1 and A2 remain clean.

**Research findings on the data gaps** (sources in TEAM_BRIEFING and FORMULAS):
- Mandera is **not** a clean false alarm: the outbreak extended into southern Somalia,
  which recorded 114 cases with no health teams present, and livestock surveillance in all
  three countries was passive. Reported as unverified.
- Livestock density: GLW4 (2015) is on Harvard Dataverse, DOI 10.7910/DVN/LHBICE.
- Suitability maps: four papers, no downloadable raster. Replaced by observed flooding.

**Still outstanding:** the four database fixes are written but not applied, and the sealed
2019/2021 test has not been run. Those are the two failing trustworthiness tests.

### Seasonal context and drought-status demo slice — 15 Oct 2026

- Added `reference/climate_outlooks/ond_2026_context.json` with the sourced NOAA
  ENSO-strength probabilities and ICPAC OND 2026 Kenya rainfall statements. The
  data structure preserves issue/valid dates and geography; it explicitly does
  not treat ENSO strength as Kenya impact probability.
- Added `models/seasonal_context.py` to produce a date-aware structured context
  payload and identify when the ICPAC outlook is outside its valid season.
- Added `models/drought_status.py` to produce observed ward-level VCI3M status
  from the MODIS NDVI exports. It filters by `available_date`, requires six
  composites, and marks VCI3M below 35 as a drought watch. It is not a forecast.
- Added focused tests and documented the scope and remaining validation needs.
- Current-data audit for the 15 Oct demo: Uasin Gishu NDVI is available through
  feature date 14 Sep 2026 (available 7 Oct 2026). The demo status must display
  both dates. The locally saved NOAA/ICPAC data and Python outputs are not yet
  wired into the APEX/API/USSD service.
- Ran both command-line tools for Uasin Gishu as of 2026-10-15. The drought CSV
  contains 31 wards: 15 below VCI3M 35 and 16 not; ICPAC status is `in_season`.
  Generated `models/artifacts/drought_status_uasin_gishu.csv` and
  `models/artifacts/seasonal_context_asof_20261015.json`.
- Focused and full model tests passed: 14 focused tests, then all 28 model tests.
  Pylance reported no diagnostics in the new modules or tests.
- Clarified the four product capabilities (seasonal outlook, drought, flood, and
  plot-informed action/delivery) in `SYSTEM_STATUS.md` and `TEAM_BRIEFING.md`.
  Proposed a future ward-level climate-context read in `docs/API_CONTRACT.md`,
  explicitly marked not implemented; it will combine the two new outputs with
  existing A1/A2 results and preserve evidence scale.
- Scope clarification from the product owner: prioritize drought condition and
  flood exposure. A1 is the dry-window forecast and A2 is the heavy-rain forecast;
  neither is a flood alert (A2 rain can only be contextual input to a distinct
  flood assessment). Updated the farmer-card contract to require area, horizon,
  status, action, source/data date, and resolution; show `forecast_unavailable`
  rather than inventing probabilities where evidence is insufficient.
