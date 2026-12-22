# Model backlog — fourteen things that could be built, and what each one needs

**Written for: Trevor, and whoever picks this up — to decide what to build next.**

> **CORRECTION, 22 December 2026.** The A1 and A2 accuracy figures in this document were
> superseded. Eight of 31 wards had no rainfall record and the labels were reading that
> silence as "no event", which inflated both models; A2 then failed a newly sealed season.
> This document is kept as written. The corrected figures and the measurements are in
> [`docs/ACCURACY_CORRECTION.md`](ACCURACY_CORRECTION.md).

Ngao ships three trained models and five published formulas. This is the list of what
else is possible with the equations, the data on disk, and the system's own output.

Every entry states what it predicts, what goes in, where the labels come from, and
whether the data exists **today**. Data availability was checked against the repository
and the live database on 19 October 2026, not from memory. Where a headline number is
misleading, the entry says so rather than quoting it.

---

## What is actually on disk

Confirmed by inspection, not assumed.

| Asset | Coverage | Depth | Rows |
|:--|:--|:--|--:|
| GFS forecasts | 6 counties | 2017–2026, 5 runs/day | 9 files/county |
| MODIS NDVI, masked | 7 counties | **2001–2026** | 7 files/county |
| CHIRPS rainfall | 5 counties | 1981–2026 | 5 files/county |
| ERA5-Land | 4 counties | daily | 1–2 files |
| GloFAS discharge | Garissa + 3 | incl. 1984–2007 reanalysis | 4 files |
| Static terrain | 6 counties | HAND, JRC water, WorldCover, WorldPop | 1 file/county |
| **GFD flood labels** | **171 wards** | **2002–2018, 32 events** | **5,472** |
| DHS WASH | Kenya | water and sanitation by county | 2 files |
| Cholera bulletins | — | 52 WHO PDFs, 2023–2026 | — |

**Empty, and each one matters:**

| Table | Rows | What its emptiness costs |
|:--|--:|:--|
| `ward_features_daily` | 0 | the SQL scoring view has nothing to score |
| `messages` | 0 | no reach, delivery or cost data |
| `outcomes` | 0 | **the scorecard cannot exist** |
| `reports` | 1 | B3 stage 2 cannot fire |

---

## A note on the flood labels, because the headline number lies

`gfd_kenya_ward_event_labels.csv` holds **5,472 rows across 32 events and 171 wards**,
which sounds like the flood-model problem is solved. It is not, and the reason is worth
stating before anyone builds on it:

| | |
|:--|--:|
| ward-event rows | 5,472 |
| **ward-events with more than 1% of the ward flooded** | **31** |
| ward-events above 5% | 2 |
| maximum flooded share anywhere | 0.168 |
| events overlapping the GFS archive (2017+) | **3** |

So there are 32 events but only about **31 positive examples**, and only **3 events** have
forecast data to predict *from*. The rest of the rows are near-zero: real measurements
that a flood did not reach that ward.

That is enough to **rank** wards and to **validate**, which is what A4 already uses it
for. It is not enough to **train a forecasting model**. Anyone quoting "5,472 labels"
without this paragraph will build something that cannot work.

---

# The fourteen

Grouped by what unblocks them.

---

## Group 1 — No labels needed at all

The entire labels problem is a property of *supervised* learning. These sidestep it.

### 1. Ward typology

| | |
|:--|:--|
| **Predicts** | which wards behave alike |
| **Inputs** | flood susceptibility · VCI volatility · mean EMC gap · RVF habitat · cholera conditions · carrying capacity · HAND · land-cover fractions |
| **Method** | k-means or hierarchical clustering, 4–6 clusters |
| **Labels** | **none** |
| **Data** | **all present**, 196 wards |

**Why it matters more than it looks.** The single biggest limitation in this project is
that calibration exists for **one county**. A1 and A2 are fitted on Uasin Gishu and the
dashboard says so on every row.

If wards cluster into five types, a model fitted where data exists can be applied to a
ward of the same type where it does not — with an honest caveat attached, rather than a
blanket refusal or a silent extrapolation. It converts "we have no basis here" into "this
ward resembles wards where we do, and here is how closely."

**Build cost:** an afternoon. **Risk:** clusters that are geographically obvious and add
nothing. Test by checking whether cluster membership predicts anything VCI does not.

