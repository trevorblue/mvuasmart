# How anyone forecasts a flood they have never seen

**Written for: Trevor, and anyone who has worried that Ngao cannot forecast rare hazards
because it has too few examples of them.**

**Status: confirmed, 22 December 2026.** An earlier draft of this document marked two
sections `[to confirm]`. Three research tasks have since reported and every claim below is
sourced or marked as an inference. The measured demonstration in section 7 was run on our
own data. Where the research contradicts or sharpens what the first draft said, the change
is stated rather than quietly corrected.

---

## The question, as it was put

> Machine learning needs many examples to learn a pattern. To predict floods, you need a
> substantial number of flood data points, so the model learns what a flood looks like.
> But all weather works that way. So how do meteorologists announce that tomorrow's chance
> of flooding is some particular number? Is that not a model? And if it is, is it not an
> index or a rule like the ones we built? How do they do it, and how can we use it?

The premise underneath it — that forecasting a rare event requires a training set of rare
events — is **false for the physics-based chain** and, it turns out, **true for one thing
we are not doing**. Both halves of that are useful.

---

## 1. The answer in one line

**Operational weather forecasting does not learn what a flood looks like. It solves
physics, and the flood falls out of the solution.**

A numerical weather prediction model is not a pattern recogniser. It is a simulation of the
atmosphere: an initial-value problem. It takes the current state — pressure, temperature,
humidity, wind in three dimensions, from satellites, balloons, aircraft, buoys and surface
stations — and integrates the equations of fluid motion and thermodynamics forward in time.

ECMWF's current configuration, for scale: **50+1 ensemble members at about 9 km out to day
15**, 100+1 members to day 46, **137 vertical levels**, a model top at 1 Pa, and a model
phase space of order **10⁹ dimensions**. Initial perturbations come from an ensemble of 50
perturbed analyses plus singular vectors; model uncertainty from **27 perturbed physics
elements**.

Nowhere in that is a catalogue of past floods. The equations do not know that a storm is a
once-in-a-century event, and they do not need to. That is precisely why a met service can
forecast a record-breaking event with no precedent in its archive: the physics has never
seen the event either.

---

## 2. Where the probability comes from

"A 70% chance of rain tomorrow" is not a frequency learned from how often it rained on
similar days in the past. The simulation is run **many times** — each with slightly
different starting conditions and physics, because neither is known exactly — and you
**count the members that produce the event**.

> The probability is a counted frequency over **simulations**, not over **history**.

**The cleanest illustration of this is ECMWF's Extreme Forecast Index.** It measures the
distance between today's ensemble distribution and **the model's own climate distribution**
— built from 11 members × 20 years × 9 start dates = **1,980 values**, refreshed twice
weekly, and running from −1 to +1.

So "this is unprecedented" is flagged by comparing simulations against **other
simulations**. The historical archive serves only as a yardstick, and the yardstick itself
is made of model output.

**This is what Ngao's lagged ensemble was reaching for.** The same 48 hours has already
been forecast five times by the last five daily runs, so counting how many expect a
heavy-rain day turns one deterministic forecast into a counted frequency. The instinct was
right; the ingredient was substituted. A real 31-member ensemble is free.

---

## 3. What *is* learned from data, and from what data

Here the paradox dissolves completely.

The raw simulation is biased and over- or under-confident, especially over the tropics, so
a statistical layer corrects it. That layer **is** fitted to historical data. But look at
what data:

> The correction is trained on **forecast-versus-observation pairs**, and there is one of
> those for **every day**.

**Some operational systems fit on a rolling 60-day window.** Sixty days — not sixty floods.
ECMWF's reforecast archive is 11-member ensembles over the past 20 years, about 400
perturbed members a week.

You do not need many floods to correct a rainfall forecast. You need many **days**. Every
day has rain or no rain, and every day the forecast was too wet or too dry. **The rare
event never has to appear in the training set at all.**

---

## 4. The four layers, and what kind of thing each one is

This answers the second half of the question — model, index or rule — and the answer is
**all three, in a stack**.

