# The seasonal model (v3): where it goes, what it answers, what it does not

Team Daraja built a separate model that predicts **the whole October–December season**
from ocean conditions. It is in the repository root as `v3.py`, `REPORT_v3.md` and
`metrics_v3.json`.

This document says where it belongs in Ngao, because the obvious mistake — treating it
as a competitor to A1/A2 — would be wrong and would also be unfair to it.

---

## 1. What it answers

> *Will this ward's October–December rainfall be above normal?*

Issued **once**, at the end of September, from June–September ocean and atmosphere
observations. One answer per ward per season.

## 2. What it does NOT answer

> *Will it rain hard on this ward in the next 48 hours?*

It cannot. It has no information after September. Asking a seasonal model what happens
on Thursday is a category error.

## 3. How it works

| Input | Source | Correlation with above-normal Kenya rainfall, 1981–2015 |
|---|---|---|
| **Indian Ocean Dipole (DMI)** | NOAA ERSSTv5 | **+0.58 — the strongest driver** |
| Niño 3.4 SST | NOAA ERSSTv5 | +0.50 |
| Sea-level pressure, eastern Indian Ocean | NCEP/NCAR | +0.48 |
| 850 hPa wind, central equatorial Indian Ocean | NCEP/NCAR | −0.47 (weaker westerlies → wetter) |
| Western Indian Ocean SST | NOAA ERSSTv5 | +0.40 |
| Eastern Indian Ocean SST | NOAA ERSSTv5 | −0.33 |

Regularised logistic regression on those six published indices plus region dummies,
trained 1951–2015 (GPCC extends the record back before CHIRPS), tested on unseen seasons
2016–2025.

**Note for the pitch: the Indian Ocean Dipole matters more to Kenya than El Niño does.**
That is in their own measurements and it matches the literature (Saji 1999, Black 2003,
Behera 2005, Hastenrath 2011, Nicholson 2017). It is a better line than "El Niño" alone.

## 4. What it scores

| Target | ROC-AUC | 90% confidence interval | Brier |
|---|---|---|---|
| Wet season, >+25% vs normal | 0.775 | **0.42 – 0.90** | 0.662 |
| KMD tercile "above normal" | 0.736 | **0.52 – 0.87** | 0.634 |
| *(the simple ONI rule, for comparison)* | 0.587 | — | 0.359 |

**It clearly beats the naive ENSO rule.** Their own stated limits, which should be
repeated rather than hidden: every ward in a season moves together, so ten test seasons
is the real sample size; the confidence interval is wide; it caught 2019 and 2023 and
missed the wet signals of 2020, 2022, 2024 and 2025.

## 5. Do NOT put its AUC next to ours

**0.775 against A1's 0.948 is not a fair comparison, and it flatters us.**

| | A1 / A2 | v3 |
|---|---|---|
| Question | event in the next 1–5 days | a whole season's total |
| Issued | every day | once, end of September |
| Horizon | days | three months |

**Short-range forecasting is inherently easier than seasonal forecasting.** A higher AUC
on an easier question says nothing about which model is better. Putting the two numbers
side by side would invite a judge to make exactly that false comparison — and if someone
on the panel knows seasonal forecasting, it will look like we do not.

## 6. Where it goes in the product

**Two rows on one screen. Season on top, today underneath.**

```
+---------------------------------------------------------------+
|  SEASON AHEAD            issued end of September, regional     |
|  Oct-Dec outlook: wetter than normal, 90% chance (ICPAC)       |
|  Ngao seasonal model: this ward above normal, p = 0.72         |
|  Why: positive Indian Ocean Dipole + El Nino                   |
+---------------------------------------------------------------+
|  THIS WEEK, THIS WARD                   issued today, per ward |
|  A2 heavy rain within 48h   p = 0.22   -> cover the maize      |
|  B4 drought in 7 weeks      p = 0.08   -> no action            |
+---------------------------------------------------------------+
```

This is exactly the pitch line the project already uses:

> *"The problem isn't that farmers don't know rain is coming — they hear it on the radio.
> The problem is they don't know what to do on their specific 1-acre plot."*

**v3 and the ICPAC outlook are the radio.** They explain *why this season is dangerous*,
weeks ahead, over a region. **A1–A4 and B1–B4 are the plot:** what to do this week, in
this ward, with a named action.

Not competitors. A division of labour by time horizon.

## 7. Why its ocean data is not in B4, even though it sounds like it should be

I added the NOAA ONI index to the B4 drought forecast, measured it, and **took it out
because it cost skill**:

| skill against persistence | ONI + blend | **blend only** | ONI only | neither |
|---|---|---|---|---|
| Mandera | +0.190 | **+0.197** | −0.256 | −0.224 |
| Wajir | +0.199 | **+0.206** | −0.225 | −0.203 |
| Tana River | +0.211 | **+0.218** | −0.100 | −0.073 |

Two reasons, and they are the reasons v3's layer is the right home for ocean data:

1. **ONI is one number for the whole country.** On any given date it is identical for
   Mandera, Wajir and Garissa, so it cannot rank one ward above another — and ranking
   wards is B4's whole job.
2. **At 48 days the vegetation already contains it.** Ocean drives rainfall, rainfall
   drives vegetation. By the time VCI3M can be measured, the ocean's effect is in it.
   Adding ONI restates information already present.

**At three to six months neither objection applies**, because the rains have not fallen
yet and vegetation cannot possibly reflect them. **That is v3's horizon.** Ocean data
earns its place there and not in B4.

## 8. Two cautions

1. **Do not present it as issued today.** It was issued end of September. Label the
   issue date on screen.
2. **NCEP wind and pressure stop at February 2026** (stated in their own report), so a
   live 2026 forecast cannot be produced from that input. Their report says so; the
   dashboard must not imply a fresh run.

## 9. Where the files are

| File | What |
|---|---|
| `v3.py` | The model. Downloads ERSST, 850 hPa wind, SLP; builds the six indices and EOFs; trains and evaluates |
| `REPORT_v3.md` | Their own honest write-up: protocol, data URLs, predictors, results, limits |
| `metrics_v3.json` | Full metrics including per-year predictions and leave-one-year-out ranges |

**Their honesty discipline is good** and should be matched, not diluted: they state the
wide confidence interval, name the seasons they missed, and say which datasets they could
not obtain and why.
