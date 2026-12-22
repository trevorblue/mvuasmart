# The satellite behind the drought alerts has stopped, and three alerts go quiet on 11 January 2027

**Written for: whoever is on call for the data, and whoever is presenting in January.**

**Found 22 December 2026.** This is an operational deadline, not a modelling question.

---

## The deadline

**Terra stopped collecting science data on 1 December 2026.** `MODIS/061/MOD13Q1`, the
16-day vegetation composite that three Ngao alerts depend on, is now a closed archive
running 24 February 2000 to 1 December 2026.

Checked against Earth Engine on 22 December 2026, not from memory:

| Collection | Last composite | Status |
|:--|:--|:--|
| `MODIS/061/MOD13Q1` (Terra) | **2026-11-17** | closed |
| `MODIS/061/MYD13Q1` (Aqua) | 2026-11-25 | still producing |
| `NASA/VIIRS/002/VNP13A1` | 2026-10-24 | producing, slower |

Terra's last composite is published around 10 December 2026. The staleness guard in
`score_all_wards.py` allows a vegetation input to be 32 days old, so:

> **From about 11 January 2027, B4 (drought, 160 wards), B4_OBS (observed drought status)
> and B3 (Rift Valley fever, 75 wards) will all return ABSTAIN.**

That is **three days before the UNESCO meeting on 14-15 January 2027.**

The system will behave correctly — it refuses to issue a drought forecast from a
two-month-old image and says exactly why on every row — but 395 of the 813 daily rows
will carry no decision.

---

## Why this is not simply "point it at the new satellite"

A sensor switch is a **baseline** problem, not a download problem.

Every vegetation alert is built on the Vegetation Condition Index:

```
VCI = (NDVI - NDVI_min) / (NDVI_max - NDVI_min) x 100        VCI3M = mean of 6 composites
```

`NDVI_min` and `NDVI_max` come from that ward's own history, 2001-2016, recorded by
**Terra**. Feeding an Aqua or VIIRS reading into a Terra baseline puts the difference
between two instruments into a number that is supposed to measure drought.

This is the same class of error as the bug in `docs/ENGINEERING_RECORD.md` §3.1, where a
twenty-year greening trend made the drought index rank wards by how built-up they were.
That one took a correlation of −0.773 to spot. A sensor step would be harder to see,
because it arrives all at once and looks like weather.

NASA's own wording is that VIIRS vegetation products are *similar, not identical* to
MODIS. Aqua is the same instrument family at the same 250 m, but crosses in the early
afternoon rather than the morning, so it sees different cloud and a different sun angle.
A first comparison over Uasin Gishu: Terra read a ward-mean NDVI of 0.562 on 17 November,
Aqua 0.532 on 25 November. Eight days apart in a declining season, so that gap is **some
mixture of real change and sensor difference, and nothing here separates the two.**

---

## The plan

### Decide first: Aqua bridge, or straight to VIIRS

Aqua looks like the low-risk move — same instrument family, same 250 m, same algorithm
and the same `SummaryQA` band, so only the platform changes. But **Aqua's own end-of-science
date is disputed**, reported variously as mid-2027, September 2027, and late 2026 to early
2027. Each sensor transition costs the same three steps below, and the expensive step is
rebuilding and re-validating the baseline, not the download.

So there is a real choice:

| | Aqua bridge first | Straight to VIIRS |
|:--|:--|:--|
| Resolution | 250 m, unchanged | 500 m, coarser |
| Baseline rebuild | once now, again for VIIRS later | once |
| Risk | Aqua may end within months, making the work disposable | a bigger single step, and a resolution change to handle |
| Speed | fastest route to alerts resuming before 11 January | slower |

**Recommendation: do the Aqua export now because it is cheap and buys immediate coverage,
but treat VIIRS as the destination and start its baseline in the same week.** Do not spend
weeks validating an Aqua-based B4 that may have to be redone in months. If only one can be
done properly, do VIIRS.

Aqua is already supported:

```bash
python data/pipelines/04_ee_export.py ndvi_raw --county uasin_gishu --sensor aqua \
    --start 2002-07-04 --end 2026-12-22 --fetch
```

The export writes `ngao_ndvimaskedaqua_*.csv`, a name the Terra loaders do not match, so
the two series cannot be merged into one by accident.

Three steps, in order, none of which may be skipped:

1. **Export Aqua for the full period, 2002 to now, for all seven counties.** Aqua's
   record starts 4 July 2002, so it supports a 2003-2016 baseline of its own.
2. **Rebuild the baseline from Aqua only.** `drought_status.py` and `drought_forecast.py`
   take the baseline years as an argument, so this is configuration, not new code.
3. **Re-run the B4 validation.** The published B4 result — beats climatology and
   persistence in six counties, both ENSO phases — was measured on Terra. It is not
   automatically true on Aqua, and must not be quoted for an Aqua-based forecast until it
   has been re-measured. `python data/models/drought_forecast.py --county <name>`.

### Also measure the step, do not assume it

Terra and Aqua overlap from 2002 to 2026. That is 24 years of the same wards seen by both
instruments, which is enough to measure the difference per ward and per season directly,
rather than hoping it is small. Publish the number either way: if the step is negligible
that is a finding, and if it is not, it is the reason the baseline had to be rebuilt.

### Then, 2027: VIIRS for the long term

Aqua is also near the end of its life, with its end date variously reported as mid-2027
to late 2027. VIIRS is the continuity instrument and will outlive both, so the same
three-step exercise has to be repeated for `VNP13A1` during 2027, with the extra
complication that it is 500 m rather than 250 m. Doing the Aqua transition carefully
makes the VIIRS one routine.

---

## What to say if it is not fixed in time

Do not hide it, and do not quietly widen the staleness limit to make the screens look
full. The limit is the thing that keeps a two-month-old image from being presented as
today's drought risk.

> "Terra, the satellite behind our drought and livestock-disease alerts, stopped
> collecting data on 1 December. The system noticed, and those alerts now abstain and say
> why rather than showing a stale number. We are migrating to Aqua and then to VIIRS, and
> because a new instrument needs its own baseline we are re-validating the drought
> forecast rather than assuming the old result carries over."

That is a stronger position than a dashboard full of numbers nobody has checked.

---

## Two more input changes found on the same day

Both affect the live stack and neither is fixed yet.

| | What changed | What it affects |
|:--|:--|:--|
| **GloFAS** | v5.0 superseded v4.0 on 9 December 2026, with v4.0 forecast production reported to have stopped on 8 December, and the service moved from the Climate Data Store to the Early Warning Data Store (`ewds.climate.copernicus.eu`). The old endpoints now return 404. No release notes for v4 to v5 could be found, so **the 5-year return level of 1045 m³/s for the Tana at Garissa must be re-derived on v5 rather than carried over** — B1's whole rule is a comparison against that number. | B1 river flood. Already abstaining: the newest ensemble on disk is 14 October 2026, 69 days old. Copernicus states the EWDS "is not maintained as a time-critical operational service", which is a real constraint for an operational warning product. |
| **CHIRPS** | v3.0 became operational in January 2025 and CHC has said v2.0 production ends after December 2026. | Every rainfall label and the C1 rain term. v2.0 is what every published Ngao number was measured on, so a move to v3.0 means re-measuring, not just re-downloading. |

Also worth recording, because it bounds how far the current design can scale: the
Open-Meteo free tier used for ERA5-Land and the GloFAS ensemble is capped at 10,000 calls
a day and is licensed for non-commercial use. Kenya has roughly 1,450 wards. Covering the
country through per-ward API calls does not fit inside either limit, so national coverage
means ingesting the grids and aggregating wards locally.