| Layer | What it is | Needs past events? | Ngao's equivalent |
|:--|:--|:--|:--|
| **1. Physics simulation** | Equations integrated forward from today's observed state | **No** | GFS and ECMWF, which we consume. We do not run this and should never try |
| **2. Ensemble** | The same simulation repeated with perturbed inputs; probability by counting members | **No** | The lagged ensemble today; GEFS's 31 members is the upgrade |
| **3. Statistical correction** | A fitted model mapping raw forecast to calibrated probability | **No — needs many days, not many events** | **A1 and A2 are exactly this** |
| **4. Decision threshold** | The level at which a warning is issued | No | A2 at 0.15, A1 at 0.69, B1's 30% member share |

Read layer 3 again. **A1 and A2 are a Model Output Statistics layer on a physics model.
That is what a national meteorological service runs.** We had been measuring them against
an imagined system that learns floods from a flood catalogue, which nobody has, because
nobody needs one.

### Where the worry was right after all

Your intuition applies exactly to the new AI weather models — the ones that *do* learn
weather from history.

A 2026 *Science Advances* study found AI models beat ECMWF's physics model on all cases,
**but the ranking reverses on record-breaking events**. GraphCast, Pangu-Weather and FuXi
underestimate both the frequency and intensity of records, **and the error grows with how
far the record is exceeded**. A corroborating review of 73 papers reached the same
conclusion, and a separate study found a model trained without strong cyclones fails on
unseen Category 5 storms.

ECMWF says it of their own operational AI system: during two named storms it underestimated
peak winds, and the training objective *"damps sharp fronts, narrow wind maxima, and
extremes"*. Their conclusion: *"the IFS remains essential for resolving the fine-scale
processes behind the most damaging storm winds."*

Two separable defects, which the literature tends to conflate: **smoothing** caused by the
training objective (fixable by changing the loss) and genuine **out-of-distribution
extrapolation failure** (not fixable that way).

**So the worry was sound. It just applies to the approach we are not using.** And the
configuration the review finds most consistently beneficial is **machine learning used to
post-process a physics model** — structurally what A1 and A2 are. One such system won
ECMWF's 2025 real-time sub-seasonal competition ahead of six operational centres and
ECMWF's own AI model.

*Caveat from the research: the Science Advances paper itself returned 403, so its figures
come via the review and a press release. Also, GEFS v13's operational status is
unconfirmed — v12 was still named operational in July 2026 — so do not assert v13 is live.*

---

## 5. The model / index / rule distinction is not a ladder

Our documents have treated "trained model" as the gold standard and "published rule" as the
compromise. **The evidence against that is stronger than expected.**

**WMO argued against the fitted model in print, for exactly our situation.** Their flash
flood guidance rejects distributed hydrological modelling at small scales, citing
*"increasing uncertainty associated with even the simulations (rather than predictions) of
distributed hydrological models **with decreasing catchment area** when operationally
available data are used."* That is ward scale.

**And they call their own central quantity an index, verbatim:** *"Flash Flood Guidance
then **is an index** that indicates how much rainfall is needed to overcome soil and
channel storage capacities."* It is deployed in 72 countries, including about 39 African
ones across three regional systems. **Kenya is in none of them.**

**The European Flood Awareness System's most consequential stage is three hand-set
numbers**: catchment ≥1000 km², ≥50% ensemble probability of exceeding the 5-year return
period, lead time day 2–7 — changed by committee between versions (2000→1000 km²,
30%→50%, a persistence criterion deleted).

**Impact-based forecasting is an index with a lookup table.** WMO-No. 1150: *"NMHSs and
NDMAs jointly develop a risk matrix."* The Met Office publishes the matrix inside every
warning. As the research put it: a fitted model cannot be shipped in a warning header.

**And the crux, for floods:** GloFAS was calibrated on **daily streamflow from 1,287
stations**, using Kling-Gupta Efficiency. v5 moved to a new objective over 5,230 global
discharge series. **No operational calibration protocol requires labelled flood events.**
The chain deliberately separates *simulate the hydrograph* (fittable, abundant target) from
*is this a flood* (a threshold, no labels needed).

