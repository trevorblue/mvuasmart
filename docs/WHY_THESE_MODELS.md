# Why some alerts are trained and others are not

**Written for: an engineer or judge asking why this project has three trained models and
five published formulas, and whether the formulas could have been models instead.**

The short answer is that a trained model needs past examples where the answer is already
known, and for five of these hazards those examples do not exist in useful numbers. The
long answer has a second part that is more interesting: for one of them, having more
examples would not help, because the examples themselves measure the wrong thing.

---

## 1. What training actually requires

To fit a model you need rows where the inputs and the outcome are both known. The number
of those rows is the ceiling on everything else: how confident the result can be, whether
it generalises, whether a calibration curve means anything.

The hazards here differ enormously on that single count.

| Alert | Labelled examples | Who measures the outcome | Trained? |
|:--|--:|:--|:--|
| A1 dry harvest window | **42,687** ward-days | rain gauge / CHIRPS | **yes** |
| A2 heavy rain, 48h | **42,687** ward-days | rain gauge / CHIRPS | **yes** |
| B4 drought, 48 days | **16,792** ward-composites | satellite NDVI | **yes** |
| A4 / B2 flooding | 4 events | satellite flood extent | no |
| B1 river flooding | 3 crossings | river gauge | no |
| A3 aflatoxin | **0** measurements | laboratory assay | no |
| B3 Rift Valley fever | 1 outbreak | **human reporting** | no |
| C1 cholera | a handful of county-years | **human reporting** | no |

Rain falls every day, so every day is a labelled example. An outbreak happens once in
several years. That asymmetry, not a preference for rules, is what produced the split.

---

## 2. The second problem, which only two alerts have

The table above has a column that matters as much as the count: **who measures the
outcome.**

- **An instrument measures it.** A rain gauge, a satellite, a river gauge. It records the
  same value whether or not anybody is paying attention.
- **A human reports it.** Cholera cases, livestock deaths. Now the record depends on
  somebody noticing, testing, and filing a return.

For the second kind, the outcome is partly a measure of **surveillance capacity**.

A county with a functioning laboratory reports more cholera than a county without one.
Train on reported cases and the model learns where the laboratories are, then presents
that as where the cholera is. **That is worse than not training**, because the output
carries the authority of a fitted model while encoding the wrong thing.

This is why `C1` ships with `probability` NULL on all 171 rows. It is an index that
**ranks** counties by how favourable conditions are. It is never a frequency, and the
code says so:

```
calibrated = "no"            on every row
probability = NULL           deliberately
validation = "UNCALIBRATED conditions index, county level only"
```

### The three categories this produces

| | Alerts | What would unlock it |
|:--|:--|:--|
| **Trained** | A1, A2, B4 | nothing; already done |
| **Waiting for data** | A4, B2, B1, A3 | more events, or a measurement campaign |
| **Structurally blocked** | C1, and partly B3 | nothing. More data measures the same bias |

The middle row is the important one. A4 and B1 have **clean** outcomes — a satellite sees
a flood whether or not anyone reported it, and a river gauge records a crossing with
nobody watching. They are short of events, not short of integrity. The 2019 and 2020 Tana
crossings exist and are untested; using them would move B1 out of this row.

A3 is the clearest case of all: aflatoxin is a laboratory number in parts per billion,
entirely unbiased, and **nobody has measured it here**. A sampling campaign across wards
at harvest would convert A3 from a formula into a model.

---

## 3. How the five were built instead

Each one combines measurable ingredients using a threshold from published work. Nothing
is learned; everything is cited.

### A4 and B2 — flooding

```
low        = is this ground low-lying?          JRC Global Surface Water history
rain_term  = forecast rain / 80 mm, capped      GFS
wet        = is the soil already saturated?     ERA5-Land
score      = combine(low, rain_term, wet)
ACT >= 0.60
```

The 5 m height-above-drainage rule is Nobre et al. 2011; the 40 mm per 6 hours used for
flash flooding is the flash-flood literature's figure, not ours.

**This one was tested after the fact.** The ward ranking was checked against three floods
it had never seen and got all three right. Not trained — but not unverified either.

