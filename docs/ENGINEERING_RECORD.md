# Ngao — engineering record

**Written for: an engineer, reviewer or judge asking "how do you know that?"**

> **CORRECTION, 22 December 2026.** The A1 and A2 accuracy figures in this document were
> superseded. Eight of 31 wards had no rainfall record and the labels were reading that
> silence as "no event", which inflated both models; A2 then failed a newly sealed season.
> This document is kept as written. The corrected figures and the measurements are in
> [`docs/ACCURACY_CORRECTION.md`](ACCURACY_CORRECTION.md).

This is deliberately not on the dashboard. A county officer opening the service wants to
know what it covers and how far ahead it warns; a list of the bugs we found in our own
work and the constraints that enforce our own rules is a conversation between engineers.
It lives here so it can be read by the people it is for, and cited from the dashboard's
service-record page.

---

## 1. The test protocol, and why the order matters

Two seasons of Uasin Gishu — **2019 and 2021** — were reserved before any model was fitted
and were unreadable until predictions were frozen.

`seasons.open_split(df, "holdout", "score")` raises `SealedHoldout` unless a manifest
exists, and the manifest is only written after the predictions have been hashed. So the
order was enforced by code rather than by intention:

1. fit on the training split only
2. calibrate on 2020 only
3. predict on the holdout **without reading its labels**
4. **freeze** — write a manifest with the git commit and a SHA-256 of the prediction file
5. only now read the answers

Step 4 is what makes step 5 mean anything. Once the predictions are hashed, no later
tuning can change what was predicted, and `check_frozen()` refuses a rerun whose
predictions differ.

| | |
|---|---|
| Frozen at | 2026-10-16 09:16 UTC |
| Commit | `a963d38` |
| SHA-256 of predictions | `ef45ff190cfe4008cdecbf43e90ffcdc24cb6d4326a15bf518eb3a1e1b7574f2` |
| Seasons | 2019 (El Niño, OND ONI +0.52), 2021 (La Niña, −1.01) |

### Results on the sealed seasons

| | n | base rate | ROC-AUC | PR-AUC | Brier skill | calibration gap |
|---|---|---|---|---|---|---|
| **A1** | 9,486 | 0.585 | **0.916** | 0.923 | +0.127 | 0.007 |
| **A2** | 9,486 | 0.055 | **0.844** | 0.203 | +0.077 | 0.020 |

A1 fell from 0.948 in cross-validation to 0.916 here — a drop of 0.032. That drop is the
point of the holdout: leave-one-season-out still reuses the same nine seasons, and any
model flatters itself on data it has met. A small drop means it generalises.

**This ran once.** Every modelling decision after it is contaminated by knowing the
answer, so nothing may be retuned on the strength of it.

---

## 2. The claim that failed

We claimed B3 would give weeks of warning of a Rift Valley fever outbreak. We wrote the
test down first, then ran the rule against the **2018 Wajir outbreak**, which it had never
seen.

**It failed.** The weather signal arrived about a week *after* the first human case.

The replay artefact pins what was tested: `rules.py` SHA-256
`4b1ad8c5af6f0abff4ed684f3df5c0c5868018a42075969702f3aa22b4b3db90` at commit `8f10371`.

| county | human cases 2018 | wards at ACT | wards at WATCH | first WATCH |
|---|---|---|---|---|
| Wajir | 24 | 0 | 29 | 2018-01-11 |
| Garissa | 0 | 0 | 29 | 2018-01-11 |
| Mandera | 0 | 0 | 13 | 2018-01-11 |
| Tana River | 0 | 0 | 15 | 2018-01-11 |

Read the first two columns together: Wajir had the outbreak, the others had none, and the
rule put almost every ward in all of them at WATCH on the same day. It was detecting a wet
season across the region, not an outbreak.

ACT fired nowhere, which is the one reassuring line — a false "vaccinate now" is the most
expensive mistake this system could make.

