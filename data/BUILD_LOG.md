# Ngao — data & models build log (role A, Trevor)

What has been built, why it exists, and what it proves. Updated as work lands.
Specs: `NGAO_DATA_PIPELINE.md` (repo root of the brief) and the blueprint PDF.

**Deadlines:** merge to `main` Thu 15 Oct 14:00 EAT · submit 16:00 · pitch Fri 16 Oct 09:30.

---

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
