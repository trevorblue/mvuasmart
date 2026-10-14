# RESUME HERE — Ngao data & models (role A, Trevor)

**Read this first after a crash, a new laptop, or a fresh Claude Code session.**
Companion: `BUILD_LOG.md` (what each file does and why). Branch: `data-modelling-trevor`.

Last updated: 14 Oct 2026, after a session crash during the rainfall download.

---

## 0. Thirty-second summary

The data pipeline and the honest-scoring machinery are **built and committed**. All the
Earth Engine data is **downloaded and committed to this repo**, so a new laptop needs no
re-download. What is left is: finish one rainfall download, train the two models, run the
two replays, and load the results into Oracle.

**Deadlines:** merge to `main` Thu 15 Oct 14:00 EAT · submit 16:00 · pitch Fri 16 09:30.

---

## 1. Set up a fresh machine

```bash
git clone https://github.com/ChristopherKiokoStrathmore/MVUA-SMART.git
cd MVUA-SMART && git checkout data-modelling-trevor
pip install earthengine-api geopandas rasterio pandas scikit-learn xgboost pytest requests
earthengine authenticate          # browser login, same Google account
python -m pytest data/models/tests -q        # must print 14 passed
```

Earth Engine project: **`climate-data-kenya`** (not a secret; already in the code).

Create `.env` in the repo root (git-ignored, never commit it):

```
NGAO_ADB_ADMIN_PASSWORD=<ask Chris — see section 5>
NGAO_ORDS_URL=https://g93fcef1cec31ea-ngaodb.adb.eu-frankfurt-1.oraclecloudapps.com/ords/admin/_/sql
NGAO_SCHEMA=WKSP_NGAO
EE_PROJECT=climate-data-kenya
```

---

## 2. What is DONE

| Thing | State | Evidence |
|---|---|---|
| Ward tables, 7 counties | **done, committed** | `data/raw_exports/*/wards.csv`; all 61 Uasin Gishu + Garissa ids match NgaoDB, 0 mismatches |
| **GFS forecast archive**, 9 harvest seasons 2017–2025 | **done, committed** | 9 files, 4,743 rows each = **42,687 rows**; every day has all 4 six-hour buckets (`gfs_dk_n == 4`) |
| ECMWF archive Nov 2024 → Oct 2026 | **done, committed** | 21,700 rows, 0% null on day 1 |
| Soil, temperature, humidity, Uasin Gishu 2017–2026 | **done, committed** | 110,732 rows, 0.1% missing |
| River flow, Uasin Gishu | **done, committed** | `glofas_daily.csv` |
| 2006 rainfall: Tana River, Wajir, Kilifi, Mandera | **done, committed** | 4 files, ~273 days each |
| Garissa 2006 rainfall + 1981–2007 monthly normals | **done, committed** | copied from the team's export; ward ids match |
| Code: pipeline, features, labels, sealed holdout, rules | **done, committed** | commit `04066ff` froze the thresholds |
| Tests | **14 passing** | `data/models/tests/test_features.py` |
| SQL fixes 1 and 2 (alert codes, demo rows) | **written, not yet run** | `db/fixes/01_*.sql`, `02_*.sql` |

---

## 2b. Data audit — everything the project needs, and where it stands

Checked against the blueprint's 12 alert types and 3 replays, not guessed.

