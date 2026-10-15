# Climate outlook reference data

These files are source snapshots for research and the demo. They are **not yet
wired into model training, alert scoring, or the application UI**. Preserve the
issue dates when using them; seasonal forecasts are valid only for their stated
season.

The structured source-attributed snapshot used by the demo is
[`ond_2026_context.json`](./ond_2026_context.json). It separates NOAA's Pacific
ENSO-strength outlook from ICPAC's regional rainfall statements; it does not
infer ward/plot probabilities or generate farmer advice.

## Downloaded sources

| Local file | Source and date | What it provides |
|---|---|---|
| `noaa_oni_historical.txt` | [NOAA ONI archive](https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt) | Historical Oceanic Niño Index values from 1950. ENSO context, not a Kenyan rainfall or impact label. |
| `noaa_enso_strength_probabilities.html` | [NOAA ENSO strength probabilities](https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso/roni/probabilities/) — issued October 2026 | Probabilities for ENSO strength categories across overlapping three-month seasons. The OND 2026 table assigns 100% to the `index >= 2.0°C` category. NOAA explicitly cautions that ENSO strength does not guarantee a regional impact. |
| `noaa_roni_strength_outlook.html` | [NOAA RONI outlook](https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso/roni/outlook/) — issued October 2026 | RONI outlook percentiles. For OND 2026, the median is 2.74°C and the 5th–95th percentile range is 2.25–3.23°C. These are Pacific ENSO-index values, not Kenyan rainfall probabilities. |
| `icpac_ond_2026_outlook.html` | [ICPAC OND 2026 outlook](https://www.icpac.net/news/the-greater-horn-of-africa-is-expected-to-experience-a-wetter-than-normal-october-december-ond-2026-season-as-el-ni%C3%B1o-strengthens/) — issued 18 August 2026 | Regional seasonal outlook. ICPAC reports a 90% chance of enhanced rainfall over north-eastern Kenya and elevated seasonal rainfall probabilities in parts of central Kenya. |
| `icpac_ond_2026_rainfall_map.png` | Map accompanying the ICPAC OND 2026 outlook | Regional forecast-zone probabilities for above-, near-, and below-normal rainfall. It is a map image, not a ward-level raster or machine-readable forecast grid. |
| `icpac_ghacof74_technical_statement.html` and `GHACOF74_Final_Technical_Statement.pdf` | [GHACOF 74 technical statement](https://www.icpac.net/publications/technical-statement-from-the-74th-greater-horn-of-africa-climate-outlook-forum-ghacof74/) | Technical supporting statement for the regional OND 2026 outlook. It reports a greater than 90% likelihood of exceeding 400 mm in parts of central Kenya, among other regional areas. |
| `fsnwg_el_nino_special_report.html` and `FSNWG_El_Nino_Special_Report_August_2026.pdf` | [FSNWG El Niño special report](https://www.icpac.net/fsnwg/fsnwg-special-report-on-el-ni%C3%B1o/) — August 2026 | Regional preparedness and impact context. It reports a 95% chance of strong or very strong El Niño by late 2026 and discusses contrasting regional impacts, including above-normal rain and flood risk in the eastern sector. |

## How to use these safely

- Show the ICPAC outlook as a **dated regional seasonal outlook**, and show the
  source and forecast period with it. Do not convert it into a one-acre or
  ward-specific rainfall probability without a downscaled product that supports
  that resolution.
- Keep NOAA ENSO probabilities separate from Kenya impact probabilities. The
  81% figure appears in NOAA's October 2026 table for DJF 2026–27 and the
  `index >= 2.0°C` ENSO-strength category. It is not an 81% probability of
  Kenyan rainfall, flooding, or drought. ICPAC provides the separate regional
  rainfall outlook.
- Use this material as explanatory context for preparedness actions. It is not
  sufficient by itself to train or validate a local seasonal rainfall,
  drought, or flood model.

## Remaining data work

- The project already has local rainfall, forecast, soil, vegetation, terrain,
  river-flow, and 2006 MODIS-derived flood-context data in other data folders;
  see `data/SYSTEM_STATUS.md` and `data/RESUME.md` for the inventory and
  coverage. Existing 2006 flood extents are limited to five counties and are
  not a multi-year flood-label set.
- The Global Flood Database is a candidate event-label source (913 mapped
  global events, 2000–2018, MODIS at 250 m), but a Kenya/target-ward event
  subset has **not** been exported into this project. It must be checked for
  local event coverage and exported before claiming it validates A4/B2.
- Historical, issue-time seasonal forecast archives or hindcasts and consistent
  observed rainfall/drought outcomes are still needed before fitting and
  honestly validating a seasonal-impact or drought forecast model.
