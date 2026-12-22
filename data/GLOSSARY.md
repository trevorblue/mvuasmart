# Every term Ngao uses, in plain English

> **CORRECTION, 22 December 2026.** The A1 and A2 accuracy figures in this document were
> superseded. Eight of 31 wards had no rainfall record and the labels were reading that
> silence as "no event", which inflated both models; A2 then failed a newly sealed season.
> This document is kept as written. The corrected figures and the measurements are in
> [`docs/ACCURACY_CORRECTION.md`](docs/ACCURACY_CORRECTION.md).

Written because the numbers in the model reports are meaningless if the words are not.
No analogies. Each entry says what the thing is, and why it matters for Ngao.

---

## Words about how often something happens

### base rate
**How often the thing happens at all.**

Heavy rain over 20 mm falls on **3.7% of ward-days** in Uasin Gishu. That 3.7% is the
base rate.

**Why it matters:** it decides what a good score looks like. If a thing happens 3.7% of
the time, you can be "96.3% accurate" by always saying no and never warning anybody. So
accuracy is a useless measure for rare events, and the base rate is the first number you
need before judging any other.

It also explains why A2 cannot fire at the blueprint's 60%: an honest model almost never
reaches 60% confidence in something that happens 3.7% of the time, because saying so
would be a lie.

### climatology
**The long-run average for this place at this time of year.** Not "the average", but
"the average for this ward, in this week of the year".

**Why it matters:** it is the free forecast you must beat. Anyone can say "October is
usually wet in Garissa". A model only earns its place by doing better than that.

### persistence
**The forecast that says tomorrow will be like today.** Also free.

**Why it matters:** for slow-moving things like drought it is a strong competitor. If
Mandera's pasture has failed, it will probably still have failed in seven weeks. B4 had
to be measured against this, and in three counties it initially lost, which is why it
now blends with it.

---

## Words about whether a score is any good

### Brier score
**How wrong the probabilities are, on average.** Lower is better, 0 is perfect.

Say "70% chance of rain" and it rains: a little wrong, 0.3 off. Say 70% and it stays
dry: badly wrong, 0.7 off. The Brier score squares and averages those misses.

**Why it matters:** this is the one that decides the alert, because the alert fires on a
probability. A2 sends at 0.15. If the model says 0.15 when the truth is 0.40, the alert
is wrong even if the model ranks days perfectly.

### Brier skill, or skill score
**How much better than the free forecast.** A percentage.

`+0.085` means **8.5% less error than climatology**. `0` means no better. **A negative
number means worse than doing nothing**, which is where A2 sat at −0.128 before three
bugs were fixed.

### ROC-AUC
**How good the model is at putting dangerous days above safe days in a ranked list.**
0.5 is a coin flip, 1.0 is perfect.

A1 scores 0.948: hand it one dry-window day and one normal day, it picks the right one
95 times in 100.

**Why it matters, and why to distrust it:** it measures *order only*, never whether the
numbers are right. A model can score 0.95 and still say "80%" when the truth is 20%. It
also flatters rare events. It is the most impressive-looking and least decision-relevant
of the three. The gradient boosting models beat logistic regression on ROC-AUC and lost
on Brier, which is why they were not shipped.

### PR-AUC
**Like ROC-AUC, but it only cares about the rare thing.**

For heavy rain on 3.7% of days, PR-AUC asks: of the days you warned about, how many were
real, across every possible threshold. Harder to score well on, and more honest for rare
events.

### calibration
**Whether a stated probability is true in the long run.** If the model says 30% on a
hundred days, it should rain on about thirty of them.

**Why it matters:** uncalibrated probabilities make every threshold meaningless. This is
the most common way a model looks good and is useless.

### isotonic regression
**The method used to fix calibration.** It learns a mapping from "what the model said"
to "what actually happened", and applies it.

**The trap, which bit us:** it must be fitted on data the model did not train on, and
re-fitted for each fold. Fitting it once on a fixed season gave probabilities that did
not transfer between a wet year and a dry year. That was one of the three bugs that had
A2 scoring worse than nothing.

---

## Words about testing honestly

### leakage
**Letting the model see information that would not have existed at the time.**

Example: final CHIRPS rainfall is published about three weeks late. Using today's CHIRPS
in today's forecast would make the model look excellent and be impossible to run live.

**Why it matters:** this is the commonest way a system scores brilliantly in testing and
fails in the field. Every row in Ngao carries an `available_date`, and nothing is used
before it.

### holdout, or sealed holdout
**Years locked away and never looked at, so there is one honest test left at the end.**

Uasin Gishu 2019 and 2021 are sealed. Every number quoted for A1 and A2 comes from years
the models learned from, which always flatters.

**Why it matters:** you only get to look once. After you look, every later decision is
contaminated, because you would be tempted to adjust something knowing the answer.

### leave-one-season-out, leave-one-year-out
**Train on all years but one, test on the one left out, repeat.**

