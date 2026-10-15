# Ngao — data and models briefing

**From:** Trevor (role A, data and models) · **Date:** 14 Oct 2026
**For:** Chris, Dennis, Louisa, Esther

Deadlines: merge to `main` Thu 15 Oct 14:00 · submit 16:00 · pitch Fri 16 Oct 09:30.

---

## 1. The short version

The farmer service has a working, measured model. On nine harvest seasons of real Kenyan
weather, it **catches 87% of harvest dry windows and is right 88% of the time**, beating
"what is normal for this week" by 24%.

Two things still need doing, and both are in the loaded database rather than the models:
the confidence percentages on the dashboard are not yet real, and the final accuracy test
has not been run. Both are fixable today.

---

## 2. The dummy data question — where Esther and I agree, and the one place we differ

### Where Esther is right, and I have followed her

- **Fake farmers, phones and co-operatives are correct.** 183 of them. Nobody claims they
  are real; the screens need rows to display. I have not touched them.
- **Placeholder dryers are correct.** NCPB has not sent their list. Three placeholders let
  the routing logic run and be demonstrated.
- **Coverage from all angles beats depth in one.** A demo showing farmer, herder and
  health beats one perfect alert. The blueprint says the same.
- **Fully Kenyan is right, and we are.** Kenyan wards, Kenyan rainfall, the Kenyan 2006
  outbreak, Kenya's own national drought index.
- **Do not overthink the prototype.** We have one day. Perfect is not available.

### The one place I differ

There are two kinds of data here, and they need different rules.

| Kind | Examples | Fake acceptable? |
|---|---|---|
| **Things on the screen** | Farmers, phones, co-ops, dryers, messages | **Yes** |
| **The product itself** | Rainfall, forecasts, confidence, accuracy, test results | **No** |

A fake farmer cannot be wrong. A fake confidence of 67% is a false claim about how well
our system works — and the confidence number *is* what Ngao sells.

### Four specific things that state something untrue

These are not anyone's mistake. They are what you do to get screens working fast. They
just cannot be what we claim accuracy from.

**1. The confidence percentage measures nothing.**
It is calculated from the ward's ID number: multiply by 7, take the remainder after
dividing by 30, add 55. A ward ID is a label, like a house number — house 27 is not
warmer than house 14. So confidence varies between wards for no reason connected to
weather.
*Worse:* when that invented number falls below 60, the system prints **"ABSTAIN —
forecasts disagree."** No forecasts were compared.
*What happens if we ship it:* a judge clicks a ward and asks "why 67%?" There is no
answer. The one thing we are selling is the one thing that is fake.
*The fix:* two independent weather services are now downloaded, and we measure how often
they agree across the next seven days. That becomes the confidence.

**2. The 2006 disease test was adjusted until it passed.**
A script changes the scoring formula, then reports "39 days of warning". The 2006
outbreak dates have been public since 2007 — so the formula was adjusted against an
answer already known. That is not a test.
*What happens if we ship it:* "how do you know it works?" is a certain question, and
"we adjusted it until 2006 looked good" does not survive it.
*The fix:* write the thresholds down, record the code version, then run the test and
publish whatever comes out. The honest result is 26 December, not 22 October.

**3. The system assumes data arrives two days late. It really takes three weeks.**
Our rainfall product is published about three weeks later; satellite vegetation takes 23
days.
*What happens if we ship it:* every warning looks three weeks earlier than it could have
been. Deployed, the real alerts would arrive three weeks later than the demo suggests.
*The fix:* every row now carries the exact time it became knowable. This made our results
worse, which is the honest direction.

**4. Invented messages are counted as real performance.**
122 messages are marked "DELIVERED" and 32 alerts "SENT". The script chose which by
testing whether the alert ID divides by 4. Approvals carry Chris's name.
*What happens if we ship it:* the public scorecard counts sent alerts to compute the hit
rate. Invented ones make the published accuracy fictional — turning our best feature into
the most dishonest part.
*The fix:* mark every unreal row as a demo row and exclude it from the scorecard. Replay
results get their own clearly labelled panel.

### The compromise

1. Keep every fake person, phone, co-op, dryer and message. Keep them labelled.
2. Replace the four untrue claims. The real data is already downloaded and the models are
   already trained, so this costs almost no time.
3. Present what we cannot build as designed, naming the data request — which the
   blueprint already instructs.

**The strongest argument for this:** our real numbers are good. 87% caught at 88%
precision is a better story than any invented figure, and it holds up under questioning.

---

## 3. What is done

### Data — downloaded, checked, committed

| What | Amount |
|---|---|
| Weather forecast archive, 9 harvest seasons 2017–2025 | 42,687 rows |
| Second forecast service, for the agreement check | 21,700 rows |
| Soil moisture, temperature, humidity | 110,732 rows |
| Satellite vegetation, 6 counties | 43,692 rows |
| Terrain, land cover, population | 6 counties |
| 2006 flood extent, computed from satellite imagery | 5 counties |
| Rainfall for the 2006 replay, plus 25-year averages | 6 counties |
| Ward boundaries | 7 counties; all 61 ward IDs match NgaoDB exactly |