**What was done about it.** Rebuilt in two stages. Stage 1 is the weather and vegetation
signal, capped at WATCH *in `risk_scores` itself*, not only in a view. Stage 2 requires a
vet-confirmed livestock report, which arrives through the USSD flow. The vaccination
message is unreachable from satellite data alone — a `CASE` expression in
`v_rvf_decision`, not a policy in a document.

It also passed a **true negative**: quiet through 2017, a season with no outbreak.

---

## 3. Bugs found in our own work

Each of these produced a plausible wrong answer before it was caught.

1. **A drought index that ranked wards by how built-up they were.** Correlation −0.773
   with built-up fraction. The cause was not the land-cover mask — masking moved it from
   −0.644 to −0.641, which is nothing. It was a 20-year greening trend: a ward greening
   for two decades looks fine against its own old baseline, and a ward built over looks
   parched. Fitting and removing a per-ward seasonal and linear trend on baseline years
   only brought it to **−0.189**. `detrend_ndvi()` in `data/models/drought_status.py`.

2. **A flood rule worse than random.** Its "most at-risk" top 20 wards flooded 17.5% of
   the time against a ward average of 18.5%. HAND saturated across the flat east.
   Replaced with JRC Global Surface Water history: then correct on 3 of 3 held-out floods.

3. **A2 reading the wrong 48-hour window.** `gfs_d1` is *today*, so the 48-hour window is
   `d2 + d3`, not `d1 + d2`.

4. **A cholera parser attributing the wrong paragraphs.** Kisii 26 (a waterborne-disease
   paragraph), Mandera 8 (respiratory) and Mombasa 2 (Mpox) were filed as cholera. Fixed
   by cutting each narrative at the next event name.

5. **Counts split on spaces, then over-corrected.** `3 939` read as `3`; the fix then
   merged `577` confirmed with `202` deaths into `577202`. Fixed again with a
   leading-number-only merge and a case-fatality cross-check.

6. **C1 double-counting wards.** The `_kenya` chunks were included alongside the county
   files, so Mandera showed 60 of its 30 wards. Fixed by excluding them by name.

7. **Windows case-insensitive globbing.** `*.pdf` and `*.Pdf` matched the same 52 PDFs
   twice and produced 104 rows.

### Found during the PostgreSQL port

8. `alert_type` was `VARCHAR(3)`, inherited from Oracle, but the scorer emits `B4_OBS`
   (6 characters, 160 rows). The load aborted.

9. **34 wards' alerts dropped silently.** Only `watch` SMS copy existed for `dry_window`
   and `drought`, so 23 A1 and 11 B4 wards at ACT joined to nothing — no error at all.
   `02_alert_types.sql` now **raises** if any hazard lacks all four rows. Drafted alerts
   went 142 → 210.

10. **A `%` inside a SQL comment crashed the drafting query.** psycopg2 runs Python
    percent-formatting over the whole query string, comments included.

11. **The USSD menu was shifted by one** after the language screen. Africa's Talking
    resends the whole keypress history, so the language digit stayed at the front of
    `text` but was no longer skipped. Fixed with `ussd_sessions.lang_steps`.

12. **`v_model_scores` scored every ward in the country.** Its fallback branch joined to
    `wards` rather than to wards with a feature row, so 195 wards with no data came out at
    an identical 0.66 and **ACT**. A ward with nothing measured now produces no row.

13. **`setup.ps1` created the `ngao` role with the literal password `"ngao"`** while
    `.env` said something else, reported success, and left the API failing to connect.

14. **B4_OBS displayed B4's validation text**, because the mapping stripped `_OBS`. A
    *measurement* was inheriting a *forecast's* proof. Caught by `audit.py`.

---

## 4. Honesty enforced in code

The first two are `CHECK` constraints. There is no code path, including a manual `INSERT`,
that gets round them.

