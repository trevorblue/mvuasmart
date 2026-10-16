# B4 drought: the 4-8 week forecast

`drought_status.py` says whether a ward is in drought **now**. The blueprint's B4 trigger
is "forecast vegetation condition index below 35 within 4-8 weeks", and the value of the
alert is the lead time: a grazing committee needs weeks to arrange pasture or decide to
sell animals, not a statement that the pasture already failed.

`drought_forecast.py` predicts, for each ward, the probability that VCI3M will be below
the NDMA threshold of 35 **48 days ahead**. Scored by leave-one-year-out against two
baselines that cost nothing:

* **climatology** — this ward is usually in drought at this point in the year
* **persistence** — it is in drought now, so it will be in seven weeks

A forecast that cannot beat persistence is not a forecast, so both are reported.

## Results: all six counties pass

| county | Brier | PR-AUC | ROC-AUC | skill vs climatology | skill vs persistence |
|---|---|---|---|---|---|
| Uasin Gishu | 0.0953 | 0.818 | 0.934 | **+0.499** | **+0.531** |
| Garissa | 0.1301 | 0.811 | 0.889 | **+0.404** | **+0.284** |
| Tana River | 0.1196 | 0.811 | 0.899 | **+0.454** | **+0.218** |
| Wajir | 0.1620 | 0.825 | 0.861 | **+0.311** | **+0.206** |
| Mandera | 0.1695 | 0.866 | 0.903 | **+0.269** | **+0.197** |
| Kilifi | 0.1222 | 0.697 | 0.885 | **+0.353** | **+0.261** |

## What fixed the arid counties, and what did not

The first version failed in three of five. Wajir, Mandera and Tana River all scored
**worse than persistence**, which means the forecast was not usable there.

| | before | after |
|---|---|---|
| Uasin Gishu | +0.530 | +0.533 |
| Garissa | +0.182 | +0.265 |
| Tana River | **−0.073** | **+0.211** |
| Wajir | **−0.202** | **+0.199** |
| Mandera | **−0.224** | **+0.190** |

### What worked: blending with persistence

Each fold now chooses, on its **training years only**, how much weight to give the model
against plain persistence. The chosen weight lands near 0.5 in all three arid counties:
half model, half persistence.

The symptom pointed straight at this. In Wajir and Mandera the **ranking was already
good** (ROC-AUC 0.794 and 0.907) while the **Brier score was worse than persistence** —
the model ordered wards correctly and still got the probabilities wrong. Drought is the
normal state in arid land, base rates swing hard between years so a calibration fitted on
one year maps badly onto another, and persistence is genuinely strong there: if Mandera's
pasture has failed, it stays failed. Blending keeps the ranking and borrows persistence's
calibration.

### What did not work: ocean indices

Adding the NOAA Oceanic Niño Index was tried and **removed, because it cost skill**:

| skill vs persistence | ONI + blend | blend only | ONI only | neither |
|---|---|---|---|---|
| Mandera | +0.190 | **+0.197** | −0.256 | −0.224 |
| Wajir | +0.199 | **+0.206** | −0.225 | −0.203 |
| Tana River | +0.211 | **+0.218** | −0.100 | −0.073 |

The reasoning for adding it was sound — pasture fails in Mandera because of the oceans,
not because of Mandera — and it was wrong at this horizon, for two reasons:

1. **ONI is one global number per month.** It is identical for every ward in Kenya on a
   given date, so it cannot tell wards apart, and across about 25 years there are very
   few year-level observations to learn it from.
2. **Vegetation already contains it.** Ocean state drives rainfall, rainfall drives
   vegetation. By the time VCI3M can be measured, the ocean's effect is in it. ONI
   re-states what the vegetation features already carry.

**Where ONI would earn its place is a longer horizon** — three to six months, where the
rains have not fallen yet and vegetation cannot reflect them. That is a seasonal
forecast, which is the job of the team's ENSO/IOD model, not this one. The two are
complementary: the seasonal model for the season ahead, B4 for the next seven weeks.

## Honest limits

1. **48 days is one point inside the 4-8 week window**, not the whole window. A horizon
   sweep would say how fast skill decays.
2. **Urban wards are excluded**, as in `drought_status.py`: below 40% cropland,
   grassland or shrubland there is too little vegetation to measure.
3. Leave-one-year-out spans every NDVI year including 2019 and 2021. Those years are
   sealed for the **A1 and A2 rainfall models**, which have a different target and
   different inputs. Nothing here changes A1 or A2, so that seal is intact. A drought
   holdout on the same footing would exclude them here too.

## Reproduce

    python data/models/drought_forecast.py --county mandera