> **Ngao's 3 models / 2 indices / 5 rules is, if anything, more model-heavy than the
> European system.**

The rules are not the compromise in the architecture. A published threshold transfers to a
county we have never visited; a model fitted on four Kenyan floods does not. **They are the
part that travels.**

---

## 6. Where our thresholds come from, and the method we were missing

B1 compares against a 5-year return level of 1045 m³/s. Where does a number like that come
from, with a record shorter than the return period?

**Now confirmed, from ECMWF's own documentation.** GloFAS fits **annual maxima** with a
**Gumbel distribution** using **L-moments** — explicitly not peaks-over-threshold and not
maximum likelihood. Version 5 uses annual maxima from 1980–2025, publishes 13 return
periods from 1.5 to 500 years, and publishes the two fitted parameters per pixel. The code
is open source.

Two caveats from ECMWF directly, and the first is Kenya-specific:

- An earlier version dropped dry years, so *"in dry regions (e.g. Sub-Saharan Africa…)
  v2.1 thresholds are substantially lower."*
- Reanalysis trends *"may be real climate change or artifacts of observation
  inhomogeneities… can bias extreme value estimates and flood warnings."*

### Two rules of thumb worth memorising

- **Do not extrapolate beyond about 2× your record length**, with a floor of 10 years
  before attempting frequency analysis at all. *Note that GloFAS itself breaks this by
  roughly 11×, publishing a 500-year level from 46 annual maxima.*
- **Do not estimate the shape parameter per site from a short record.** Across 15,137
  station records the GEV shape is distributed about **0.114 with standard deviation
  0.045**, 95% of it between 0.03 and 0.21. The authors' own recommendation is to use
  Gumbel, or GEV with the shape fixed at 0.114.

---

## 7. Measured on our own data

`data/models/experiment_return_levels.py`, run on Uasin Gishu: 31 wards, 9 complete years
of CHIRPS ward-mean daily rainfall.

### Per-ward fits fail, and the failure is the lesson

| | |
|:--|--:|
| Shape parameter across 31 wards | **−1.16 to +8.69** |
| 25-year return level, median | 79 mm/day |
| 25-year return level, **maximum** | **3.8 × 10¹¹ mm/day** |
| Wards giving a 25-year level above 200 mm | **4 of 31** |

Against a literature distribution centred on 0.114 with 95% inside [0.03, 0.21], a fitted
shape of **+8.69** is not a result — it is nine points failing to constrain a tail. This is
the empirical case for not doing it per ward.

### Pooling fixes it

Scaling each ward by its own mean annual maximum and pooling — the index-flood method:

| | |
|:--|--:|
| Station-years pooled | **279** |
| Pooled shape parameter | **−0.103** |
| 25-year return level across wards | **64 to 93 mm/day**, median 73 |

Growth curve, multiplied by a ward's own mean annual maximum: 2 yr ×0.98, 5 yr ×1.15,
10 yr ×1.25, 25 yr ×1.37.

### Two things the research corrects about that run

**First, how far 279 station-years actually reaches.** The operational target is the **5T
rule**: about 5× the return period in station-years, so 125 for a 25-year estimate, 250 for
50, **500 for 100**. Guidance notes uncertainty rising sharply below about 300
station-years. So of what the script printed:

- 25-year: comfortable.
- 50-year: marginal at best, and that is before discounting for dependence.
- **100-year: not supported.** The script now refuses to print it.

Worse, intersite dependence *"reduces the effective record length"*, and **no source
quantifies the discount**. Thirty-one wards in one county share weather, so the true
effective record is below 279. Across all 196 wards and a longer archive the nominal budget
(≈3,900 station-years) is comfortable; **the binding constraint is dependence, not count.**

