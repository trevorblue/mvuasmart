# B3: does the rule stay quiet when there is no outbreak?

Every RVF test so far used a season when an outbreak happened. A warning system also has
to be judged on the seasons when nothing happens, or "always on" would score perfectly.

## The test

**October–December 2017.** A La Niña season (OND ONI −0.86) with **no reported Rift
Valley fever outbreak in Kenya.** Same thresholds, same code path, same five counties as
the 2018 test. A correct result is **zero wards reaching ACT**.

## The result

| county | wards | ACT | WATCH | peak weather score |
|---|---|---|---|---|
| Wajir | 30 | **0** | 21 | 0.450 |
| Garissa | 30 | **0** | 22 | 0.450 |
| Mandera | 30 | **0** | 5 | 0.450 |
| Tana River | 15 | **0** | 11 | 0.450 |
| Kilifi | 35 | **0** | 6 | 0.450 |
| **total** | **140** | **0** | **65** | **0.450** |

**Zero wards reached ACT in a season with no outbreak.**

## Why this is not circular

Stage two is structurally disabled without livestock reports, so "0 ACT" would come out
of this test whatever the weather did. That alone would prove nothing.

**The number that does prove something is the peak weather score: 0.450.** The original
single-stage rule called ACT at 0.60. So even under the rule as it stood *before* the
two-stage redesign, the 2017 season would have produced **no ACT alert** — the weather
score simply never got there.

For comparison, the same score reached **0.63 in Wajir** at the 2018 outbreak. So the
scale separates a real event from a quiet season: **0.450 with no outbreak, 0.63 with
one.**

## What this does and does not add

**Adds:** evidence that B3 is not an always-on alarm. Combined with the February–April
2018 readings of 0.00, the rule demonstrably switches off.

**Does not fix:** the WATCH rate. **65 of 140 wards (46%)** reached WATCH in a season
where nothing happened. That is consistent with the ~38% figure measured over the 2018
window and it remains the rule's weakest property. WATCH goes to vets rather than
herders, so the cost is a wasted check rather than a wasted vaccination, but it is still
too high.

**Does not change** the timing failure measured on 2018, which is what keeps B3 a
surveillance trigger rather than an early-warning system.

## Reproduce

Same inputs as `replay_rvf_2018.py`, window 2017-09-01 to 2018-01-31, NDVI baseline
2001–2016.