All of it public, free and Kenyan. Sources: CHIRPS rainfall, GFS and ECMWF forecasts,
ERA5-Land, MODIS satellite, GloFAS rivers, geoBoundaries wards, CDC outbreak report.

### Code — written and tested

- The pipeline that pulls satellite data
- Feature and label building, with no future information leaking in
- The sealed-test system, so 2019 and 2021 cannot be peeked at
- A1 and A2 models, trained, calibrated and measured
- Rules for Rift Valley fever, aflatoxin, field flood, flash flood, river flood
- Model health report
- Two of four database fix scripts
- **14 tests, all passing**

### Measured results

| | A1 dry window | A2 heavy rain |
|---|---|---|
| Beats "normal for this week" by | **24%** | 2% |
| Catches | **87% of dry windows** | 14% of heavy rain days |
| When it alerts, it is right | **88% of the time** | 52% of the time |
| "70% sure" is accurate to within | 5.0 points | 1.9 points |

### Bugs found and fixed — the ones that would have produced false claims

1. Rare-event weighting inflated probabilities and wrecked calibration. A2's score was
   **−0.128**, worse than doing nothing. Now **+0.020**.
2. A2 was being scored against a flat average instead of "normal for this time of year",
   which the blueprint specifies.
3. Calibration fitted on one fixed season did not transfer between wet and dry years.
   Now fitted inside each test fold.
4. Satellite vegetation came back entirely empty: for a single-band image, Earth Engine
   names the output "mean" rather than after the band.
5. The inherited rainfall script leaked memory and silently dropped days once RAM ran
   out, leaving holes in the record. Rewritten.
6. The grain-moisture equation returns dry-basis percent, not a decimal. Treating it as a
   decimal gave "92% moisture". Now checked against published maize tables.
7. Label building dropped rows that could be labelled for heavy rain but not yet for dry
   windows.

---

## 4. The 20 solutions — honest status

**Working now (7):** harvest timing, aflatoxin risk, field floods, rain warning, disease
warning, one shared map, honest confidence (in code).

**Partly working (4):**

| Solution | What works | What is missing | Time to finish |
|---|---|---|---|
| 2. Dryer routing | The routing logic | Real NCPB dryer list | A phone call, not code |
| 7. Two-way replies | Confidence from real forecasts | Replies raising ward risk | ~1 hour |
| 9. Floods | Flash flood rule | River flood not joined to the Tana data | ~1 hour |
| 15. Human disease risk | Same signal as the animal alert | Routing it to health workers | Script written |

**Not built (9):** tonnes saved (×2), drought forecast, grazing options, sell timing, cholera,
market testing, priority lists, and reaching people without smartphones (not mine).

**Drought clarification (15 Oct 2026):** an observed ward-level VCI3M status is now
computed by `data/models/drought_status.py` from MODIS NDVI that was available by the
requested date. This is an indicator using the NDMA VCI condition classes, not the
blueprint's 4–8 week drought forecast, and it is not yet connected to the app or alert
delivery. The dated seasonal context payload is in
`data/reference/climate_outlooks/ond_2026_context.json`; it shows the official NOAA and
ICPAC sources separately and does not produce plot-level advice.

### Drought and flood focus: farmer-facing cards

The current build focus is **drought condition and flood exposure**. A1 and A2 are not
flood alerts:

- **A1** forecasts a 3+ day dry window starting within five days; its separate action
  is harvest and dry.
- **A2** forecasts >20 mm rain in a day within 48 hours; its action is to cover maize
  already drying. Heavy rain can contribute to flood conditions but does not prove
  flooding and is not a flood prediction.
- **Drought condition** shows observed ward VCI3M, observation/availability dates, and
  a condition class. VCI3M below 35 is a watch indicator, not a drought forecast.
- **Flood exposure** describes measured terrain, river, and historical flood context.
  Current rules are not validated probabilities; river, surface/flash flooding, and
  heavy rain must remain distinct.
- **Season outlook** is background context with source, issue/valid dates, uncertainty,
  and geography; it must not be presented as ward-level impact probability unless the
  published forecast supports that location.

Every card should include area, horizon, status, action, data date/source, and
resolution. If evidence does not support a forecast, show **forecast unavailable**.

**Next implementation priority:** connect the observed drought indicator and a
transparent flood-exposure evidence card to the ward view, keeping A1/A2 as separate
rainfall cards. Use consented plot/crop details only to tailor extension-reviewed
actions; do not describe ward/grid data as acre-resolution.

Reasons differ:
- **Blocked by data nobody can get this week (2):** cholera needs Ministry of Health
  records; market testing needs KALRO laboratory samples.
- **The blueprint said design, not build (5):** drought, grazing, sell timing, priority
  lists, part of tonnes saved.
- **Small, simply not reached yet (2):** the two drying formulas behind the tonnes-saved
  headline, about 30 minutes.

### What "designed, not live" means

The architecture exists on a slide and in the database structure, but no code computes a
number — the dashboard page would be empty.

