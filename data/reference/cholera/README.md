# Kenya cholera case data for the C1 alert

## What the source is

Kenya publishes no open county-level cholera dataset. The nearest public record is the
WHO AFRO **Kenya Emergency Preparedness and Response Weekly Bulletin**, a PDF whose
second page carries a table titled "Summary of Health Emergencies in Kenya".

`../../pipelines/06_cholera_bulletins.py` downloads those PDFs and parses them.

## What comes out, and how much to trust each part

| Field | Reliability |
|---|---|
| National cumulative cases, confirmed, deaths, case fatality rate, reporting start, grade | **Structured table row. Reliable.** |
| Case counts per county | **Parsed from the narrative paragraph.** Only present where the bulletin states a number against a county name. |

Extracted so far:

| Bulletin | National cumulative | Deaths | Counties parsed |
|---|---|---|---|
| 12 March 2025 | 42 | 1 | Migori 21 |
| 27 April 2025 | 171 | 9 | Kisumu 37, Nairobi 6 |

Both agree with the bulletin text, which reports forty three new cases, 37 from
Kisumu and 6 from Nairobi.

## A bug worth recording

The first version of the parser read a fixed 1,200 characters after the word "Cholera".
That window ran past the cholera paragraph into the next rows of the same table, and it
attributed **Kisii 26** (probable waterborne illness), **Mandera 8** (acute respiratory
illness) and **Mombasa 2** (Mpox) to cholera. The counts looked completely plausible and
were silently wrong.

`cholera_narrative()` now cuts the text at the next event name in the table. Anyone
extending `OTHER_EVENTS` should re-check that no other disease bleeds in.

## The limit that decides how C1 can be built

**The finest geography available is the county. Ngao alerts by ward.**

So C1 can be built and scored at **county level only**. A ward-level cholera number
would have to be invented, and this pipeline will not produce one. Ward-level work needs
Ministry of Health line lists, which are not public.

On screen C1 must therefore read "cholera risk elevated in Tana River County", never
"in Bura ward".

Two further limits:

1. Counts are **cumulative for an outbreak, not weekly incidence.** Week-on-week change
   has to be differenced, and can go backwards when a bulletin restates a total.
2. **Automatic discovery of bulletin URLs does not work.** The AFRO Kenya publications
   page returned zero PDF links and the direct bulletin path 404s, so URLs have to be
   gathered by search and listed in `urls.txt` before `fetch` will take them.

## Usage

    python data/pipelines/06_cholera_bulletins.py discover   # try to list bulletin URLs
    python data/pipelines/06_cholera_bulletins.py fetch      # download what urls.txt lists
    python data/pipelines/06_cholera_bulletins.py extract    # parse PDFs into CSV