| Rule | Where it lives | What happens if broken |
|---|---|---|
| No alert may use data published after its issue date | `ck_wfd_no_leakage` on `ward_features_daily` | the database **rejects the row** |
| Demo data may never produce a performance number | `ck_rs_demo_no_confidence` on `risk_scores` | the database **rejects the row** |
| A vaccination message needs ground confirmation | `v_rvf_decision` | ACT unreachable without a confirmed report |
| Sealed years cannot be read before predictions are hashed | `seasons.open_split(..., 'score')` | raises `SealedHoldout` |
| A confidence number is NULL unless it means something | `score_all_wards.py` | 560 of 751 rows are NULL |
| Every hazard has complete SMS copy | `02_alert_types.sql` | `RAISE EXCEPTION` naming the gap |

### Why `confidence_pct` is usually NULL

There is no honest way to turn a single calibrated probability into a separate confidence
number: **the probability already is the uncertainty.** A second number beside it can only
be decoration — and the pre-port dashboard demonstrated the cost, showing confidence
between 55 and 84 whether the decision was `NONE` or `ACT`.

It is filled only where something real was measured:

- **A2** — the share of the last five GFS runs that expect a 20 mm day. A counted
  frequency of model agreement, which is what "confidence" should mean.
- **B4** — the blend weight chosen for that county: how much of the forecast is model and
  how much is persistence.

---

## 5. The lagged-ensemble trick

A real probability should be **counted**: run the forecast many times and see how many
runs produce a storm. The ensemble version of GFS is not freely available — we had one
run.

But the same 48 hours has already been forecast **five times**, by each of the last five
daily runs, all published before the issue date, so nothing leaks. Counting how many of
the five expect a 20 mm day took A2's skill up **2.3×** from data already in hand.

Hoffman & Kalnay (1983) called this lagged-average forecasting. `_lagged_ensemble()` in
`data/models/features.py`.

---

## 6. Honest limits that remain

- **Calibration is Uasin Gishu only.** It is the one county with forecast training data.
  Pricing a product in Garissa or Wajir needs a longer forecast archive there, or a season
  of observed outcomes.
- **B2 flash flood cannot be validated.** No sub-daily flash-flood ground truth exists for
  these counties.
- **C1 cholera cannot be calibrated.** The only available outcome is reported cases, and
  reported cases measure surveillance capacity as much as disease. Calibrating against it
  would teach the model where testing is strong and present the result as where cholera
  is.
- **C1 is county-level.** County is the finest geography Kenya publishes cholera counts
  at; `expand_to_wards()` is presentation and adds no information.
- **B1 lead time rests on one event.** Three crossings exist in the window; the largest was
  tested. The reforecast archive has been frozen since November 2024.
- **ERA5-Land is missing for Mandera and Kilifi**, so they get no B3. Earth Engine
  rate-limited those exports.
- **B3 stage 2 depends on community reporting**, so it can only fire where somebody is
  reporting. The coverage table on the vet page says where that is.
- **Grazing capacity is estimated, not surveyed.** Ward area × measured VCI3M at a
  conservative semi-arid stocking rate. The *selection* of wards is a satellite
  measurement; the *capacity figure* is arithmetic from two constants we chose, and every
  area name ends in `(est.)`.
- **Dryer throughput, hours, phone and coordinates are demo data.** The four NCPB sites
  are real and sourced; `demo_fields` names exactly which columns are invented.
- **Collection points are ward centroids**, marked `kind = 'ward_centroid'`, not surveyed
  markets. No such list is published.

---

## 7. Reproducing all of it

```bash
python standalone/jobs/audit.py            # every service, against the live database
python standalone/db/check_sql.py          # 203 statements parse, no Oracle syntax left
python data/models/score_all_wards.py      # the 751 scored rows
python data/models/replay_rvf_2018.py      # the failure
python data/models/replay_b1_forecast_lead.py
python data/models/model_shootout.py
```

The sealed holdout is **not** re-runnable by design: `check_frozen()` refuses a rerun
whose predictions differ from the hashed ones.
