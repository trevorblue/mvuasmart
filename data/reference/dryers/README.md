# Grain dryer sites for the A5 booking alert

## Two files, and the line between them

| File | What is in it |
|---|---|
| `dryer_sites.csv` | **Only what a published source states.** Unknown fields are left blank. |
| `dryer_sites_demo.csv` | The same sites with the blanks filled so the booking screen runs. Every filled field is named in `demo_fields` and the row carries `is_demo=1`. |

**The rule: `dryer_sites_demo.csv` may drive a screen. It may never produce a number
anyone claims as performance.** The database already enforces the same split, with
`is_demo` on alerts and messages and `v_scorecard` excluding demo rows.

## What is real

| Site | Ward | Dryer | Evidence |
|---|---|---|---|
| NCPB Eldoret silo complex | Eldoret town, exact ward unverified | Yes | North Rift driers are in the Kitale, Moi's Bridge and Eldoret silos. First 100 mobile grain dryers flagged off at the Eldoret depot. NCPB aflatoxin testing laboratory is in Eldoret. |
| NCPB Moi's Bridge silo | **Moi's Bridge (27017)** | Yes | Same North Rift silo list. Rail-linked silo complex. |
| NCPB Ziwa depot | **Ziwa (27031)** | Yes | Mobile dryers witnessed in operation at Ziwa. |
| NCPB Ainabkoi depot | **Ainabkoi/Olare (27001)** | Requested, not confirmed | The county commissioner asked NCPB to install dryers at Turbo, Ziwa and Ainabkoi. |

Two of these fall inside wards Ngao already alerts on, so A5 joins to our ward table
without any invented geography.

Also real, and used by A3 rather than A5:

* **NCPB intake moisture target 13.5%.** Depots without a dryer accept grain only at
  13.5%. Our `SAFE_STORAGE_PCT` is 13.0%, so Ngao advice is slightly stricter than the
  NCPB intake gate, which is the right direction.
* **Maximum moisture accepted for drying: about 18%.**
* **Drying charge: around KSh 20 per moisture point per bag** after a cut from KSh 40.
  Sources disagree on whether the bag is 50 kg or 90 kg, and other reports give KSh 30
  per point or KSh 70 per 90 kg bag. Treat the figure as indicative.
* **NCPB aflatoxin testing laboratories: Nakuru, Eldoret, Kitale, Meru, Machakos.**
  The Eldoret laboratory is what makes the A3 test-it advice actionable in Uasin Gishu.

## What is not published, and is therefore demo-filled

`capacity_tonnes_per_day`, `operating_hours`, `contact_phone`, `latitude`, `longitude`.

No public source gives these per depot. They need one call to the NCPB North Rift
regional office in Eldoret, or a county agriculture office request. Until then the A5
screen runs on the demo file and says so.

## Honest limits

1. Coordinates in the demo file are approximate town centroids, not surveyed depot
   gates. They must not be used for routing distances a farmer would act on.
2. Which depots have **working** dryers changes year to year. A dryer at the Eldoret
   depot burned down in January 2018 and drying was suspended. Dryer status needs
   re-checking each season, not reading once.
3. The national programme of 200 mobile dryers means sites can appear that are not in
   any list yet, including cooperative and community-based ones.

## Sources

* Business Daily, NCPB opens maize dryers in bid to cut post-harvest losses
* Business Daily, Boost for cereal farmers as drying costs slashed
* Citizen Digital, CS launches distribution of mobile grain dryers to curb post-harvest losses
* Kenya News Agency, First batch of 100 grain dryers flagged off
* People Daily, NCPB to dry farmer grains at reduced prices
* The Star, Fire destroys second maize dryer at NCPB depot (January 2018)
* Milling MEA, NCPB opens countywide stores
