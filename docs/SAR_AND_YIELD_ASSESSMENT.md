# Radar, crop mapping and yield prediction: what the evidence says before we build

**Written for: Dennis, who proposed it, and Trevor, who has to decide.**

**Date: 22 December 2026.** The proposal was to add optical and synthetic aperture radar
(SAR) crop mapping, and soil-based yield prediction, so farmers and cooperatives could plan
and pre-sell on a forecast harvest instead of waiting to count bags. This assesses it
against the published evidence, most of which is Kenyan.

**The short answer: the yield half is worth building and the radar half mostly is not, and
the strongest precedent for both is in our own two counties and used no radar at all.**

---

## 1. Somebody already built this, in Kenya, and published the ceiling

Jin et al. 2019, *Remote Sensing of Environment* 228:115&ndash;128, built exactly the
proposed system: Sentinel-1 radar plus Sentinel-2 optical, 10 m, seasonal composites,
Random Forest, on Google Earth Engine, over Kenya and Tanzania, for maize.

| What they measured | Result |
|:--|:--|
| Cropland versus non-cropland | **over 85% overall accuracy**, and radar was "particularly useful" |
| **Maize versus other crops, Kenya** | **63%** |
| Maize versus other crops, Tanzania | 79% |
| Yield, against crop cuts | **about 50% of yield variation, at district level** |

That is the realistic ceiling for this approach in this country, from the clearest
precedent available. Not a reason to stop, but the number any plan has to start from.

---

## 2. Radar helps the cropland mask, not the crop type — and the people doing it here say so

This is the finding that contradicts the premise of the proposal, so it goes near the top.

The European Commission's Joint Research Centre runs a Kenyan crop-monitoring programme
with in-country field campaigns. Their own reporting states:

> **"Non substantial improvement with use of S1 data for crop type identification so far."**

And their design document says Sentinel-1 **"will only be used in case of prolonged
cloudiness."**

So the organisation with the largest Kenyan ground-truth campaign uses radar as a
cloud-cover fallback, not as the crop-type signal. Radar's genuine Kenyan value is
separating *cropland from not-cropland*, and sensitivity to soil moisture and biomass —
not telling maize from beans.

---

## 3. The revisit figure everyone quotes does not apply to Kenya

The commonly cited "6-day Sentinel-1 revisit" is the **equatorial exact repeat cycle**, not
the observation frequency over Africa.

- Current constellation: **Sentinel-1C and Sentinel-1D**. Sentinel-1A retired 30 June 2026;
  the nominal 6-day interferometric repeat was re-established 24 June 2026.
- But Digital Earth Africa documents that the mission **"currently collects data every 12
  days over Africa"**, and that **"most of the African continent is regularly covered by
  ascending passes"** only.

That is roughly **ten acquisitions per maize season from one relative orbit** — a thin time
series for phenology.

**The research could not resolve whether the June 2026 reconfiguration changed this; the
relevant ESA page returned a 404.** So the gate was: count the images, and if a season yields
ten or fewer usable acquisitions, stop.

### The gate was run on 22 December 2026, and here is the answer

Counted directly from Earth Engine over Ainabkoi/Olare ward, interferometric mode:

| Season | Total images | By relative orbit | Pass direction | **Best single orbit** |
|:--|--:|:--|:--|--:|
| 2025, Sep&ndash;Feb (full) | **25** | orbit 130: 12, orbit 152: 13 | 12 ascending, 13 descending | **13** |
| 2026, Sep&ndash;22 Dec (partial) | **18** | orbit 152: 9, orbit 130: 9 | 9 ascending, 9 descending | **9** |

**Two findings, and the first corrects the literature.**

**1. Descending passes are available here.** Digital Earth Africa's documentation says "most of
the African continent is regularly covered by ascending passes" only. Over this ward that is
**not true** &mdash; the split is almost exactly even, 12 ascending against 13 descending in the
2025 season. That doubles the raw acquisition count against what the documentation implies.

**2. But a single orbit gives about 12&ndash;13 per season**, which is the 12-day repeat
confirmed. The 2026 figure of 9 is from a season still in progress on the count date, not a
decline.

### What that means for the decision

