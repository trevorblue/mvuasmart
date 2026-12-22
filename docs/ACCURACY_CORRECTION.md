# Correction: the published A1 and A2 accuracy figures were inflated

**Written for: anyone who has quoted a Ngao accuracy number, and anyone about to.**

**Date: 22 December 2026.** This supersedes every A1 and A2 figure published before it,
including those in `README.md`, `DELIVERY.md`, `EVIDENCE.md`, `PITCH_REPORT.md`,
`docs/ENGINEERING_RECORD.md` and the dashboard's Proof page. Those documents are left as
they were written and carry a notice pointing here, because a corrected number with the
old one deleted is a weaker record than both side by side.

---

## The short version

| | Published before | Measured now |
|:--|--:|--:|
| A1 dry window, cross-validation | ROC-AUC 0.948 | **0.860** |
| A1, sealed season | 0.916 (2019 + 2021) | **0.810** (2026) |
| A2 heavy rain, cross-validation | 0.867 | **0.821** |
| A2, sealed season | 0.844 (2019 + 2021) | **0.664, and it FAILED** |

Two separate things went wrong. The first inflated both models. The second is a real
failure of A2 that the first was hiding.

---

## Fault 1: missing rainfall was being read as "no event"

Eight of the 31 Uasin Gishu wards had **no CHIRPS rainfall record at all** — not sparse,
not patchy: every single day blank, across the whole 2017-2026 archive.

```
27002 Cheptiret/Kipchamo   27003 Huruma     27005 Kapkures   27006 Kapsaos
27007 Kapsoya              27010 Kimumu     27011 Kipkenyo   27015 Langas
```

The cause was in `data/pipelines/02_chirps.py`. It rasterises ward polygons once per grid
and reduces each day's array by index, which is fast and correct for large wards, but a
ward that contains no CHIRPS pixel *centre* gets no cells at all and silently yields
nothing. Seven of the eight are small Eldoret-area wards; Cheptiret/Kipchamo at 139 km²
is not small, so size alone was not the test. Nothing in the pipeline reported it.

The labels then turned that silence into a negative. Both label functions compared rain
with a threshold, and a comparison against `NaN` is `False`:

```python
dry = (rain < DRY_DAY_MM).astype(float)          # NaN < 2.0  ->  False  ->  0.0
out = np.maximum(out, (rain.shift(-lead) > HEAVY_MM).astype(float))
```

So those wards were taught that no dry window and no heavy rain ever happened:
**11,168 of 43,276 training rows, 26% of the training set, carried fabricated answers.**
Their week-of-year climatology came out at exactly zero, which also made the baseline the
models are scored against artificially easy to beat.

### How much of the headline this explains

Re-scoring the predictions frozen on 16 October 2026 — **no refit, no reopening, the same
hashed prediction file** — split by whether a ward had real rainfall:

| | n | A1 ROC-AUC | A2 ROC-AUC |
|:--|--:|--:|--:|
| As published, all 31 wards | 9,486 | 0.916 | 0.844 |
| The 23 wards with real rainfall | 7,038 | **0.783** | **0.796** |

The eight fabricated wards were supplying easy, always-negative rows that any model gets
right, and they lifted the published figure by about 0.13 for A1.

### The fix

1. **Rainfall re-extracted for all 31 wards through Earth Engine**, whose
   `reduceRegions` is area-weighted and does not depend on a pixel centre landing inside
   the polygon. Ten years, 2017-2026, written as `raw_chirps_daily_ee_<year>.csv`
   alongside the originals; the loaders keep one row per ward-day and prefer the newer
   file. The refilled wards show 1,200-1,900 mm a year against 1,270-2,010 mm in the
   other 23, which is the expected small shortfall for the lower, more built-up wards
   rather than a suspicious match.
2. **Missing rain now labels as unknown.** `dry_window_label` and `heavy_rain_label`
   return `1` where the record shows the event, `0` only where every day they depend on
   is known and shows no event, and `NaN` otherwise. Locked in by
   `test_missing_rain_is_unknown_and_never_a_negative_label`.
3. **A ward with no rainfall history now ABSTAINS** on A1 and A2 instead of being scored
   from the training median.

---

## Fault 2: A2 failed a season it had never seen

The first seal (2019 + 2021) was opened on 16 October 2026 and can never give an unbiased
estimate again, so a **new** season was sealed and opened once: the **2026 short rains**,
which no model had seen because the forecast archive stopped on 31 January 2026. The
protocol was unchanged — fit, calibrate, predict, hash, and only then read the answers.

| Sealed 2026 season | n | base rate | ROC-AUC | Brier skill | calibration gap |
|:--|--:|--:|--:|--:|--:|
| **A1** | 2,728 | 0.779 | **0.810** | **+0.282** | 0.006 |
| **A2** | 2,759 | 0.019 | **0.664** | **−0.702** | 0.079 |

**A1 passed.** Its Brier skill on a season it had never seen is higher than in
cross-validation, and its calibration gap is 0.006, so "78% sure" meant 78%.