---

### 2. Equation disagreement detector

| | |
|:--|:--|
| **Predicts** | where the equations contradict each other |
| **Inputs** | every equation output for the same ward-day |
| **Method** | rule-based consistency checks, or an isolation forest |
| **Labels** | **none** |
| **Data** | **all present** |

**What it would flag:**

- high VCI *and* high drought score
- flood-prone terrain *and* near-zero flood risk during heavy rain
- aflatoxin risk in a ward with almost no cropland
- RVF habitat score high where HAND says there is no low ground

**Why this one earns its place.** Every bug in `docs/ENGINEERING_RECORD.md` was found by
a person looking. The drought index that ranked wards by how built-up they were
(correlation −0.773) would have been caught automatically by a check asking *why is a
66%-built-up ward scoring as prime drought risk*.

This is a model that watches the other models. For a system that sends instructions to
people, that is not a luxury.

**Build cost:** small. **Dependency:** none.

---

### 3. Cross-hazard compound risk

| | |
|:--|:--|
| **Predicts** | wards facing several hazards at once |
| **Inputs** | A2 + A3 + A4 + B4 + C1 outputs together |
| **Labels** | none for the index; outcomes later |
| **Data** | **present** — 751 scored rows daily |

**The gap it fills.** Every alert is scored alone. Nothing in the system notices that a
ward sitting at WATCH on four hazards may need attention more than a ward at ACT on one.
An officer with twelve wards and one vehicle has no way to see that today.

**The trap.** Adding probabilities is wrong — they are not independent, and a flood and a
cholera alert in the same ward share a cause. Any combination has to be stated as a
**ranking**, not as a joint probability, unless the dependence is modelled.

---

## Group 2 — Labels the system generates itself

These need no new fieldwork. The label is something we already compute or will produce.

### 4. Surrogate for the slow rules

| | |
|:--|:--|
| **Predicts** | what the RVF rule will say in 21 days |
| **Inputs** | GFS forecast · MODIS NDVI now · soil moisture · habitat |
| **Labels** | **the rule's own output**, once CHIRPS lands |
| **Data** | **present** — thousands of ward-composites |

**The problem it solves.** B3 needs 30-day rainfall from CHIRPS, and final CHIRPS
publishes about **three weeks late** — `RAIN_LAG_DAYS = 21` in `rules.py`. So B3 is
structurally three weeks behind reality, and that lag is a large part of why the 2018
replay arrived after the first human case rather than before it.

**Why it works without outbreak labels.** You are not learning *does RVF happen* — that
needs outbreaks, and there is one. You are learning *what will Anyamba's rule conclude*,
and that label exists for every ward-composite in the archive. Thousands of them.

**This is model distillation**: training a fast model to imitate a slow one. The
surrogate can never be more accurate than the rule it imitates — but it can be **three
weeks earlier**, and for a vaccination decision that is the entire value.

**Honest limit.** It inherits every weakness of the rule, including the one the 2018 test
exposed. A faster wrong answer is still wrong. It should be presented as "the rule, early"
and never as an improvement on the rule.

---

### 5. Days-to-safe-moisture

| | |
|:--|:--|
| **Predicts** | how many days until grain reaches 13% |
| **Inputs** | Henderson EMC across the forecast · current moisture · rain interruptions |
| **Labels** | computed from the equation over the horizon |
| **Data** | **present** — ~42,000 ward-days |

**Why a number beats a yes.** A1 says *there is a dry window*. A farmer deciding whether
to book a dryer, hire labour or wait needs *four days* or *nine days*. Those are different
decisions, and a binary alert cannot express either.

**Related, and already measured.** A variant of this was tested on 18 October: a label
asking whether the air can hold maize at or below 13% for three straight days. It reached
**ROC-AUC 0.944**, and agrees with A1's rain-based label on only **45.2%** of ward-days —
they disagree on 23,340. See `docs/WHY_THESE_MODELS.md` §7. A regression on *days* is the
natural next form of the same idea.

---

### 6. Alert load forecast

| | |
|:--|:--|
| **Predicts** | how many alerts will fire next week, per county |
| **Inputs** | today's equation outputs across all wards · season · climatology |
| **Labels** | **`risk_scores` history — self-generating** |
| **Data** | present and growing daily |