**Second, our pooled shape of −0.103 disagrees with the literature's +0.114.** A negative
shape means a bounded tail; the literature says mildly heavy. The most likely explanation is
that we fitted **ward-mean areal** rainfall, and averaging over a ward smooths extremes,
while the 15,137-record study is **point station** rainfall. That is expected in direction
but the size is unverified, so it is an open question and is recorded as one. It also means
**our return levels are return levels of the CHIRPS ward mean and must never be quoted as
gauge statistics.**

### And what our thresholds actually are

| Threshold | What it is | Measured return period |
|:--|:--|:--|
| **20 mm/day** | A2's heavy-rain label | **1-in-1-year, in every ward** |
| **40 mm/day** | B2's flash-flood threshold | 1-in-1.1 years |
| **80 mm/day** | the A4/B2 rain normaliser | **median 1-in-80-year, range 1-in-6 to 1-in-773** |

Two findings there. A2's "heavy rain" is a **frequent** event, not an extreme one — which is
consistent with its 4% base rate and is fine, but should be described accurately. And the
80 mm normaliser sits **above a 1-in-80-year rainfall**, so the flood rules' rain term
almost never approaches its cap and operates only in its lowest range. **The same constant
is a 1-in-6-year event in one ward and 1-in-773 in another.**

---

## 8. What to do about it

### The concrete replacement for `rain / 80 mm, capped`

```
hazard = max over d in {1, 3, 5 days} of
             forecast_accumulation(d) / Q_ward(d, T)
```

where `Q_ward(d, T)` comes from a persisted **region × duration × return period** growth-factor
table multiplied by that ward's own index value. **The cap becomes unnecessary**, because
the ratio is already normalised to local climatology — which is the substantive fix, since
80 mm is unremarkable on the coast and extraordinary in Turkana.

**Use T = 2 or 5, not a rare return period.** Every anticipatory-action protocol found uses
**T = 5 years**:

| Programme | Trigger |
|:--|:--|
| Uganda (IFRC) | ≥60% probability of a **5-year** flood affecting >1,000 households |
| Bangladesh (OCHA) | ≥50% of a **1-in-5-year** level at Bahadurabad |
| Philippines | 70% probability at 72-hour lead |

**Selectivity comes from the probability threshold and the exposure condition, not from a
rare return period.** That is the opposite of the instinct to reach for 1-in-50.

And the decisive constraint on fitting: **the 31 flood labels should be used to choose `T`
and the probability cut — one or two free parameters — never to fit the distribution. The
3–4 river crossings cannot support any at-site extreme value analysis and must be
validation only.**

### The formal version of our own threshold reasoning

A2's threshold was chosen from "the cost of being wrong". The formal statement is the
**cost-loss ratio**: *take precautionary action if the forecast probability exceeds C/L*,
the cost of acting divided by the loss avoided. Averaged over all C/L it equals the Brier
skill score; extended over event thresholds too, it equals the CRPS skill score.

**This is more defensible than a threshold maximised on scarce labels, because C/L is a
property of the decision, not of the training set.** Honest caveat: no agency was found
deriving an operational threshold directly from a measured C/L — the European 50/40/30
figures are negotiated round numbers.

### Doing regional pooling properly

What the demonstration skipped, with the numbers:

- **Discordancy** `D_i`, critical value 3 for 15+ sites (2.491 at 10 sites, and criticised
  as unsatisfactory for small regions).
- **Heterogeneity** `H`: below 1 homogeneous, 1–2 ambiguous, 2 or above heterogeneous.
  Stricter practice rejects above 1.64.
- **Goodness of fit** `|Z|` ≤ 1.64 at 90%; choose the distribution with the smallest `|Z|`.
- Kappa simulation with at least 500 runs.

**Tooling, and this decides the stack:** R's `lmomRFA` implements the whole Hosking and
Wallis procedure — `regtst` for the D, H and Z statistics, `regfit`, `regsimq` for quantile
variability. **There is no Python equivalent.** Use Python with `rpy2` for the regional
layer. Pitfalls recorded: `scipy.stats.genextreme` parameterises with `c = −ξ` (we handled
this, but it is the commonest error); `lmoments3` renamed a key function in 1.0.1 so older
tutorials break; `pyextremes` confidence intervals are bootstrap, non-deterministic, and
need an `if __name__ == "__main__":` guard on Windows.