| Need | Used by | State |
|---|---|---|
| GFS forecast archive, 9 seasons | A1, A2 training; 2021 replay | **done** |
| ECMWF archive | abstain rule | **done** |
| Uasin Gishu rainfall 2017–2026 | A1/A2 labels; 2021 replay | in progress |
| Uasin Gishu soil/temp/humidity | A1, A2, A3 | **done** |
| Uasin Gishu vegetation 2001–2026 | A3, context | in progress |
| **Static layers** (height above drainage, land cover, population) | **A4 field flood, B2 flash flood** | in progress — Uasin Gishu done and sanity-checked (town wards show 66% built-up, rural ~50% cropland) |
| Garissa vegetation 2000–2007 | **B3 Rift Valley fever replay** | **done**, 5,426/5,430 real values |
| Garissa 2006 rainfall + 1981–2005 normals | B3 replay | **done** |
| Garissa 2006 soil/river flow | B3 context, B1 | **done** (kept as `*_2005_2007.csv`) |
| 2006 vegetation + rainfall: Tana River, Wajir, Kilifi, Mandera | replay hits **and false alarms** | **done** |
| **Current Garissa data** (rain, soil, vegetation, forecasts) | the demo step "switch to the herder layer" | in progress |
| Tana river reanalysis 1984–2007 | B1 river flood | **done** |
| 2006 outbreak timeline (CDC dates) | replay scoring | **done** — `data/reference/rvf_2006_timeline.csv` |
| Current forecast window for demo day | live scoring on stage | **to do** — fetch on 15 Oct |
| Livestock numbers (GLW4 or census) | vet priority list | **to do**, optional |
| Census water and sanitation | C1 cholera index | **to do**, optional |
| Ministry of Health cholera cases | trained C1 model | not available: on request, weeks |
| Kenyan aflatoxin lab samples | trained A3 model | not available: risk class only |
| Real NCPB dryer locations | dryer routing | not available: labelled placeholders |

---

## 3. What is NOT done — resume exactly here

### 3.1 Finish the Uasin Gishu rainfall history (BLOCKS MODEL TRAINING)

Needed for labels: "did 3 dry days actually follow?" Nothing can be trained without it.

```bash
python data/pipelines/02_chirps.py data/raw_exports/uasin_gishu daily 2017-01-01 2026-10-13
```

Takes 20–40 min. Expect ~110,700 rows (31 wards × 3,572 days) and **0 missing**.
It prints a missing count at the end; if that is not 0, re-run for the gap dates only.

> The original script leaked memory (a rasterio dataset per day, never closed) and
> silently produced MISSING days once RAM ran out. It has been rewritten to rasterise
> the ward polygons once per grid and reduce by index. Do not restore the old version.
> Keep an eye on free RAM: this laptop has 7.8 GB and little of it spare.

### 3.2 Re-fetch vegetation (BLOCKS THE RIFT VALLEY FEVER REPLAY)

These were deleted and the re-fetch was interrupted. The band-name bug is already fixed
(see section 6), so these commands now return real values, not nulls.

```bash
python data/pipelines/04_ee_export.py ndvi_raw --county garissa     --start 2000-02-18 --end 2008-01-01 --fetch
python data/pipelines/04_ee_export.py ndvi_raw --county tana_river  --start 2000-02-18 --end 2008-01-01 --fetch
python data/pipelines/04_ee_export.py ndvi_raw --county wajir       --start 2000-02-18 --end 2008-01-01 --fetch
python data/pipelines/04_ee_export.py ndvi_raw --county kilifi      --start 2000-02-18 --end 2008-01-01 --fetch
python data/pipelines/04_ee_export.py ndvi_raw --county mandera     --start 2000-02-18 --end 2008-01-01 --fetch
python data/pipelines/04_ee_export.py ndvi_raw --county uasin_gishu --start 2001-01-01 --end 2026-10-14 --fetch
```

**Check before trusting them:** `ndvi` must not be all null.

```bash
python -c "import pandas as pd,glob; d=pd.concat([pd.read_csv(f) for f in glob.glob('data/raw_exports/garissa/ngao_ndviraw_*.csv')]); print(len(d), d.ndvi.notna().sum())"
```

Run these **one at a time**, not in parallel, or the machine runs out of memory.

### 3.3 Then, in order

```bash
python data/models/train.py --county uasin_gishu     # A1 + A2, calibrated, abstain
cd data/models && python replay_rvf.py               # Garissa 2006, sealed
```

`train.py` writes `data/models/artifacts/model_A1_uasin_gishu.json` and `model_A2_*.json`:
a logistic-regression equation plus a calibration lookup table, so Autonomous Database
can score in plain SQL with no Python server and no OML4Py dependency.

`replay_rvf.py` writes a manifest recording the commit hash and file hashes, which is
what lets the result be presented as honest.

### 3.4 Still to write

1. Daily scoring as SQL, driven by the model artifacts (the "Run morning scoring" button).
2. SQL fix 3: replace invented confidence with real GFS–ECMWF agreement.
3. SQL fix 4: re-run the Garissa replay honestly and replace the retuned rows.
4. Uasin Gishu 2021 replay + 2023 dryer simulation.
5. Scorecard rows (`outcomes`) and calibration-chart data.
6. Small pieces from the blueprint's 20 problems: replies raising ward risk, rain urgency
   for the dryer router, tonnes-saved counter, vet priority list.

