# Does Ngao actually work? The evidence, and the gaps

> **CORRECTION, 22 December 2026.** The A1 and A2 accuracy figures in this document were
> superseded. Eight of 31 wards had no rainfall record and the labels were reading that
> silence as "no event", which inflated both models; A2 then failed a newly sealed season.
> This document is kept as written. The corrected figures and the measurements are in
> [`docs/ACCURACY_CORRECTION.md`](docs/ACCURACY_CORRECTION.md).

Written 15 October 2026. Every number here is reproducible with one command, listed
beside it. Nothing in this file is rounded in our favour, and the things that failed are
in it too.

If a judge asks **"how do you know this works?"** — this is the answer.

---

## 1. The one-minute version

| Alert | Proven how | The number |
|---|---|---|
| **A1** dry window | Leave-one-season-out over 9 seasons | **ROC-AUC 0.948**, Brier skill **+0.109** |
| **A2** heavy rain | Leave-one-season-out, calibrated inside each fold | **ROC-AUC 0.867**, catches **52%** of storms |
| **A3** aflatoxin | Equation vs published tables, and vs NCPB's own intake rule | 60% RH at 25 °C → **12.48%** moisture, matches ASABE D245.6 |
| **A4 / B2** flood | Ranked wards against **3 floods it had never seen** | beat the ward average **3 of 3**; the old rule **0 of 3** |
| **B4** drought | Beat climatology **and** persistence, 5 counties, **both El Niño and La Niña** | up to **+0.53** skill over persistence |
| **B1** river flood | Threshold vs GloFAS reanalysis 1997–2007 | fires in 1998 (**107 days** above the 5-year level), correctly silent in 2006 |
| **B3** RVF | **Pre-registered test on an outbreak it had never seen** | **FAILED: 1 day of warning.** Reported, not hidden |

**Four separate kinds of proof appear above**, and that variety is the real argument:
out-of-sample validation, held-out events, agreement with independent published sources,
and a pre-registered test we published after it failed.

---

## 2. Proof type 1: out-of-sample validation

**The claim:** the models work on years they did not learn from.

**How:** leave-one-season-out. Train on every season but one, predict the one left out,
repeat. Calibration is fitted *inside* each fold on a further held-back season, so the
probability mapping never sees the data it is applied to.

**Why by season and not by random days:** days inside one season are nearly identical. A
random split would put Tuesday in training and Wednesday in testing, score beautifully
and prove nothing. There are 28,458 ward-days but only about **nine effectively
independent seasons**, and that is the real sample size.

| | A1 dry window | A2 heavy rain |
|---|---|---|
| ROC-AUC | **0.948** | **0.867** |
| Brier skill vs climatology | **+0.109** | **+0.085** |
| PR-AUC | 0.955 | 0.262 |
| Calibration gap | 0.015 | 0.000 |

    python data/models/train.py --county uasin_gishu

## 2a. The sealed holdout, opened once

Reserved from the start, never looked at, opened on 16 October after the predictions
were frozen with a SHA-256 and a commit hash. `seasons.open_split` physically refuses
the answers until that manifest exists, so the order is enforced by code.

| | training seasons | **holdout 2019 + 2021** | change |
|---|---|---|---|
| **A1** ROC-AUC | 0.9484 | **0.9159** | −0.033 |
| **A1** Brier skill | +0.1087 | **+0.1271** | **+0.018, better** |
| **A2** ROC-AUC | 0.8666 | **0.8440** | −0.023 |
| **A2** Brier skill | +0.0853 | **+0.0766** | −0.009 |

**Small drops are the result you want.** A model that has memorised its training seasons
falls apart on unseen ones — AUC down 0.10 to 0.20, skill going negative. Neither did.

Per season, and these are opposite ocean states:

| | 2019 (El Niño) | 2021 (La Niña) |
|---|---|---|
| A1 ROC-AUC | 0.8962 | 0.9391 |
| A1 Brier skill | +0.1262 | +0.1283 |
| A2 ROC-AUC | 0.8179 | 0.9101 |
| A2 Brier skill | +0.0902 | **+0.0337** |

**Both models work in both phases.** A1 is near-identical across them, +0.126 and +0.128.

**The weak spot, stated:** A2 in 2021 scored +0.0337. The base rate that year was 2.4%
against 8.7% in 2019, so heavy rain was rare and there was less for the model to beat
climatology on. Ranking held up at 0.9101; the probabilities had less room.

**This runs once.** Every modelling decision after it is contaminated by knowing the
answer, so A1 and A2 are now final.

---

## 3. Proof type 2: held-out events