### B1 — river flooding

```
ACT    > 30% of GloFAS ensemble members above the 5-year return level
WATCH  > 30% of members above 70% of that level
```

The 30% member share is GloFAS's own flagging rule. The 70% WATCH level is **ours**,
chosen from observed discharge: the Tana sits at 70% of its 5-year level for a median 45
days before crossing it. That choice is what turns two days of warning into nine.

### B3 — Rift Valley fever

```
rain well above normal     30-day rain >= 1.5x the ward's normal
then vegetation stays up   NDVI anomaly >= +0.10 held for 3 composites
times habitat              ward terrain that can hold water at all
```

Anyamba et al. 2002 / 2009 (PNAS). These thresholds were **frozen before the replay ran**
(`seasons.freeze()`), which is what made the 2018 test meaningful — and the test failed.

### A3 — aflatoxin

```
EMC = [ ln(1 - rh) / (-K (T + C)) ] ^ (1/N)        ASABE D245.6
K = 8.6541e-5, N = 1.8634, C = 49.810
risk class from water activity 0.80 / 0.85, 25-37 C  Temba 2021, Toxins 2020
```

A deterministic equation with published constants. There is no distribution to calibrate
even in principle, so A3 emits a **class**, never a predicted ppb.

### C1 — cholera

```
index = weighted sum of flooding, recent rain, water access,
        sanitation, population density
```

The weights are **ours**, and the document says so wherever they appear.

---

## 4. Could the formulas become regressions?

Yes in principle — nothing about them resists being fitted. The blocker is labels, and it
differs by alert.

| Alert | What a model would need | Realistic? |
|:--|:--|:--|
| **A4 / B2** | ~20+ flood events with satellite extent | Yes. The Global Flood Database has more; 4 are used here |
| **B1** | ~15+ gauge crossings | Yes. 2019 and 2020 are already downloaded and untested |
| **A3** | measured ppb per ward at harvest | Yes, with a sampling campaign. Clean outcome, zero of it |
| **B3** | several outbreaks with livestock confirmation | Hard. Outbreaks are rare **and** reporting is uneven |
| **C1** | cases per county per week | **No.** More of this data measures the same bias |

The honest ordering is that **four of the five are data-collection problems with a clear
path**, and one is not.

It is also worth saying what would be lost. A fitted flood model would learn the local
relationship between rain, terrain and inundation — probably better than Nobre's general
rule. It would also stop being transferable: the published rule works in a county we have
never seen, and a model fitted on four Kenyan floods would not.

---

## 5. The team's seasonal model, and what it shows

`ngao-seasonal-v3` (by Dennis Wambua) is the fourth trained model in this project, and it
is the clearest illustration of the argument above — because it has plenty of *rows* and
almost no *examples*.

| | |
|:--|:--|
| Question | will Oct-Dec rainfall exceed 125% of the 1991-2020 average? |
| Inputs | 6 ocean indices: western and eastern Indian Ocean SST, the Dipole, Nino 3.4, 850 hPa zonal wind, sea-level pressure gradient |
| Labels | CHIRPS v2.0 1981-2025, GPCC 1951-1980 |
| Geography | 6 regions covering 1,452 wards |
| Issued | once, end of September |
| Result | **ROC-AUC 0.774, 90% CI 0.43 to 0.90** |

### The limitation, in its own words

> *"All wards in a season move together, so the 2016-2025 test is effectively 10 seasons:
> the AUC confidence interval is wide and gains over simpler models are directional, not
> proven. June-September ocean conditions did not explain the wet seasons of 2020, 2022,
> 2024 and 2025. Decision support next to the official KMD / ICPAC outlook, not a
> replacement."*

That caveat is unusually honest and should be read before the headline.

### Why the interval is so wide

The test set looks large — 1,452 wards over 10 years is 14,520 rows. It is not 14,520
examples. **If 2019 was wet, it was wet everywhere**, so the wards are not independent
and the effective sample size is the number of *seasons*: **ten**.

Ten observations cannot pin down an AUC. Hence 0.43 at the bottom of the interval, which
is worse than a coin toss.