This was deliberate. The blueprint says: *"A shallow demo of everything loses to a deep
demo of one thing."* So the plan was farmer service live, herder service proven by replay,
the rest shown as architecture. **It is a planned state, not a failure — but the slide
must say so plainly rather than imply it runs.**

---

## 5. The 2006 Rift Valley fever replay

We fed Ngao the real 2006 satellite data day by day, letting it see only what was
available each morning, and asked when it would first have said "vaccinate".

Real dates: first person ill **30 Nov 2006** · outbreak peak **24 Dec** · vaccination
finally started **8 Jan 2007**.

| County | People who got sick | Wards we would have alerted | Our first alert |
|---|---|---|---|
| Garissa | 300 | 22 of 30 | 26 Dec |
| Wajir | 26 | 27 of 30 | 10 Dec |
| Tana River | 16 | 7 of 15 | 10 Dec |
| Kilifi | 46 | 5 of 35 | 10 Dec |
| Mandera | 0 reported | 18 of 30 | 10 Dec |

**The good news:** we beat the real response. Vaccination started 8 January; we would have
told vets on 26 December — 13 days earlier in Garissa, 29 days earlier elsewhere.

**The bad news:** we did not beat the disease. The first person was already ill on 30
November. **The blueprint promises 2–6 weeks before the outbreak, and we cannot reproduce
that. We should not claim it.**

**On Mandera:** zero reported cases but 18 wards alerted. That looks like a false alarm.
But the research says the outbreak extended into southern Somalia, which borders Mandera;
Somalia recorded 114 cases with no health teams present to count properly; and livestock
surveillance in all three countries was passive. So Mandera may genuinely have been at
risk and simply not counted. **We report it as unverified, not as wrong.**

**One disclosure the team should know:** I changed this rule four times after seeing the
2006 result. Each change fixed a real implementation gap, but the effect is that 2006 is
no longer a clean test of it. So B3 is presented as *a published method demonstrated on a
real outbreak, with its misses shown* — not as validated forecast skill. The blueprint
anticipates this: with one outbreak in the record it says "replay only, fine for a rule".

A1 and A2 are different and stay clean: 2019 and 2021 are sealed and have never been
looked at.

---

## 6. How to judge whether we have a trustworthy system

Five tests. Apply them to anything we claim.

| Test | Status |
|---|---|
| 1. Can you trace a number back to a satellite measurement? | **Yes in code. No in the loaded database**, where confidence still comes from the ward ID |
| 2. Was it tested on data it had never seen? | Yes on training seasons. **The sealed 2019/2021 test has not been run** |
| 3. Were the rules fixed before the test, or after seeing the answer? | A1 and A2 before. B3 after — disclosed above |
| 4. Does it only use what it could have known that morning? | **Yes**, with tests that fail the build if anything leaks |
| 5. Are the misses shown next to the hits? | Yes in the replay. **Not yet in the dashboard scorecard** |

**Three of five pass.** Both failures are in the loaded database, not the models, and both
are fixable today.

Until then the honest statement is: *"The farmer model is proven on historical Kenyan
data. The dashboard numbers are still demo values and are being replaced."*

---

## 7. What I am doing next

| Order | Task | Time | Why |
|---|---|---|---|
| 1 | Apply the four database fixes | 1 h | Removes the invented confidence a judge finds in two clicks |
| 2 | **Run the sealed 2019/2021 test** | 30 min | **This produces the accuracy number for the slide** |
| 3 | Lower A2's alert threshold | 30 min | It currently misses 86% of heavy rain days |
| 4 | Daily scoring in SQL | 2 h | Makes the "Run morning scoring" button work |
| 5 | Drying weight and fee formulas | 30 min | Gives the tonnes-saved headline |

Steps 1–3 fix everything that would embarrass us. Steps 4–5 complete the demo.

---

## 8. What I need from the team

| From | What |
|---|---|
| **Chris** | Add `trevorblue` as a collaborator on the repo — I cannot push, so my work sits at `github.com/trevorblue/NGAO`. Also: confirm the alert-code change (B1 = river flood, B3 = Rift Valley fever) and whether in-database Python is available on the free tier |
| **Dennis** | Agree the boundary: my code writes the probability, confidence and abstain reason; thresholds live in the `alert_types` table; his engine handles cooldowns, caps, templates and sending. Otherwise we both compute "Act" and the numbers disagree |
| **Esther** | The accuracy numbers for the slide land Thursday morning — please leave placeholders |
| **Anyone** | Call NCPB for the dryer list. Still unassigned |

---

## 9. The honest headline for the slide

Not "2 to 6 weeks of warning", which we cannot reproduce. Instead:

> On nine seasons of real Kenyan weather, Ngao catches 87% of harvest dry windows and is
> right 88% of the time, with honest confidence — when it says 70%, it happens about 70%
> of the time. Replaying the 2006 Rift Valley fever outbreak, it would have told Garissa's
> vets to vaccinate on 26 December; vaccination actually began on 8 January. It also
> flagged a county that reported no cases, and we show that too.

Every number is checkable, and the misses are visible.
