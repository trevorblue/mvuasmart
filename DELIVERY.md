# Ngao — what is delivered

**Written for: Trevor, and anyone taking the project over.**

> **CORRECTION, 22 December 2026.** The A1 and A2 accuracy figures in this document were
> superseded. Eight of 31 wards had no rainfall record and the labels were reading that
> silence as "no event", which inflated both models; A2 then failed a newly sealed season.
> This document is kept as written. The corrected figures and the measurements are in
> [`docs/ACCURACY_CORRECTION.md`](docs/ACCURACY_CORRECTION.md).

Every claim here is checked by a command, not asserted. Run it yourself:

```powershell
python standalone/jobs/audit.py
```

**Status: 29 delivered · 11 partial · 0 gaps.** Every "partial" is a real-world data gap
with the thing that would close it named beside it. Nothing is partial because the code is
unfinished.

---

## 1. The twelve alerts from the blueprint

| Code | Alert | Runs? | Proven? |
|---|---|---|---|
| **A1** | Dry harvest window | yes, 31 wards | **ROC-AUC 0.948**, and **0.916** on two sealed seasons |
| **A2** | Heavy rain, 48 hours | yes, 31 wards | **0.867**, catches **52%** of storms, calibration gap **0.000** |
| **A3** | Aflatoxin | yes, 31 wards | matches published ASABE D245.6 tables |
| **A4** | Field flooding | yes, 31 wards | beat the ward average on **3 of 3** unseen floods |
| **A5** | Dryer booking | yes, 24 slots, **12 routed stops** | allocation, not a risk score |
| **B1** | River flooding | yes, 30 wards | **not validated** — 9-day lead measured on one event |
| **B2** | Flash flooding | yes, 31 wards | ward ranking validated; no sub-daily ground truth exists |
| **B3** | Rift Valley fever | yes, 75 wards, capped at WATCH | **failed its own 2018 test. Published.** |
| **B4** | Drought, 48 days | yes, 160 wards | beats climatology **and** persistence, 6 counties, both ENSO phases |
| **B4_OBS** | Drought now | yes, 160 wards | a measurement, not a forecast — nothing to validate |
| **C1** | Cholera | yes, 171 wards | **uncalibrated** index, county level |
| **C2** | RVF, human | routing rule off B3 | 4 SMS templates ready |
| **C3** | Aflatoxin food safety | routing rule off A3 | 4 SMS templates ready |

**751 scored rows · 196 wards · 7 counties · 490 alerts drafted.**

---

## 2. The stack, with no Oracle anywhere

| Was | Now | Cost |
|---|---|---|
| Oracle Autonomous Database | PostgreSQL 18, running on your laptop | 0 |
| APEX pages | Streamlit, **16 pages** | 0 |
| ORDS REST | FastAPI, **16 endpoints** | 0 |
| DBMS_SCHEDULER | GitHub Actions cron, 03:30 UTC | 0 on a public repo |
| Oracle Spatial | ward polygons as JSONB, **196 of 196** | 0 |
| Wasiliana | Africa's Talking, sandbox tier | 0 |

The models were exported as **38 coefficients and a 102-step lookup table**, so scoring is
a `SELECT`. That is why the port off Oracle changed **no number at all**.

---

## 3. The phone side, working end to end

Verified by running it, not by reading it:

```
dial              → language screen (the only bilingual screen)
2                 → English menu
2*2*1*1*1         → Registered, Balambala. You will receive alerts in English.
1                 → WATCH Cholera risk after flooding
3*3*4             → report filed as NEEDS_REVIEW
```

That wrote a real subscriber (`farmer`, `en`, consented, Balambala) and a real report
(`abortion`, 4 animals, `NEEDS_REVIEW`) into the database.

**Try it yourself:** the dashboard's first page, **Try it on a phone**, is a working
handset wired to the same `ussd.handle()` that Africa's Talking calls. What you press
really happens.

### The gates that stop a model texting a farmer unsupervised

| Gate | Evidence |
|---|---|
| No model sends anything | 490 alerts sit at `PENDING_APPROVAL` |
| Only a named human approves | `approved_by` is written, `/jobs/send` refuses anything else |
| Consent is required | demo handset #4 never consented and correctly receives nothing |
| Role must match | a farmer does not get a vaccination message |
| Cooldown + weekly cap of 3 | floods and disease override the cap; drought does not |
| Two switches before a real SMS | `AT_ENVIRONMENT=live` **and** `SEND_ENABLED=true` |
| One alert = one SMS | 0 of 490 messages exceed 160 characters |

---

## 4. The dashboard, 16 pages