**A2 failed.** A negative Brier skill means it was **worse than simply knowing what is
normal for the time of year**. The detail:

| 2026 | observed heavy rain | A2 predicted | climatology said |
|:--|--:|--:|--:|
| September | 0.006 | 0.070 | 0.057 |
| October | 0.036 | 0.097 | 0.067 |
| November | 0.013 | 0.130 | 0.053 |
| **Season** | **0.019** | **0.098** | 0.059 |

Heavy rain fell on 1.9% of ward-days, the lowest of any season in the record (the
training seasons run 2.7% to 10.6%), and A2 forecast 9.8%: **five times too high**, worst
in the month it was most wrong.

This is the project's own El Niño thesis arriving as a test. El Niño *suppresses* western
Kenyan rainfall, 2026 was an exceptionally dry short-rains season in Uasin Gishu, and the
heavy-rain alert cried wolf through it.

### Why, precisely

Two causes, one fixed and one not.

**Cause A, the calibration, now fixed.** The shipped isotonic calibration was fitted on
the single 2020 season, and 2020 had heavy rain on 8.3% of ward-days — the second wettest
of ten. A mapping learned on one season carries that season's base rate everywhere.
`leave_one_season_out()` already knew this; its own docstring says *"a heavy-rain year and
a dry year have different base rates, so one season's mapping is the wrong mapping for
another"*, and it holds back an inner season per fold for exactly that reason. The
**shipped** path did not follow its own advice.

Measured by nested leave-one-season-out on training seasons only, with 2026 never read
(`experiment_calibration_season.py`):

| A2, calibration fitted on | calibration gap | Brier skill | worst single season |
|:--|--:|--:|--:|
| 2020 alone (what shipped) | 0.0343 | +0.0164 | **−0.0459** |
| one inner season | 0.0116 | +0.0743 | +0.0187 |
| **pooled out-of-fold (now)** | **0.0002** | **+0.0805** | **+0.0062** |

A1 improves too, from +0.138 to +0.159, worst season +0.032 to +0.063. The pooled version
is ordinary cross-validated calibration and was chosen on training-season evidence — it
was **not** selected by trying options against 2026.

**Cause B, forecast skill, not fixed.** A2's *ranking* also collapsed: ROC-AUC 0.664 on
2026 against 0.821 in cross-validation. GFS forecast a normal amount of rain for that
season (>20 mm on 9.8% of ward-days, near its average) and far less fell. No calibration
repairs a forecast that cannot tell the days apart.

Re-running the fixed calibration against the already-opened 2026 season, **post hoc and
therefore not an unbiased test**, gives A2 −0.495 instead of −0.702. Better, still
negative.

### What A2 now says about itself

```
PARTLY VALIDATED: ROC-AUC 0.821 leave-one-season-out, but FAILED the sealed 2026
season (Brier skill -0.702, worse than climatology) because heavy rain fell on 1.9%
of ward-days and it predicted 9.8%. Do not rely on it in a suppressed-rainfall season.
```

That string is in `score_all_wards.py` and lands in the `validation` column of every A2
row, so it reaches every screen and every API response.

---

## What may and may not be claimed now

**May be claimed:**

- A1 is a calibrated ward-level dry-window forecast, **ROC-AUC 0.810 with Brier skill
  +0.282 on a sealed season it had never seen**, calibration gap 0.006.
- The system found this fault in its own flagship numbers, measured how much of the
  headline it explained, published the corrected figures, and kept the failure visible on
  every affected row.
- A2's ranking is useful in seasons when heavy rain is not rare.

**May not be claimed:**

- A1 0.948 or 0.916. Both are superseded.
- A2 0.867 or 0.844, and A2 must not be described as validated at all.
- Any unbiased figure for the **fixed** calibration. It has none until a new season opens.

---

## What happens next

| | |
|:--|:--|
| Next seal | the **2027 season block**, registered in `seasons.CURRENT_SEAL` before any of its data exists |
| Interim measure | prospective scoring: score every day, grade each prediction when CHIRPS lands about three weeks later, into the empty `outcomes` table |
| A2 proposal, untested | gate A2 on the seasonal outlook, or abstain when the lagged ensemble disagrees, so it stays quiet in a suppressed-rainfall season. **Must be tested on a sealed season before it is believed** |
| Pipeline | `02_chirps.py` still has the pixel-centre fault. Earth Engine extraction is the route used now; the local rasteriser needs an all-touched fallback and a coverage assertion |

### Reproducing all of it

```bash
python data/models/train.py --county uasin_gishu                    # the new CV numbers
python data/models/experiment_calibration_season.py                 # the calibration table
cat data/models/artifacts/holdout_v2_uasin_gishu_result.json        # the sealed 2026 result
```

The sealed seasons cannot be reopened: `check_frozen()` refuses a rerun whose predictions
differ from the hashed ones, and `open_split(..., "score", seal=...)` now requires that
specific seal's manifest rather than any manifest at all.