**One warning for the arid wards:** an Ethiopian regional study cautions that *"the index
flood method may overpredict quantiles in arid regions"*. That is Garissa, Wajir, Mandera
and Tana River.

### Where this would be new work

East African precedents exist and are all **discharge** studies in specific basins — Lake
Victoria, Athi, Narok, the Nile FRIEND project, two Ethiopian basins, Malawi, Botswana,
Tanzania. **No Kenya-wide or ward-scale regional *rainfall* frequency analysis was found.**
That is a genuine gap in the literature, and it is the gap Ngao's 196 wards sit in.

Also unverified and worth knowing: **no published uncertainty quantification exists on
GloFAS's own return levels** — they are distributed as point values with no stated caveats
on threshold reliability. And **no areal reduction factor curve exists for Kenya or East
Africa**, which is why fitting to ward-mean series directly is the right call rather than
converting point statistics.

### One thing not to do

**Do not fit per-ward trends for climate change.** The literature finds stationary methods
*"nearly always preferred"*, that structural uncertainty outweighs the predictive gain, and
that flexible non-stationary models yield *"spuriously high performance"*. Both approaches
are *"problematic at sites with short records"*. Test at region level, and only with a
shared physical covariate such as an ENSO or Indian Ocean Dipole index.

---

## 8b. Where each of these ideas actually goes in Ngao

The sections above explain the principle. This table says which file changes, so the
insight does not stay an interesting fact.

| # | The idea | Where it goes | What changes, concretely |
|:--|:--|:--|:--|
| 1 | **Probability by counting members** | `features.py`, `_lagged_ensemble()` | Replace the five-run lagged ensemble with the real 31-member GEFS. `ens_agree_gt20` stops being a share of five successive forecasts and becomes a share of 31 genuinely perturbed ones. **Directly addresses A2's weakest input.** |
| 2 | **Thresholds as return periods** | `rules.py`, `flood_risk()` | Replace `rain / 80 mm, capped` with `max over d in {1,3,5} of accumulation(d) / Q_ward(d, T)` at T = 2 or 5. The cap disappears, because the ratio is already normalised to local climatology. A4 and B2 both inherit it. |
| 3 | **Regional pooling across wards** | new, feeding `rules.py` | Persist a region × duration × return-period growth table plus a per-ward index value. This is what makes item 2 possible at all, since no single ward's record supports a tail. **It is also the only thing on this list that turns 196 wards into an asset rather than 196 small problems.** |
| 4 | **Re-derive the river return level** | `score_all_wards.py`, `score_river()` | `RETURN_LEVEL_5YR = {"garissa": 1045.0}` was computed on GloFAS v4, which stopped on 8 December. Recompute on v5 — the provider publishes the fitted parameters per pixel — or B1's rule is comparing against a number from a retired model. |
| 5 | **Cost-loss ratio** | `thresholds.py` | Formalise what that file already does by instinct. Act when the probability exceeds cost divided by loss avoided. Record the assumed C/L per alert, so the threshold is defensible as **a property of the decision rather than of the training set**. |
| 6 | **The model's own climate as the yardstick** | `features.py`, new feature | An Extreme Forecast Index-style term: how far today's forecast sits from the *forecast model's own* climate distribution for this ward and week. It says "unusual for here" without needing a rare observed event, and it is computable from the nine-year forecast archive already on disk. |
| 7 | **Regime awareness** | `train.py`, `EXTRA_FEATURES` | Add El Niño, Indian Ocean Dipole and Madden-Julian indices. A2 failed because it did not know which kind of season it was in. Three scalar series, free, weekly. |
| 8 | **Convergence of evidence** | `cholera_risk.py` | The US Drought Monitor blends semi-independent indicators with expert judgement and is still the authoritative US product. That is the defensible pattern for C1: **agreement across indicators substitutes for agreement with labels** where labels are scarce. Also fix the rain term, which is currently monotonic when Kenya's cholera-rainfall relationship is not. |
| 9 | **Score against climatology, not raw forecast** | `train.py`, `skill()` | Already mostly right — it uses a week-of-year climatology — but the reference must be stated prominently, and ideally widened to a 30-year day-of-year window. |
| 10 | **Base-rate-independent scores** | `evaluate.py`, `unseal_holdout.py` | Report EDI or SEDI per ward alongside ROC-AUC, so 171 wards with very different base rates can be compared honestly. |
| 11 | **Publish the warning matrix** | `standalone/db/02_alert_types.sql`, `p8_approvals.py` | Impact-based forecasting ships the decision matrix inside the warning. Ngao already stores thresholds per alert type; surfacing them on the approvals page and in the public record costs almost nothing and is what an auditor asks for. |