| Section | Pages |
|---|---|
| **Try it** | Try it on a phone — a live USSD handset |
| **Today** | Ward risk map · One ward · The season ahead |
| **Farmers** | Wet maize and dryers · Tomorrow's lorry run |
| **Herders** | Drought and grazing · Vet priority |
| **Health** | Health watch |
| **The people it serves** | What a farmer sees · Cooperative view |
| **Operations** | Reports from the ground · Alert approvals |
| **Evidence** | The service record · The proof · For insurers and lenders |

Maps are **full-width filled ward polygons**, coloured by decision, clickable, with the
detail panel underneath rather than stealing half the screen. Every page carries a legend
saying what ACT, WATCH, ABSTAIN and NONE *mean*.

**Two of the eleven APEX pages are deliberately not built:** "Ask Ngao" needs Oracle
Select AI, and animating the 2006 RVF replay would flatter a rule that failed its test.

---

## 5. Where it stands against what you asked for

| You asked | Status |
|---|---|
| Deploy everything solo, without Oracle | **done** — PostgreSQL 18 live with all 751 rows |
| Africa's Talking free tier | **done** — sandbox sender, 3 callbacks, two safety switches |
| FastAPI | **done** — 16 endpoints |
| PostgreSQL | **done** — 26 tables, 9 views, your own database |
| Keep team's copy somewhere, not linked | **done** — private `trevorblue/ngao-team-archive`, 14 branches |
| Your own unlinked repo | **done** — `trevorblue/mvuasmart`, public, **not a fork** |
| Real maps with shading and hover | **done** — 196 polygons, click for detail |
| Multiple pages, not one | **done** — 16 |
| Pages for farmers, co-ops, insurers | **done** |
| Routing with real locations | **done** — 12 collection points, 3 routes, 194 km |
| Dryers: real data + labelled demo | **done** — 4 NCPB sites, `demo_fields` names each invented column |
| RVF as decided | **done** — two-stage, ACT unreachable without a vet-confirmed report |
| Sealed holdout shown and replayed | **done** — the Proof page, read live from the manifests |
| Teammate's seasonal model included | **done** — The season ahead page |
| USSD try-it, highlighted | **done** — first page in the sidebar |
| Self-praise off the dashboard | **done** — moved to `docs/ENGINEERING_RECORD.md` |
| Confirm all services delivered | **done** — `python standalone/jobs/audit.py` |

---

## 6. The eleven partials, and what closes each

| What | Why | What would close it |
|---|---|---|
| B1 unvalidated | never tested against an observed flood | the 2019 and 2020 Tana crossings are available |
| B3 unvalidated | failed 2018; stage 2 needs ground reports | community reporting in the herder counties |
| C1 uncalibrated | reported cases measure surveillance, not disease | nothing. This one is structural and should stay labelled |
| C2, C3 no rows | routing rules, they fire off B3 and A3 | nothing — correct as designed |
| 6 co-ops without a ward | county pages name a sub-county and stop | one phone call per county co-operative officer |
| Dryer capacity, hours, phone, GPS | published nowhere | one call to NCPB Eldoret |
| Collection points derived | no market list is published | a surveyed list; the code does not change |
| Feature table empty | scores load from CSV | `python data/pipelines/04_ee_export.py` |
| Subscribers all demo | nobody has registered yet | real registrations through USSD |
| Grazing caps estimated | ward area × VCI3M at a chosen stocking rate | county livestock office figures |
| B4_OBS "not a forecast" | it is a measurement | nothing — correct as designed |
| Mandera and Kilifi no B3 | Earth Engine rate-limited their ERA5 | re-run the export |

---

## 7. Running it

```powershell
streamlit run standalone/dashboard/app.py          # http://localhost:8501
uvicorn standalone.api.main:app --port 8000        # http://localhost:8000/docs

python standalone/jobs/run_daily.py --skip-export  # score, load, draft
python standalone/jobs/build_routes.py             # tomorrow's lorry run
python standalone/jobs/audit.py                    # is everything delivered?
```

Settings live in `.env`, which is gitignored. `python -m standalone.config` prints what it
read without printing the password.

**To put it online for someone else to test:** Neon for the database (free), Streamlit
Community Cloud for the dashboard (free). One line of `.env` changes; no code does.

---

## 8. Where the code lives

| Repo | Contents |
|---|---|
| **`trevorblue/mvuasmart`** | your deployment repo. Not a fork. 440 files, 78 commits |
| `trevorblue/ngao-team-archive` | **private.** The team's 14 branches, exact copy |
| `trevorblue/NGAO` | the old fork, kept as a spare |

`origin` and `chris` have their push URLs disabled, so `git push` cannot reach the team's
repos by accident.

Methodology, the failed test, all 14 bugs found and the honesty constraints:
**`docs/ENGINEERING_RECORD.md`**.