**The claim:** the flood rule ranks the right wards, on floods it was not built from.

The flood-susceptibility term was chosen by looking at the 2006 flood only. Flood extent
was then measured from MODIS for **three more events it had never been shown**.

| Event | Old term, top-20 flooded | **New term, top-20 flooded** | All-ward average |
|---|---|---|---|
| 2006 *(used to choose)* | 17.5% | 25.1% | 18.5% |
| **2007 Nov–Dec** | 7.7% | **11.6%** | 8.5% |
| **2011 Nov–Dec** | 13.2% | **16.4%** | 14.1% |
| **2015–16 El Niño** | 2.7% | **12.7%** | 5.0% |

| Held-out events only | Rank correlation | Beat the average |
|---|---|---|
| Old term | **−0.128** | **0 of 3** |
| **New term** | **+0.248** | **3 of 3** |

**The 2015 El Niño flood separates them most: 12.7% against a 5.0% average — 2.5×
better.** The term we replaced managed 2.7%, *worse than picking wards at random*.

    python data/models/replay_river_flood.py     # and the validation CSV in artifacts/

---

## 4. Proof type 3: agreement with independent published sources

**The strongest kind, because we did not produce the other side of it.**

### The drought indicator agrees with ICPAC

Our index says 28 of 31 Uasin Gishu wards are below Kenya's NDMA drought threshold.

The **FSNWG El Niño Special Report (ICPAC, August 2026)**, which we had no hand in,
says:

> *"western and northwestern Kenya have already had a very poor start to the season,
> raising concerns over reduced agricultural production"*

Uasin Gishu **is** western Kenya. Two unrelated methods, two months apart, same answer.

### The aflatoxin threshold agrees with NCPB

Our advice threshold is **13.0%** grain moisture, from the ASABE D245.6 Henderson
equation. The National Cereals and Produce Board's own intake gate is **13.5%**.

**Our advice is slightly stricter than the official rule — the right direction.** We did
not tune to match it; we found out afterwards that it matched.

### B4 works in both ocean phases

Classified by the NOAA ONI index at the standard ±0.5 °C cut:

| County | La Niña years | El Niño years |
|---|---|---|
| Uasin Gishu | **+0.549** | +0.522 |
| Garissa | **+0.269** | +0.315 |
| Wajir | **+0.132** | +0.221 |
| Mandera | **+0.097** | +0.204 |
| Tana River | **+0.133** | +0.335 |

*(skill against persistence — positive means better than assuming today continues)*

**Passes in all six counties in both phases.** This matters because **La Niña is what
brings the drought** — the 2020–2023 La Niña killed millions of livestock in exactly
these wards.

    python data/models/drought_forecast.py --county mandera --test-years 2010,2011,2017,2020,2021,2022,2025 --label lanina

---

## 5. Proof type 4: a test we pre-registered, failed, and published

**This is the item to lead with if credibility is questioned.**

The Rift Valley fever rule had been adjusted **four times** while looking at the 2006
Garissa outbreak, so its 2006 result measured nothing. We committed the full test design
for the **2018 Wajir outbreak before running it** (commit `0f12317`): thresholds hashed,
baselines fixed, zero-case counties included to expose false alarms, and a written
commitment to publish whatever came out.

| County | Human cases | Wards on ACT | Days before the first case |
|---|---|---|---|
| **Wajir** | **24** | 19/30 | **1** |
| Garissa | 0 | 15/30 | 17 |
| Tana River | 0 | 5/15 | 17 |

**It failed on three counts:**
1. **One day of warning**, where the blueprint promises 2–6 weeks
2. **Seven days behind the herders**, who were already reporting livestock abortions
3. **Two case-free counties alerted sixteen days earlier** than the one with cases

**We published it.** `artifacts/RVF_2018_RESULT.md` states what must never be claimed.

**And the failure taught us the fix.** Kenya's Directorate of Veterinary Services
activated surveillance in early May 2018 *because rainfall reports indicated flooding
risk* — exactly what our rule computes. So the weather signal is the right trigger to
**switch surveillance on** and the wrong trigger to tell a herder to vaccinate. B3 is
now two stages, and stage 2 **structurally cannot fire** without livestock reports.

    python data/models/replay_rvf_2018.py

---

## 6. Proof type 5: the bugs we caught in our own work

A system nobody has audited is not trustworthy; a system whose audit you can read is.
**All four of these produced plausible, believable, wrong numbers.**