**Who needs it.** Nobody currently knows whether Monday brings 20 alerts or 400. That
number determines the SMS budget, how many officers are needed on the approval queue, and
whether the weekly cap is about to bind. 490 alerts are pending approval right now with
no forecast of next week's load.

**Why it is easy.** The label writes itself every day the daily job runs. In a season it
has a few hundred county-days, which is modest but enough for a count model.

---

### 7. The self-improving loop

| | |
|:--|:--|
| **Predicts** | was this alert right? |
| **Inputs** | the alert · what the equations said · what happened after |
| **Labels** | **`outcomes` — currently 0 rows** |
| **Data** | **free, starts the moment alerts are sent and graded** |

**This is the most valuable entry in this document, and it costs nothing.**

Every alert sent is a free labelled example — *if* somebody records what happened. Send
500 alerts in a season and follow up on them, and you have 500 outcomes. For Rift Valley
fever that is **more labels in one season than exist in the entire published record**, and
RVF is the hazard most blocked by missing labels.

`outcomes` has a `hit` column, a `lead_days` column and a foreign key to the alert.
`v_scorecard` already reads it. The table has been empty since it was created.

**What it unlocks, in order:** the live scorecard · hit rate and false-alarm rate · per-ward
calibration · and eventually a trained B3.

> Every day this table stays empty is labels that cannot be recovered later.

---

## Group 3 — Data already on disk and not yet used

### 8. GFS forecast-skill model

| | |
|:--|:--|
| **Predicts** | how wrong GFS will be, for this ward, lead time and season |
| **Inputs** | GFS forecast · lead day · season · terrain · ward |
| **Labels** | CHIRPS observed rainfall |
| **Data** | **9 years × 5 runs/day × every ward — hundreds of thousands of pairs** |

**This is the largest unexploited dataset in the repository.** Nine years of
forecast-against-truth pairs, already downloaded, used so far only as model inputs and
never to study the forecast itself.

**What it would reveal.** Forecast error is not uniform. It varies by lead time, by
season, and by terrain — GFS is typically worse over complex topography and at the onset
of a rainy season. Knowing *where and when* it is biased is a finding in its own right.

---

### 9. Bias-corrected rainfall

| | |
|:--|:--|
| **Predicts** | true rainfall, from forecast rainfall |
| **Inputs** | raw GFS · the skill model above · terrain |
| **Labels** | CHIRPS |
| **Data** | **present, same as #8** |

**Why it is the highest-leverage model here.** Every alert that uses rain — A1, A2, A4,
B2 and the aflatoxin chain — consumes raw GFS. Correct it once and **all of them improve
simultaneously**, without touching a single alert's own logic.

**The catch.** Correcting a forecast is a known way to accidentally leak: the correction
must be fitted on past data only and applied forward, and `available_date` has to govern
it exactly as it governs everything else. Done carelessly this produces a model that
looks superb in testing and is useless in the field.

---

### 10. Flood extent regression

| | |
|:--|:--|
| **Predicts** | share of a ward inundated |
| **Inputs** | flood susceptibility · antecedent rain · GloFAS · HAND · land cover |
| **Labels** | GFD ward-event labels |
| **Data** | **present but thin — read the warning above** |

5,472 rows, **31 of them positive**, and only **3 events** overlapping the forecast
archive. Enough to rank and to validate — which is what A4 already does with them.
**Not enough to train a forecaster.**

**What would change that:** Sentinel-1 radar flood mapping from 2014 onward would add
events at ward resolution. That is a processing job, not a data-collection one, and it is
the realistic path to making this entry live.

---

### 11. NDVI recovery-rate model

| | |
|:--|:--|
| **Predicts** | how fast a ward greens after rain |
| **Inputs** | rain pulse size · VCI before · terrain · land cover · soil |
| **Labels** | **25 years of MODIS NDVI** |
| **Data** | **present, 2001–2026, all seven counties** |

**Why a herder cares.** Two wards at the same VCI today are not the same place. One
recovers in two weeks after rain; the other takes six. That difference *is* rangeland
resilience, and it decides where a herd should be sent — but nothing in the system
currently measures it.

**Why it is well-posed.** The label is derived from a long, dense, instrument-measured
series. No human reporting, no surveillance bias, 25 years deep. Of all the unbuilt
models here, this has the cleanest data.

