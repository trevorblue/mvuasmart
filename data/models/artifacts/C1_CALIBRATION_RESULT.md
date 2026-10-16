# C1 cholera: the calibration test, and it fails

C1's conditions index had never been checked against cholera cases. Its weights were
read off the published mechanism — floods contaminate wells, standing water persists,
crowding spreads it — and never measured. This is the measurement.

## The test

The static layers were exported for **all 1,449 Kenyan wards across all 47 counties**,
which is what makes a real test possible: 16 counties named in the WHO cholera bulletins
for the 2022–23 outbreak against 31 that were not. A county-level index was built from
the terms that exist nationally (flood susceptibility from JRC surface water, and
population density from WorldPop) and scored against that outcome.

## The result

| | |
|---|---|
| **ROC-AUC** | **0.548** |
| PR-AUC | 0.385 |
| Base rate | 34.0% (16 of 47 counties) |
| Of the top 16 ranked, how many had cholera | **8** |

**0.5 is a coin flip. 0.548 is a coin flip.**

Ranking all 47 counties and taking the top 16 would be expected to catch about 5 by
chance; we caught 8. That is not nothing, but it is nowhere near a usable signal, and
with 47 counties it is well inside what random variation produces.

The top of the ranking shows the problem directly:

| rank | county | index | had cholera |
|---|---|---|---|
| 1 | Lamu | 0.5178 | no |
| 2 | Migori | 0.4335 | no |
| 3 | Turkana | 0.4283 | no |
| 4 | Siaya | 0.4219 | no |
| 5 | Nakuru | 0.4217 | **yes** |
| 6 | Marsabit | 0.4101 | **yes** |
| 7 | Homa Bay | 0.4095 | **yes** |
| 8 | Mombasa | 0.4089 | no |

**The four highest-ranked counties had no cholera.**

## Why it fails

1. **Cholera is a sanitation disease more than a flood-exposure disease.** Whether a
   county gets an outbreak depends on water treatment, latrine coverage, population
   movement and the health system — none of which is in our index, and none of which is
   visible from a satellite.
2. **The static index cannot use the rain term.** 30-day rainfall is in the live index
   but exists only for our seven counties, so the national test had to drop it. The full
   index may be slightly better, but rain is unlikely to rescue a 0.548.
3. **Standing water marks where water sits, not where people drink unsafely.** A
   pastoral county with many seasonal pans scores high and has few people exposed.

## What this means for C1

**C1 must not be presented as predicting cholera.** It does not. It is a conditions
index whose only measured property is that it is close to chance at the county level.

What it legitimately remains:

* A **description of standing water, flood exposure and crowding** per county, which is
  true and sourced.
* A carrier for the **outbreak history** flag, which is a fact from the WHO bulletins:
  Garissa, Tana River, Wajir and Mandera all appear in the 2022–23 outbreak.
* A reason to **pre-position supplies where cholera has previously established**, which
  rests on the history, not on our index.

`probability` stays NULL, which was already the case and is now justified by a
measurement rather than by caution.

## What would actually make C1 work

Not more satellite data. The missing variables are on the ground:

* **Water and sanitation coverage** per county — the WASH indicators in the Kenya
  Demographic and Health Survey and KNBS census.
* **Weekly case counts per county**, which the OEW bulletins carry but which we have
  only for a handful of weeks.
* **Health facility reporting rates**, because a county with no surveillance reports no
  cholera and looks clean.

With WASH coverage added, this becomes a real modelling problem rather than a guess.
Without it, the honest position is the one above.

## Reproduce

Static layers for all 47 counties are in `data/raw_exports/_kenya0*/`; the scored table
is `cholera_calibration_47counties.csv`.

---

# The attempted fix, and what it revealed

The diagnosis above said the missing variable was sanitation coverage. That was testable,
so it was tested.

## The data

**Kenya DHS 2022, through the free DHS Program API** — no key, county-level breakdown,
44 of 47 counties matched:

* `WS_TLET_H_IMP` — households with an improved toilet facility
* `WS_SRCE_H_IMP` — households with an improved drinking water source

Saved to `data/reference/wash/dhs_kenya_wash_2022.csv`.

## The result: it made things worse

| index | ROC-AUC | PR-AUC |
|---|---|---|
| flood + density only | **0.548** | 0.385 |
| sanitation gap alone | **0.436** | 0.376 |
| water gap alone | 0.465 | 0.426 |
| flood + density + WASH | **0.454** | 0.365 |

**Poor sanitation is anti-correlated with reported cholera.** That is epidemiologically
backwards, and the backwardness is the finding.

## Why: the outcome variable is contaminated

Counties **named** in the cholera bulletins, by improved-toilet coverage:

> Kiambu 93.1% · Machakos 85.2% · Kajiado 84.2% · Garissa 80.5% · Nyeri 79.2% ·
> Nakuru 78.4%

Counties **never named**, by improved-toilet coverage:

> Turkana 27.4% · Nyamira 38.7% · Migori 39.2% · Samburu 42.7% ·
> Elgeyo-Marakwet 43.6% · Kakamega 46.8%

Mean improved-toilet coverage: **64.5% among counties with reported cholera, 61.6%
among those without.** The wrong way round.

**"Named in a WHO bulletin" does not mean "had cholera". It means "had cholera AND
detected it AND reported it."** Counties with better infrastructure have better health
surveillance, so they appear in the bulletins. Turkana at 27.4% improved toilets is not
plausibly cholera-free; it is plausibly under-surveilled.

This is exactly the third dataset listed as missing — health facility reporting rates —
and it turns out not to be a refinement but a precondition. **Without it the outcome
variable cannot be used to fit anything**, because the model would learn which counties
report rather than which counties get sick.

## The conclusion for C1

**C1 cannot be calibrated against bulletin mentions, with or without WASH data.** The
problem is not the index's inputs. It is that the only outcome we can observe measures
surveillance capacity as much as disease.

A valid calibration needs an outcome that is not surveillance-dependent: laboratory-
confirmed case counts with a denominator, or a serosurvey. Neither is public.

**So C1 ships as what it is** — a sourced description of flood exposure, standing water
and crowding, plus the outbreak-history flag — with `probability` NULL, and with this
written down rather than discovered by someone else later.

## What was gained by trying

Three things worth more than a working index:

1. **WASH coverage per county for all 47 counties is now on disk** and is useful to any
   later health work.
2. **A measured demonstration of surveillance bias** in Kenyan outbreak reporting, which
   is a real epidemiological caveat that applies to anyone using these bulletins — us,
   and the team's C1 screen.
3. **A clear statement of what a valid test would require**, so nobody repeats this.