---

## 4. Decisions that frame this work

| Decision | Why |
|---|---|
| **Recent rain comes from earlier runs' day-1 forecasts, not CHIRPS** | Final CHIRPS lands weeks late, so it does not exist at 09:00 scoring time. Training uses the same proxy so live and replay behave identically |
| **Scoring moved from 05:00 to 09:00 EAT** | The 00 UTC forecast run is not in Earth Engine at 05:00 Kenya time. `available_ts` encodes this |
| **Uasin Gishu vegetation baseline is 2001–2018** | The brief said 2001–2020, which would have leaked the 2019 test season |
| **Garissa baseline is 2000–2005** | Strictly before the outbreak it is meant to predict |
| **Models ship as coefficients, scored in SQL** | Free, certain, no dependency on OML4Py being available |
| **2019 and 2021 are sealed; 2020 calibrates** | Leave-one-season-out over the rest. Splitting at random leaks, because daily rows are correlated |
| **Mandera is included with no 2006 cases** | Without a no-outbreak county the replay can only show hits, never false alarms |

---

## 5. Blocked on other people

| From | What | Status |
|---|---|---|
| **Chris** | Database access. The password in `.env` returns **401 Unauthorized**. It is 18 characters with mixed character types, so it is not the APEX workspace password, but NgaoDB rejects it. Ask him to confirm the **Autonomous Database ADMIN** password (he can verify in Database Actions), or better to create a loader account that is not ADMIN | **blocking fixes 1–4 and all loading** |
| Chris | Does OML4Py work on Always Free? | not blocking: SQL scoring is the fallback and is already the plan |
| Chris | Agree the alert-code migration (`B1` river flood, `B3` Rift Valley fever) | script written, needs a run |
| Dennis | Boundary: this code writes probability, confidence and abstain; thresholds live in `alert_types`; his engine does cooldowns, caps, templates, sending | needs confirming |
| Trevor + Chris | Tarakwa: Uasin Gishu returns **31** polygons where IEBC lists **30** ("Tarakwa" twice, 33 km² and 308 km²). Affects ward ids, so nothing changed yet | open |

---

## 6. Traps already hit — do not hit them again

| Trap | What happened | Fix |
|---|---|---|
| **Single-band reducer** | Vegetation came back 100% null. For a one-band image Earth Engine names the output `mean`, not the band, so the `ndvi` column was empty | `to_rows(..., band="ndvi")`, which sets `Reducer.mean().setOutputs(["ndvi"])` |
| **Memory leak in the rainfall script** | A rasterio dataset per day was never closed; RAM ran out and days were silently dropped as MISSING | Rewritten: rasterise wards once, reduce by index |
| **Interactive requests time out** | Computing the vegetation baseline inside Earth Engine failed with HTTP 400 | Export raw vegetation, compute the baseline in pandas where the leakage rule is testable |
| **Google Drive round trip** | Batch exports land in Drive, which this session cannot read | `--fetch` downloads straight to disk |
| **Running everything at once** | Parallel downloads exhausted 7.8 GB of RAM | Run the heavy fetches one at a time |

---

## 7. Problems found in the data already loaded into NgaoDB

These are in the team's demo load, not in this code, and judges would see them.

1. **Confidence is invented** — computed from the ward id (`55 + MOD(ward_id*7,30)`), so
   some wards show "ABSTAIN: forecasts disagree" when no forecasts were compared.
2. **The replay was retuned after the answer was known** (`retune.sql`), then reported as
   "39 days of warning". That figure cannot go on a slide as it stands.
3. **Replay availability dates are unrealistic** (`date + 2 days`; real CHIRPS takes
   weeks), so the lead time is overstated.
4. **Replay alerts are filed as `B1`** (river flood) when they are Rift Valley fever.
5. **Demo rows look real** — 122 messages "DELIVERED", 32 alerts "SENT", approvals
   assigned by arithmetic on the alert id.

Fixes 1 and 2 are written in `db/fixes/`. All need database access.
