# Ngao — The Pitch

**What the problem costs, how we solved it, and who pays for the answer.**

> **CORRECTION, 22 December 2026.** The A1 and A2 accuracy figures in this document were
> superseded. Eight of 31 wards had no rainfall record and the labels were reading that
> silence as "no event", which inflated both models; A2 then failed a newly sealed season.
> This document is kept as written. The corrected figures and the measurements are in
> [`docs/ACCURACY_CORRECTION.md`](docs/ACCURACY_CORRECTION.md).

---

# 1 · THE PROBLEM

## Kenya is facing an 81% chance of severe El Niño, after a season where maize yields already fell by up to 28%

Farmers are not short of forecasts. They hear them on the radio every morning.

**They are short of instructions for their own one-acre plot.**

## And El Niño does two opposite things to Kenya at the same time

| | **Western Kenya** | **Eastern Kenya** |
|---|---|---|
| What El Niño does | **Dries it out** | **Floods it** |
| Who is hurt | Maize farmers | Herders, families on flood plains |
| The hazards | Drought, crop failure, **aflatoxin** | **Floods, Rift Valley fever, cholera** |

> **A farmer in Eldoret and a herder in Garissa hear the same radio bulletin and need opposite actions. The radio cannot tell them apart.**

**Both halves are already happening.** ICPAC's August report: *"western and northwestern Kenya have already had a very poor start to the season."* Our own satellite data agrees independently — Uasin Gishu greenness **0.600 in 2026 against 0.685 in 2025**, with **28 of 31 wards** below Kenya's drought threshold.

And in the comparable 2006 El Niño season we measured **11.9% to 25.3% of ward area going under water** across the eastern counties.

---

# 2 · THE SOLUTION

**Free satellite and forecast data becomes a ward-level instruction with an honest probability, delivered by SMS or USSD in Swahili or English — on a feature phone, with no data bundle.**

## Twelve alerts. Five of them carry measured accuracy.

| Code | Alert | The instruction | **Proven how** |
|---|---|---|---|
| **A1** | Dry window | *Harvest and dry now* | **ROC-AUC 0.948**, and **0.916 on years it had never seen** |
| **A2** | Heavy rain, 48h | *Cover the drying maize* | **0.867**, catches **52%** of storms |
| **A3** | Aflatoxin | *Dry below 13%, airtight bags, test* | Matches published tables; **stricter than NCPB's own 13.5% gate** |
| **A4** | Field flood | *Harvest low fields first* | **Beat the ward average on 3 of 3 floods it had never seen** |
| **B4** | Drought, 48 days out | *Use grazing options, consider selling* | **Beats both baselines in 6 counties, in El Niño AND La Niña** |
| **B1** | River flood | *Move animals off the flood plain* | **9 days of warning** against the global standard's 2 |

Plus **B2** flash flood, **B3** Rift Valley fever surveillance, **A5** dryer booking, **C1** cholera conditions, **C2/C3** health routing.

**171 wards. 6 counties. 475 scored rows ready to load.**

---

# 3 · HOW WE SOLVED IT — three things nobody else did

## ⭐ We counted the probability instead of guessing it

A real probability should be **counted**: run the forecast many times, see how many runs produce a storm. The ensemble version of the global forecast model isn't freely available. We had one run.

**But the same 48 hours has already been forecast five times** — by each of the last five daily runs. All published before today, so nothing leaks.

**Now we count how many of the five expect a 20mm day.** That took A2's accuracy up **2.3×**, from free data we already had.

## ⭐ We measured a flood that "had no data"

No flood map covers the 2006 Horn of Africa floods — radar products only begin in 2014. So we computed it ourselves from raw satellite reflectance, and it became the ground truth that proved our flood rule was **worse than random** — which we then fixed.

## ⭐ We built honesty into the code, not the slides

- No alert can use data published after its issue date — the build **fails** if it tries
- The sealed test years physically **cannot be read** until predictions are hashed
- A confidence number is **NULL unless it means something**
- Demo data may fill a screen; it may **never** produce a performance number

---

# 4 · THE PROOF — including what failed

**We tested our own Rift Valley fever claim against an outbreak it had never seen. We wrote the test down first. It failed — one day of warning instead of weeks. We published it.**

Then we found out why, rebuilt it in two stages, and made it structurally **unable** to tell a herder to vaccinate without ground confirmation.

**We also found six bugs in our own system** — including a drought index that was ranking wards by how built-up they were, and a flood rule whose "most at-risk" wards flooded *less* than average.

> **That is why you should believe the five numbers that passed.**

---

# 5 · THE MONEY

**Ngao is not a charity app. Four buyers already price risk on exactly these numbers.**

| Buyer | What they buy | Why they pay |
|---|---|---|
| **Agricultural insurers** | Ward-level hazard probabilities, daily | **Index insurance is priced on this number.** A calibrated per-ward probability *is* the product |
| **Millers, grain buyers, co-ops** | Aflatoxin risk + dryer routing | **Aflatoxin rejection destroys margin.** Knowing which wards' maize is at risk *before* it reaches the mill is money |
| **Banks lending to farmers** | Drought, 48 days ahead | **Loan-loss provisioning.** Seven weeks changes a restructuring conversation |
| **Counties, NDMA, WFP** | Flood and drought triggers | **Anticipatory-action budgets release on triggers.** These are the triggers |

## Why our honesty is the commercial moat

**An insurer cannot price risk on a number that was invented.**

- Our heavy-rain model's **calibration gap is 0.000** — a sellable property
- A "confidence" column that means nothing is a **liability**, and we removed ours

## The unit economics

**Marginal cost per ward per day: one SQL query and one SMS.**

The models run **inside the Oracle database as plain numbers** — no Python server, no machine to keep alive. The data is free and open. The pipeline is built.

**Cost base is fixed. Revenue scales per ward, per county, per subscriber.**

---

# 6 · THE IMPACT

- **A2 catches 52% of heavy-rain events.** Every one caught is maize covered instead of soaked — and soaked maize is where the aflatoxin chain starts
- **B4 gives 48 days.** Long enough to arrange pasture or sell animals *while they still have value*, instead of after
- **B1 gives 9 days** instead of 2 — the difference between moving a herd and losing one
- **171 wards live, 1,449 mapped.** The pipeline already covers every ward in Kenya

---

# 7 · THE ASK

**Co-operatives:** pilot Ngao this season. The alerts are live; the cost to you is nothing.

**Insurers, lenders, millers:** partner with us. You need calibrated ward-level risk. We have it, and we can show you exactly how good it is — including where it isn't.

**Counties and NDMA:** our drought and flood triggers are validated in both ocean phases. Use them for anticipatory action.

---

> **Every number in this document is reproducible from the repository with one command. The models were tested on years they had never seen. The one claim that failed, we published.**
>
> **That is the difference between a demo and a system you can price risk on.**