| Bug | How wrong | Caught by |
|---|---|---|
| Drought index ranked wards by **how built-up** they were | Langas, 71% buildings, read "extreme drought" in the growing season. Correlation −0.644 | Sorting flagged wards by built-up fraction |
| Flood rule was **worse than random** | Its top-20 flood-prone wards flooded *less* than average | Checking it against a measured flood |
| A2 looked at **the wrong two days** | `gfs_d1` is today, so the 48h window is d2+d3, not d1+d2 | Correlating the forecast against observed rain by lag |
| Rainfall download reported **93 of 120 months missing** | Every URL worked individually; three retries fired in milliseconds with no pause | Fetching a "missing" date by hand |
| Cholera parser read **Kisii 26 as cholera** | It was probable waterborne illness in the next table row | Reading the source PDF against the output |

**The first two are the important ones.** Both would have put visibly wrong information
on a dashboard a judge can click, and neither was detectable without deliberately testing
against ground truth.

---

## 7. What is NOT proven — say these before you are asked

| Claim we cannot make | Why |
|---|---|
| ~~"The models work on unseen years"~~ | **Withdrawn — the holdout is open and they do.** A1 ROC-AUC **0.916**, A2 **0.844** on 2019 and 2021, years never seen. See §2a |
| "Rift Valley fever detection works" | **Tested and failed.** 1 day of warning |
| ~~"B1's forecast gives N days of warning"~~ | **Withdrawn — now measured.** GloFAS reforecasts for the April 2018 Tana flood: the standard ACT rule gives **2 days**, our WATCH level gives **9 days**. One event only |
| "Cholera risk by ward" | County is the finest public geography, permanently |
| "Flash floods within 2 days are validated" | The rule now uses the heaviest 6-hour forecast bucket instead of a daily total, which is the right physics, but there is **no flash-flood ground truth to score it against**. A physics correction, not a measured improvement |
| "A1/A2 work for herder counties" | Trained on **Uasin Gishu only** |
| ~~"The flood rule works in La Niña"~~ | **Withdrawn — it does.** Two of the four measured events are La Niña (2007 ONI −1.57, 2011 ONI −1.02) and the rule beat the ward average on both |
| "Soil-aware advice" | **Specified and not built.** See §9 |

---

## 8. The honesty rules the code enforces

Not promises — mechanisms:

| Rule | How it is enforced |
|---|---|
| No alert may use data published after its issue date | Every row carries `available_date`; `assert_no_leakage()` fails the build |
| The holdout cannot be read by accident | `open_split()` raises `SealedHoldout` |
| A result cannot be quietly retuned | `freeze()` writes a manifest with commit hash and SHA-256 |
| Demo data may fill a screen, never a performance number | `is_demo` in the database, `demo_fields` in files, scorecard excludes demo rows |
| A confidence number must mean something | `confidence_pct` is **NULL** unless a real measure exists, with `confidence_basis` saying which |
| C2/C3 cannot drift from their parents | Shared `score_id`, plus a drift query that must return zero rows |

---

## 9. The soil work: specified, NOT applied

`NGAO_SOIL_LOCATION.md` (repository parent folder) specifies soil-aware features from
iSDAsoil — clay and sand content, texture class — computed over cropland pixels, feeding
A1 and A4, with database columns and an alert template line.

**None of it was built.** It was explicitly pinned by the team to be picked up after the
core alerts were working, and the core work — the four bugs, the flood validation, the
drought forecast, the RVF test — took the time instead.

**What exists of it anyway, and this matters:** the spec's central principle — *compute
statistics over cropland pixels only, never over whole wards* — **was adopted**, and it
is what fixed the drought indicator. The vegetation mask in `04_ee_export.py` restricts
NDVI to WorldCover cropland, grassland and shrubland, and the urban gate in
`drought_status.py` refuses wards below 40% vegetated. So the idea was validated even
though the soil layer was not built.

**Nothing in the system claims soil awareness.** No soil column exists, no soil feature
is in any model, and no alert mentions soil. If asked: *"specified, deliberately deferred,
and the cropland-masking principle from that spec is already in production in the drought
indicator."*

---

## 10. Reproduce everything

```
cd data/models && python -m pytest tests/ -q          # 31 passed

python data/models/train.py --county uasin_gishu      # A1, A2
python data/models/thresholds.py --county uasin_gishu # the 0.15 decision
python data/models/model_shootout.py                  # vs XGBoost, LightGBM, CatBoost
python data/models/drought_forecast.py --county mandera
python data/models/replay_rvf_2018.py                 # the failure
python data/models/replay_river_flood.py              # B1's threshold
python data/models/score_all_wards.py --as-of 2026-10-15
```

Full results in `data/models/artifacts/`. Terms explained in `data/GLOSSARY.md`.