**Why by season and not by random rows:** days inside one season are highly similar. A
random split would put Tuesday in training and Wednesday in testing, score beautifully,
and prove nothing. Splitting by season forces the model to generalise to a year it has
never seen.

It is also why "28,458 rows" is misleading. There are only about **nine effectively
independent seasons**, and that is why the tree models overfit.

### pre-registration
**Writing down the test design and committing it before running the test.**

Done for the 2018 RVF test, commit `0f12317`, because the 2006 result was worthless: the
rule had been adjusted four times while looking at 2006.

### tuning on the test set
**Adjusting a model until it scores well on the data you are supposed to be judging it
with.** The thing pre-registration prevents.

**What it cost us:** B3 looked excellent on 2006, 13 to 29 days of warning, and gave one
day on 2018, the first outbreak it met without the answer in hand. The gap between those
two numbers *is* the cost.

### ablation
**Removing one piece and re-measuring, to find out whether that piece was doing any
work.**

**Why it matters:** it is the only way to know. Ocean indices were added to B4 for a
sound reason and an ablation showed they *cost* skill, so they were removed. Without the
ablation the improvement would have been credited to the wrong change.

---

## Words about the alerts

### threshold
**The probability at which the alert actually sends.** A2 is 0.15.

### recall, or "catches"
**Of all the real events, how many did we warn about.** A2 catches 52% of heavy-rain
events at 0.15, and 3% at 0.60.

### precision, or "right when it fires"
**Of all the warnings sent, how many were real.** A2 is right about 25% of the time.

**Why 25% is acceptable here:** the two errors do not cost the same. A false alarm costs
a farmer a few minutes with a tarpaulin. A miss costs the harvest to mould and then
aflatoxin. Being wrong three times to catch one real storm is a good trade, and that is
what `MISS_COST_RATIO = 8.0` encodes.

### false alarm rate
**How often a warning is wrong.**

The sobering published example: Kenya's 2015–16 enhanced RVF surveillance covered 22
counties, took 10,958 reports, found 362 with disease signs, and **confirmed zero herds
in a laboratory**. A strong El Niño, a real warning, no outbreak.

---

## Words about the data

### VCI, VCI3M (Vegetation Condition Index)
**Where today's greenness sits between the lowest and highest ever recorded for this
ward at this time of year.** 0 is the worst ever seen, 100 the best. VCI3M is the
three-month average. Kenya's NDMA calls **below 35** a drought.

**The trap we hit:** if a ward has a long-term trend, from better farming or from
construction, it sits permanently at one end of its own range whatever the rain did. That
is why the drought index was ranking wards by how built-up they were, and why each ward's
trend is now removed first.

### NDVI
**The raw satellite greenness number.** 0 is bare soil or concrete, 0.8 a thick crop.
VCI is built from it.

### ONI (Oceanic Niño Index)
**The Pacific sea-surface temperature anomaly that defines El Niño and La Niña.** Above
+0.5 °C is El Niño, below −0.5 °C is La Niña. History back to 1950 is on disk.

### El Niño and La Niña
**The two swings of one Pacific Ocean cycle.** El Niño: the eastern Pacific warms.
La Niña: it cools. They push rainfall in roughly opposite directions.

**For Kenya's October–December short rains:** El Niño tends to bring more rain, La Niña
less. The 2020–2023 La Niña drought killed millions of livestock in exactly our herder
counties.

**For western Kenya's June–September season it is the other way round:** El Niño
*suppresses* those rains, which is why Uasin Gishu had a poor 2026 harvest while the east
faces floods.

### IOD, DMI (Indian Ocean Dipole)
**The same idea in the Indian Ocean**: the difference between western and eastern Indian
Ocean temperatures. For Kenya it matters *more* than El Niño. The team's seasonal model
measured DMI at +0.58 correlation with above-normal rainfall, against Niño 3.4 at +0.50.

### lagged ensemble
**Using several successive forecast runs of the same future day as if they were a
forecast ensemble.**

A real probability should be counted: run the forecast many times, see how many produce a
storm. We have only one GFS run, and the ensemble version GEFS is not in Earth Engine.
But the same 48 hours has already been forecast by each of the last five daily runs, and
all of them were published before today. Counting how many expect a 20 mm day gives a
genuine frequency instead of a single number dressed up as a probability.

This is the biggest single improvement to A2: Brier skill +0.054 to +0.085.

### syndromic surveillance
**Watching for symptoms rather than waiting for laboratory confirmation.** For Rift
Valley fever the symptoms are livestock abortions and deaths of young animals.

**Why it is the key to B3:** in 2018 those reports preceded the first human case by about
a week, while our weather signal trailed it by a week. It is the difference between a
system that warns and one that confirms.

### demo data, `is_demo`
**Invented values, labelled as invented.**

The rule in Ngao: **demo data may fill a screen; it may never produce a number anyone
quotes as performance.** Enforced in the database by `is_demo` on alerts and messages
with the scorecard view excluding those rows, and in files by a `demo_fields` column
naming every filled field.