This is the same arithmetic that governs B3 and C1, arriving from the other direction:
there, the rows are few and obviously so. Here the rows look plentiful and are not.

### Where it missed

| Year | Observed wet share | v3 predicted |
|--:|--:|--:|
| 2016 | 0.00 | 0.01 |
| 2017 | 0.04 | 0.11 |
| 2018 | 0.09 | 0.29 |
| **2019** | **1.00** | **0.80** |
| **2020** | **0.39** | **0.05** |
| 2021 | 0.01 | 0.04 |
| **2022** | **0.20** | **0.01** |
| **2023** | **0.71** | **0.80** |
| 2024 | 0.17 | 0.11 |
| 2025 | 0.09 | 0.01 |

It called the two El Nino seasons well — 2019 and 2023 — and missed 2020 and 2022
entirely. Its own caveat names those years. A model that works in one ocean phase and
not the other is a real limitation, and it is stated rather than averaged away.

---

## 6. How it compares with the models here

The comparison is not a contest. The two answer different questions at different scales,
and a farmer needs both: the season says whether to plant at all, the 48 hours says
whether to cover what has already been harvested.

| | seasonal v3 | A2 heavy rain | B4 drought |
|:--|:--|:--|:--|
| Question | will the season be wet? | will it rain hard in 48h? | will grazing fail in 48 days? |
| Geography | 6 regions | **1 ward** | **1 ward** |
| Issued | once a year | **every day** | every day |
| Effective examples | **~10 seasons** | 42,687 ward-days | 16,792 ward-composites |
| Headline | ROC-AUC 0.774 | ROC-AUC 0.867 | ROC-AUC 0.8892 |
| Uncertainty | **CI 0.43 - 0.90** | calibration gap **0.000** | beats climatology **and** persistence |
| Held-out test | 10 seasons | **sealed holdout, hashed before opening** | leave-one-year-out, both ENSO phases |
| Answers one of the 12 alerts | **no** | yes | yes |

Three differences are worth naming plainly.

1. **Resolution.** v3 cannot answer a ward-level question at any accuracy, because it does
   not resolve a ward or a day. That is a property of the design, not a flaw in the
   fitting.
2. **Effective sample size.** 42,687 against 10. This is the entire reason one carries a
   calibration gap of 0.000 and the other carries an interval spanning a coin toss.
3. **Test protocol.** A2's seasons were sealed before any model was fitted and the
   predictions were SHA-256 hashed before the answers were read. v3 was tested on held-out
   years, which is ordinary good practice, but nothing stopped a second look.

### What v3 does that nothing here does

It answers the planting question. None of the twelve alerts tells a farmer whether to
plant at all this season, and that is a real decision made once a year. It also drove the
only working pricing formula in the submitted system
(`premium = 4% + 6% x P(wet)`), which is a legitimate use.

---

## 7. What this means for the claims

- **Three models are fitted and tested**, and two of those were tested on seasons sealed
  before fitting began. Those numbers can be quoted.
- **Five alerts are published formulas.** They run, they are cited, and they say
  "UNVALIDATED" on every row. One of them — A4 — was additionally checked against three
  unseen floods and passed.
- **One alert cannot be calibrated at all**, and ships with an empty probability column
  rather than a number that would look better than it is.
- **The team's seasonal model is real work**, trained on real data, with an honestly
  reported interval that happens to be wide for a reason no amount of effort removes.

The defensible sentence is not "our models are better". It is: **three of these are
measured, five are cited, one refuses to answer, and every row says which.**

---

### Reproducing any of it

```bash
python data/models/train.py --county uasin_gishu        # A1, A2
python data/models/drought_forecast.py --county garissa # B4
python data/models/replay_rvf_2018.py                   # the B3 failure
python data/models/replay_b1_forecast_lead.py           # B1, 9 days vs 2
python data/models/model_shootout.py                    # why logistic regression
cat data/models/seasonal_v3/REPORT.md                   # v3's own scores
```

The sealed holdout cannot be rerun: `check_frozen()` refuses a rerun whose predictions
differ from the hashed ones.