| | |
|:--|:--|
| **Single orbit** | ~12&ndash;13 acquisitions per 5-month season. **Marginally above the gate, thin for phenology** |
| **Both orbits combined** | ~25 per season, which is a usable density |
| **The catch** | Ascending and descending passes see a field from different geometry, so they **cannot simply be merged into one time series**. They need separate treatment, or normalising, which is extra work and extra ways to be wrong |

**Verdict: the gate passes, marginally, and does not change the recommendation.** Radar has
enough acquisitions to be worth using for the cropland mask and for soil moisture. It still
has only 63% accuracy for crop type in Kenya, and the JRC still reports no substantial
improvement from it for that purpose. **The constraint on crop type was never the revisit
rate; it is field size and spectral separability.**

---

## 4. Field size is the binding constraint, and the number we want does not exist

- About **50% of African fields are under 0.4 hectares**, and about **25% under 0.2**.
- The only measured accuracy gradient by field size is from Indian rice: 98.7% on medium
  fields against 91.9% on the smallest, a 6.8 point drop, with a mean field of 0.16 ha.
- **No peer-reviewed African study states a practical minimum mappable field size at 10 m
  resolution.**

That last point matters. We cannot responsibly claim a minimum field size, and we should
not invent one. A 10 m pixel is 0.01 ha, so a 0.2 ha field is about twenty pixels before
any edge mixing — thin, and thinner once a boundary pixel is part crop and part path.

---

## 5. About 70% of the proposal is already built by somebody else, for free

| Layer | Status | What exists |
|:--|:--|:--|
| **Cropland mask** | **fully covered** | ESA WorldCereal at 10 m, Digital Earth Africa at 10 m, and the JRC Kenya crop masks |
| **Crop type** | partially covered | WorldCereal maize-main, but only for 2021, 2024 and 2025, and Africa is its weakest continent, with omission errors exceeding commission |
| **Yield** | **not covered by anything** | — |

**The part nobody has built is the part with no labels.** That is the opportunity and the
difficulty in the same sentence.

### And an accuracy paradox to understand before trusting any of those masks

An independent Kenyan benchmark (Kerner et al., 573 reference points) scored eleven
cropland maps:

| | |
|:--|--:|
| Cropland F1 across the eleven maps | **0.29 to 0.75** |
| Best (GLAD) | 0.75 |
| Digital Earth Africa | 0.55 |
| ESA WorldCover | 0.43, with **recall only 0.34** |
| **Mean accuracy across maps** | **0.90** |
| **Mean F1 across maps** | **0.56** |

Cropland is only about 6% of Kenya's land area, so a map that says "not cropland"
everywhere scores 94% accuracy. **Accuracy is the wrong metric and F1 is the right one** —
the same lesson our own A1 base rate of 0.80 teaches from the other direction.

---

## 6. The strongest precedent is in our own counties, and it used no radar

A 2024 *Scientific Reports* study produced **sub-county maize yield for Trans Nzoia and
Uasin Gishu** — our farmer county — using:

```
DSSAT-CERES-Maize crop growth model
  + WaPOR phenology
  + Landsat NDVI to detect sowing dates
  + CHIRPS rainfall
  + NASA POWER weather
  NO SAR
```

Result: sub-county yield against remote-sensing-derived sowing date, **r = 0.6 to 0.9**.
Labels came from Ministry of Agriculture sub-county yields via Kenya's open data portal.

**It required 82 on-farm parameterisation sites.** That is the real cost, and it is
fieldwork rather than code.

---

## 7. Labels are asymmetric, and this decides the order of work

| | Crop type | Yield |
|:--|:--|:--|
| Labels available | **largely solved and free** | **not available** |
| Source | JRC Kenya field campaigns covering about 98,690 km², some 17% of Kenya, published as open data; plus WorldCereal's reference database of about 75 million samples | Ministry sub-county statistics for aggregates; crop cuts would have to be collected for anything finer |
| Saturation point | about 40&ndash;45 fields per crop type is enough | — |

So crop-type classification is the part where someone else has already done the expensive
work. Yield is the part where we would have to.

---

## 8. What this means for the proposal as stated

The vision was: predict the harvest so a farmer can plan and pre-sell instead of waiting to
count forty bags.

**Split that into two claims, because one is achievable and one is the ambition that has
already failed twice.**

