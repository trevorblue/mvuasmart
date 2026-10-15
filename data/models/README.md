# data/models/ (Trevor · `data-modelling-trevor`)
Training + calibration + scoring. Leave-one-season-out (test 2019, 2021); calibration on a separate season; baselines exclude test years; freeze thresholds in git before test replays. Output → `RISK_SCORES` (probability, confidence_pct, decision, model_version = git sha).

## Seasonal context and drought monitoring

- `seasonal_context.py` loads the dated source snapshot in
  `data/reference/climate_outlooks/ond_2026_context.json`. It reports source,
  issue/valid dates, geographic scale, and whether the ICPAC OND 2026 outlook is
  in season. NOAA ENSO probabilities are kept distinct from Kenya rainfall.
- `drought_status.py` computes an **observed ward-level VCI3M condition** from
  MODIS NDVI rows available by the supplied as-of date. VCI3M uses six
  composites; VCI3M below 35 is labelled a drought watch using the documented
  NDMA starting threshold. It is not a drought forecast, probability, or advice.
- The 15 Oct 2026 Uasin Gishu demo output is
  `artifacts/drought_status_uasin_gishu.csv` (31 wards); its latest input
  composite is dated 14 Sep and was available 7 Oct. The dated outlook payload
  is `artifacts/seasonal_context_asof_20261015.json`.

Examples from the repository root:

```powershell
python data\models\seasonal_context.py --as-of 2026-10-15
python data\models\drought_status.py --county uasin_gishu --as-of 2026-10-15
```
