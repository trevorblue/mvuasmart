# data/pipelines/ (Trevor · `data-modelling-trevor`)
Ingestion jobs. Rules: GFS daily rain = sum of forecast hours that are multiples of 6; ERA5-Land rain ×1000 (m→mm), clip small negatives; NDVI ×0.0001; LST ×0.02 K. `available_date`: GFS = run date; CHIRPS = 1st of next month + 25 d; ERA5-Land +15 d; NDVI composite start +23 d; LST +13 d.

`05_gfd_flood_labels.py` downloads mapped MODIS event records whose country-code list
includes Kenya and whose footprint intersects the selected project wards. It records
ward-level mapped flooded share and the product's clear-view quality bands. Some
transboundary events are attributed by the catalog to a neighboring country. The catalog
covers mapped events, not every flood or verified flood-free period; its output must not
be treated as a balanced training set or as evidence that an unobserved ward-event pair
was a negative. Run it with the authenticated Earth Engine project:

```powershell
python data\pipelines\05_gfd_flood_labels.py
```