| Claim | Verdict |
|:--|:--|
| **"This farmer will harvest N bags"** | **Do not build.** Jin et al. got about 50% of variation at *district* level. A competitor's farm-level yield model explained 10&ndash;20% of variation and **was rejected by reinsurers**. Farm-level yield is the thing that does not work. |
| **"This sub-county will harvest about N tonnes, and here is the uncertainty"** | **Buildable**, with a precedent in our own two counties at r = 0.6&ndash;0.9, and a buyer: millers, cooperatives, lenders and insurers all price in aggregates. |

That distinction also resolves the pre-selling idea. A farmer cannot pre-sell on a 50%-of-
variation forecast without transferring the risk to themselves. **A cooperative aggregating
four hundred members can**, because the errors partly cancel — which is precisely why
aggregate forecasting works and individual forecasting does not.

---

## 9. What to actually do, in order

| # | Do | Cost | Why |
|:--|:--|:--|:--|
| 1 | **Run the ten-line revisit count** over a Uasin Gishu ward | an hour | Settles the radar question before any engineering. If the answer is ten acquisitions a season, stop there. |
| 2 | **Use an existing cropland mask**, do not build one | a day | WorldCereal or Digital Earth Africa at 10 m. Benchmark it on our own wards with **F1, not accuracy**, and record which map was used. |
| 3 | **Build sub-county maize yield**, following the Trans Nzoia and Uasin Gishu precedent | weeks | Real labels, a published method, our own counties, and a paying audience. No radar needed. |
| 4 | **Use radar for the one thing it is good at here** | weeks | Soil moisture and cropland masking, feeding the existing flood and aflatoxin rules — not crop type. |
| 5 | **Treat soil as unproven until we test it** | &mdash; | **No soil ablation evidence exists for African smallholder yield models.** The widely quoted "soil explains 72% of yield variation" is variation in *predicted* yields from a model already driven by gridded soil, which is partly circular. iSDAsoil is good data (30 m, about 150,000 samples, pH well predicted, extractable phosphorus poorly) and is free in Earth Engine &mdash; so measure what it adds rather than assuming. |
| 6 | **Do not promise farm-level yield** | &mdash; | Two documented failures, one of them commercial. |

---

## 10. Honest gaps in this assessment

Recorded because the decision rests on them.

- The JRC's Kenya end-of-season confusion matrices — the highest-value documents for crop
  type accuracy here — **could not be retrieved**; their file server was returning a
  temporary-unavailability redirect throughout. Quotes above come from search snippets and
  are marked as such.
- The numbers could not be extracted from the main operational Kenya-inclusive forecast
  study (Lee et al. 2022, *Global Food Security*) — the PDF returned unparseable binary.
  **That is the most important missing number set.**
- **No WorldCereal Kenya-specific accuracy figure exists publicly.**
- **No published count of cloud-free Sentinel-2 observations per season exists for Uasin
  Gishu or the western Kenyan highlands.** The 84% cloud-fraction figure circulating in the
  literature is from humid southeastern Nigeria and from a preprint — importing it into a
  Kenyan highland business case would overstate the problem.
- The main African review has in-text citations that do not match its reference list, so
  figures attributed to it need tracing to primaries before publication.
- Three sources used are preprints and are labelled as such in the notes.
- Kenya's farmer registry holds roughly 6.6&ndash;6.9 million records depending on the
  source, **has no public API**, and is bound by the Data Protection Act.

Full notes with citations: `research_notes/SAR crop mapping and yield/sar_and_yield.md`

---

## 11. How to put it to Dennis

The proposal is good and the instinct behind it is right: the harvest number is what
cooperatives, millers and lenders actually buy, and nobody is producing it. The research
changes the *route*, not the destination.

> "The crop-type half has been tried in Kenya and reached 63%, and the JRC's own Kenya
> programme says radar adds nothing substantial for crop type and uses it only when it is
> cloudy. The cropland mask is already free at 10 m from three providers. But the yield half
> is genuinely unbuilt, there is a published method validated in Trans Nzoia and Uasin Gishu
> at r = 0.6 to 0.9, and it needs no radar at all. So: aggregate yield yes, farm-level yield
> no, radar for soil moisture rather than crop type, and an hour of checking how many radar
> images Kenya actually gets before we spend a week on it."