---

## Group 4 — Equation chains

### 12. Aflatoxin pathway model

| | |
|:--|:--|
| **Predicts** | probability the whole contamination pathway completes |
| **Inputs** | A2 rain → Henderson EMC stays high → water activity > 0.85 → time above threshold |
| **Labels** | none directly; the chain can be scored against A3's class |
| **Data** | present for the chain; **zero** measured ppb |

**The gap in A3 today.** A3 looks at today's air. Aflatoxin is a **process over weeks** —
grain gets wet, stays wet, and *Aspergillus* has time to grow and produce toxin. A single
day's water activity does not capture duration, and duration is what matters.

**What it still cannot do.** Without measured ppb it can only produce a better *ordering*
of risk, never a predicted concentration. It would remain a class, as A3 is.

---

### 13. RVF habitat-rainfall interaction

| | |
|:--|:--|
| **Predicts** | a better-weighted stage-1 RVF score |
| **Inputs** | HAND · JRC water occurrence · Anyamba rain term · NDVI persistence |
| **Labels** | the rule's own output, as in #4 |
| **Data** | present |

B3 currently multiplies habitat in as a fixed amplifier, with weights of 0.55 vegetation
and 0.45 rain **chosen by us**. Whether that is the right shape is untested. A model fitted
on the rule's own output across thousands of ward-composites could at least say whether
the relationship is linear.

**Caveat worth repeating.** This improves agreement with the rule, not with reality. The
rule failed its 2018 test. Fitting to it more precisely is not validation.

---

### 14. Grain value-at-risk

| | |
|:--|:--|
| **Predicts** | KES at risk in this ward, this week |
| **Inputs** | weight-after-drying eq · bags estimated · A2 probability · aflatoxin class · distance to dryer |
| **Labels** | none needed — it is a calculation |
| **Data** | **partly missing**: bag estimates per ward |

**Why it is the commercially important one.** Ngao currently sells probabilities. An
insurer, a lender or a miller prices in **shillings**. "This ward has a 0.87 probability of
heavy rain" is an input to their model; "KES 2.3 million of maize is exposed this week" is
an output they can act on.

**What is missing and how to get it.** `farms.est_bags` exists in the schema and is empty.
The USSD registration flow could ask one extra question — *how many bags do you expect?* —
and the number would accumulate from the people who benefit from it. Market prices are
available free from KAMIS and are not currently collected.

---

# Ranked

By value divided by effort, with data status as the deciding factor.

| | Model | Labels | Data today | Build |
|--:|:--|:--|:--|:--|
| **1** | #7 self-improving loop | self-generating | **free — switch it on** | small |
| **2** | #9 bias-corrected rainfall | CHIRPS | **9 years, present** | medium |
| **3** | #11 NDVI recovery rate | MODIS | **25 years, present** | medium |
| **4** | #4 surrogate for slow rules | rule output | present | medium |
| **5** | #1 ward typology | **none** | present | small |
| **6** | #2 disagreement detector | **none** | present | small |
| **7** | #5 days-to-safe-moisture | equation | present | small |
| **8** | #8 GFS skill model | CHIRPS | present | medium |
| **9** | #6 alert load forecast | own history | growing | small |
| **10** | #3 compound risk | none | present | small |
| **11** | #14 value-at-risk | n/a | **needs bag data** | small |
| **12** | #13 RVF interaction | rule output | present | medium |
| **13** | #12 aflatoxin pathway | none | present | medium |
| **14** | #10 flood extent | GFD | **too thin — see warning** | blocked |

---

# What this list says about the project

**Ten of the fourteen can be started today** with data already on disk or labels the
system generates for itself. Only one is genuinely blocked by missing measurement.

**The two most valuable entries need no new modelling at all.** #7 needs a table to stop
being empty. #9 needs nine years of data that have been sitting unused to be pointed at
the forecast instead of through it.

**And the pattern from `WHY_THESE_MODELS.md` holds here too:** the models that work do not
try to predict nature from nothing. They predict what a rule will say, or how a satellite
series behaves, or how wrong a forecast was — things we already have thousands of
observations of.

Predicting cholera from six county-years was never a modelling problem. It was a counting
problem, and no amount of cleverness fixes a count.
