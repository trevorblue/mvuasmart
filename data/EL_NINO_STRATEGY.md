# Ngao and El Niño: what we build, what we alert, and why

> **CORRECTION, 22 December 2026.** The A1 and A2 accuracy figures in this document were
> superseded. Eight of 31 wards had no rainfall record and the labels were reading that
> silence as "no event", which inflated both models; A2 then failed a newly sealed season.
> This document is kept as written. The corrected figures and the measurements are in
> [`docs/ACCURACY_CORRECTION.md`](docs/ACCURACY_CORRECTION.md).

Written 15 October 2026. Sources are the documents in `data/reference/climate_outlooks/`.

## 1. The one fact that organises the whole project

El Niño does **two opposite things** to Kenya at the same time, and Ngao already has
one service for each.

FSNWG El Niño Special Report, August 2026 (ICPAC):

> "In the western parts of the region, where El Niño is associated with below-average
> rainfall during the June–September season, parts of central and northern Ethiopia, the
> pastoral belt of Sudan, most of Eritrea and Djibouti, Karamoja in Uganda, and
> **western and northwestern Kenya have already had a very poor start to the season**,
> raising concerns over reduced agricultural production and productivity."

> "In the eastern sector of the region, a 'strong' El Niño, combined with a likely
> positive Indian Ocean Dipole (IOD), are expected to bring **above-normal rainfall** …
> However, **excessive rainfall substantially raises flood risk**, which could lead to
> loss of life, crop destruction, damage to critical infrastructure, **elevated risk of
> water- and vector-borne disease outbreaks**."

ICPAC OND 2026 outlook, 18 August 2026: 90% chance of enhanced seasonal rainfall over
north-eastern Kenya. NOAA CPC, October 2026: 100% chance the OND relative Niño index is
at or above 2.0 °C, 81% for December–February.

| | Western Kenya (Uasin Gishu) | Eastern Kenya (Garissa, Wajir, Mandera, Tana River, Kilifi) |
|---|---|---|
| Rain season that matters | June–September, one season | October–December, short rains |
| What El Niño does | **Suppresses** it | **Enhances** it |
| What 2026 looks like | Poor harvest, already happened | Flooding ahead |
| Ngao service | **MvuaSmart** (farmers) | **Ngao Mifugo / Afya** (herders, health) |
| Live hazards | Crop stress, drought, **aflatoxin** | **Floods, Rift Valley fever, cholera** |

This is confirmed in our own data, independently of the reports. Uasin Gishu ward
greenness on the 14 September composite: 0.600 in 2026, against 0.685 in 2025 and 0.715
in 2021. 28 of 31 wards are below the NDMA VCI3M drought threshold of 35.

**The pitch line follows from this.** A farmer in Eldoret and a herder in Garissa hear
the same radio bulletin — "strong El Niño" — and need opposite actions. The radio cannot
tell them apart. Ngao can, because it works at ward level.

## 2. Which alerts to put the remaining time into

Ranked by *El Niño relevance × do we actually have the data*.

### Build and demonstrate (data in hand, model trained)

| Code | Alert | Why it is the El Niño story | Status |
|---|---|---|---|
| A1 | Dry window | The only safe harvest windows in a wet OND | Brier skill +0.109, ROC-AUC 0.948 |
| A2 | Heavy rain | Maize drying on the ground when the short rains break | Brier skill +0.054, ROC-AUC 0.846 |
| A3 | Aflatoxin risk | **The strongest western-Kenya El Niño chain:** poor JJAS harvest, then a wet OND means the crop cannot dry below 13%, so mould and aflatoxin follow | Henderson equation implemented and validated against published tables |
| B4 | Drought | Western Kenya is in it now; corroborated by FSNWG | Observed indicator, bias fixed today |
| B1 | River flood | GloFAS 5-year threshold at Garissa; `glofas_daily.csv` is on disk | Rule implemented |
| B3 | Rift Valley fever | El Niño's 1997 and 2006 Kenya outbreaks both followed exactly this pattern | Demonstrated on 2006, not validated |

### Keep designed, do not claim as live

A4 field flood, B2 flash flood, C1 cholera, C2 human RVF, C3 food safety, A5 dryer
booking. We have no cholera case data, no aflatoxin assay results and no dryer
registry. Say so on the slide.

## 3. The seasonal model is not a competitor — it is the layer above

Team Daraja's ENSO/IOD model (ROC-AUC 0.775 wet-season, 0.736 KMD tercile) and A1/A2 are
**not comparable and should never be compared on a slide.**

- Theirs answers: *will the whole October–December season be wetter than normal in this
  ward?* Issued once, end of September, from June–September ocean conditions.
- Ours answers: *will more than 20 mm fall on this ward in the next 48 hours?* Issued
  every day.

Short-range forecasting is inherently easier than seasonal forecasting, so our higher
AUC is expected and means nothing about which model is better. Their test is effectively
~10 seasons, with a 90% confidence interval of roughly 0.4–0.9.

**Stack them instead.** The pitch already says it: *"The problem isn't that farmers
don't know rain is coming — they hear it on the radio. The problem is they don't know
what to do on their specific 1-acre plot."*

- The seasonal model and the ICPAC/NOAA outlooks are **the radio**: why this October is
  dangerous, weeks ahead, regional.
- A1–A4 and B1–B4 are **the plot**: what to do this week, this ward, with an action.

One screen, two rows: season context on top, today's ward alert below. Nothing competes.

## 4. An honest problem with the published A2 threshold

The blueprint's A2 rule is "chance of over 20 mm in a day within 48 hours is **at least
60%**". Measured on training seasons with calibrated probabilities:

| Threshold | Alerts | Caught | Right when it fires |
|---|---|---|---|
| 0.60 (blueprint) | 41 | **2%** | 39% |
| 0.15 (cost-based) | 1,724 | 44% | 27% |

Heavy rain happens on 3.7% of ward-days. An honestly calibrated model almost never says
60%, because 60% is genuinely rare for a rare event. **At the published threshold the
alert would effectively never fire.** The team must either restate the rule's threshold
or accept that A2 catches nothing. This is a decision, not a bug.

## 5. What the drought fix changed, and what is still true

| | Before | After |
|---|---|---|
| Correlation of drought score with built-up fraction | **−0.644** | **−0.189** |
| Langas (71% built-up) | "extreme drought" | not assessed |
| Huruma (66% built-up) | "extreme drought" | not assessed |
| Wards in drought watch | 15/31 | 28/31 assessed |

Three separate causes, found in this order: all-pixel averaging (small effect), a
twenty-year greening trend that a fixed-baseline VCI misreads (the main cause, trend
correlates −0.773 with built-up fraction), and wards too urban to assess at all.

The widespread dry signal that remains is **real** and matches FSNWG.

## 6. Still outstanding

1. **The sealed 2019/2021 holdout test.** This is the accuracy number for the slide and
   it has not been run. Highest priority.
2. The invented confidence value is still live in the database (`db/fixes/`).
3. Convert `TEAM_BRIEFING.md` to PDF.