**The ordering, if only three can be done before January:** item 4 because B1 is comparing
against a retired model's number, item 7 because it is the documented fix for the one model
that failed, and item 3 because it unlocks item 2 and is the piece with no precedent in the
Kenyan literature.

---

## 9. What this does and does not excuse

It does **not** rescue A2. It failed a sealed season because the forecast underneath had
little skill that season and the calibration carried a wet year's base rate.

It does **not** make B3 validated. A satellite rule that fires across four counties on one
day has a resolution problem no ensemble counting repairs.

What it settles:

1. **We are not missing a technique.** There is no flood model trained on flood catalogues
   that we failed to build, because no such thing exists in operational practice.
2. **Our rules are the part of the system that can leave Uasin Gishu.**
3. **The real gaps are narrower than they looked**: a real ensemble instead of a lagged one,
   a regime indicator, and thresholds derived from a distribution's tail rather than chosen
   by hand.

And it adds two things to check that we had not thought to:

- **Are the three trained models fitted to abundant intermediate targets** (the professional
  pattern) **or directly to rare outcome labels** (the real methodological risk)? A1 and A2
  predict rainfall outcomes, which occur daily — so they are in the safe category. B4
  predicts a vegetation index crossing a threshold, also measured continuously. Good.
- **Is each index monotone in all its inputs?** There is a documented pathology where a
  warning level *decreases* as hazard likelihood increases. **C1 has a version of this**:
  Kenya's cholera-rainfall relationship is not one-directional — October–December rain
  raises risk, April–June rain lowers it, and the 2022 outbreak was drought-driven — while
  C1's rain term assumes more rain means more risk in every season.

---

## 10. How to say it

> "We do not train a model to recognise floods, and neither does anyone else. Nobody has a
> catalogue of hundred-year floods to learn from. A weather service solves the physics of
> the atmosphere forward from today's observations, runs it many times to get a probability
> by counting, and fits a statistical correction on everyday forecast-versus-observation
> pairs — of which there is one per day. The rare event comes from the physics, not from the
> statistics. Ngao is the correction-and-decision end of that chain, calibrated for Kenyan
> wards, which is the end nobody had built for a ward."

And if someone asks why five of the alerts are published rules rather than trained models:

> "For the same reason the World Meteorological Organization's own flash flood product is
> called an index, and the European flood system's warning stage is three numbers agreed by
> a committee. At small catchment scale WMO argues against the fitted model in print. A
> published threshold transfers to a county we have no data for; a model fitted on four
> Kenyan floods does not."

---

### Credit and provenance

The question in section 1 was asked by Trevor on 22 December 2026, and it is the reason
this document exists. `docs/WHY_THESE_MODELS.md` had correctly worked out *which* alerts
could be trained and why, but accepted the premise that the untrainable ones were therefore
second class. They are not.

Research notes, with full citations and the gaps each researcher could not close:
`research_notes/Forecasting rare events without rare data/` — `nwp_probability.md`,
`extreme_value_theory.md`, `operational_warning.md`.

Reproduce the measurements: `python data/models/experiment_return_levels.py --county uasin_gishu`
