# B3 Rift Valley fever: the independent 2018 test, and what it says

Run 15 October 2026 against the pre-registered design committed as `0f12317`, before any
result was seen. `rules.py` sha256 `5b035ac9b17fae72…`; the B3 thresholds are byte-for-byte
identical to the version committed before any 2018 work began (verified by diff against
commit `fb5b1c5`). Rainfall inputs complete: 457 of 457 days, 444 of 444 months.

## The result

| county | human cases | wards on ACT | rate | first ACT | days before the 2 June index case |
|---|---|---|---|---|---|
| **Wajir** | **24** | 19/30 | **63%** | 2018-06-01 | **1** |
| Garissa | 0 | 15/30 | 50% | 2018-05-16 | 17 |
| Mandera | 0 | 5/30 | 17% | 2018-06-01 | 1 |
| Tana River | 0 | 5/15 | 33% | 2018-05-16 | 17 |
| Kilifi | 0 | 0/35 | 0% | never | — |

## Verdict: the rule does not pass. B3 stays a demonstration.

Three findings, each on its own fatal to a warning claim.

**1. The warning time was one day.** The blueprint promises 2–6 weeks for B3. In the
county that actually had the outbreak the first ACT came on 1 June, one day before the
index case was admitted on 2 June. A vaccination campaign cannot be mounted in a day, so
the alert carried no actionable lead time.

**2. It was behind the community surveillance it is supposed to improve on.** Livestock
abortions and deaths were already being reported in Wajir in late May, taken here as 25
May. The first ACT came **seven days after** that. Herders knew before the model did.

**3. Two counties with no cases fired earlier than the one with cases.** Garissa
(15 of 30 wards) and Tana River (5 of 15) both reached ACT on 16 May, seventeen days
before the index case and sixteen days before Wajir. A user in Garissa would have been
told to vaccinate more than two weeks before anyone in the county where people died.

Discrimination exists but is weak: 63% of wards on ACT where cases occurred against a
mean 25% where none did. Of 44 ward-ACTs across the region, only 19 (43%) were in the
outbreak county.

## Why 2006 looked good and 2018 does not

The rule was adjusted four times while looking at the 2006–07 Garissa outbreak. Each
adjustment fitted it more tightly to that one event. 2018 is the first outbreak it has
been shown without the answer in hand, and the performance does not carry over. That gap
between the two is the measurement — it is what tuning on your test set costs.

## What must not be said

* Not "validated". Not "proven". Not "2–6 weeks of warning".
* The 2006 figure of 13–29 days before vaccination began must not be presented as
  expected performance. It is the fitted number.

## What can honestly be said

> Ngao implements the published Anyamba rainfall-and-vegetation rule for Rift Valley
> fever. Tested against the 2018 Wajir outbreak, which it had never been fitted to, it
> put the outbreak county highest of five (63% of wards against a mean 25% elsewhere),
> but the warning arrived one day before the first human case and after livestock signs
> were already being reported, and two unaffected counties alerted earlier. It is a
> monitoring layer that needs work, not a working early-warning system.

## What would actually fix it

1. **Livestock data, not just weather.** The 2018 outbreak was caught by community
   reporting of abortions. Anyamba's rule predicts mosquito habitat; it does not know
   whether animals are already sick. A veterinary abortion-report feed would turn the
   lead time positive, because that signal preceded the human case by about a week.
2. **Separate "conditions are suitable" from "an outbreak is starting".** Suitability is
   regional and fires across five counties at once; an outbreak is local. The rule
   currently conflates them, which is why Garissa alerted when Wajir had the cases.
3. **More outbreaks.** One fitted event and one failed test is not enough to retune on
   honestly. Kenya 1997–98 is available for the rainfall arm, though MODIS vegetation
   only begins in 2000.

## A true negative, added later

The 2018 test used a season with an outbreak. The rule was also run over
**October–December 2017**, a La Niña season with **no outbreak**: **0 of 140 wards
reached ACT**, and the peak weather score was **0.450** against the old single-stage ACT
threshold of 0.60 — so it would not have fired even before the redesign. The same score
reached 0.63 in Wajir at the 2018 outbreak.

So the rule does separate a real event from a quiet season, and it is not an always-on
alarm. It still put **65 of 140 wards on WATCH** in that quiet season, which remains its
weakest property. See `RVF_TRUE_NEGATIVE_2017.md`.

## Reproduce

    python data/models/replay_rvf_2018.py
