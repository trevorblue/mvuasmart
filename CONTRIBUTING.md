# Contributing

**Written for: anyone who wants to build on this, fix something, or add a county.**

Ngao sends instructions to farmers and herders who will act on them. That makes a wrong
number more expensive than a missing one, and it is the reason for most of the rules
below. Everything else is ordinary.

---

## Getting it running

```bash
git clone https://github.com/trevorblue/mvuasmart.git
cd mvuasmart
pip install -r standalone/requirements.txt

cp standalone/.env.example .env        # then set DATABASE_URL
./standalone/setup.ps1                 # creates the database, loads the data

python standalone/jobs/audit.py        # confirms it worked
```

`audit.py` is the test that matters. It checks all 13 alert types, the data, the phone
side and the honesty constraints against a live database, and prints `DELIVERED`,
`PARTIAL` or `MISSING` with evidence for each. **If your change breaks something, this
is where it shows.**

Read [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) before changing anything structural.

---

## The rules that are not negotiable

These are not style preferences. Each one exists because breaking it previously produced
a plausible wrong answer that nobody noticed.

### 1. A number must be traceable to a measurement

Every probability comes from a model that was fitted and calibrated, or from a rule whose
threshold is cited in its docstring — `rules.py` names Anyamba for Rift Valley fever,
Temba for aflatoxin, Nobre for HAND, GloFAS for the 30% member share.

**Do not invent a threshold.** If you need one and no published source gives it, fit it
and say in the `validation` column that it was fitted.

### 2. A confidence number is blank unless it means something

560 of 751 rows carry no `confidence_pct`, and that is correct. A calibrated probability
already *is* the uncertainty; a second number beside it is decoration.

It is filled only where something real was measured — for A2, the share of five forecast
runs that agree; for B4, the blend weight between model and persistence.

The pre-port dashboard showed a confidence of 55 to 84 whether the decision was `NONE` or
`ACT`. That is the failure this rule exists to prevent.

### 3. Demo data may fill a screen, never a metric

Mark it `is_demo = TRUE`. The database enforces the rest:

```sql
CHECK (NOT (is_demo AND confidence_pct IS NOT NULL))
```

Where a row mixes real and invented fields — the dryer register does — name the invented
columns in a `demo_fields` column rather than marking the whole row fake. NCPB Ziwa is a
real depot with a real dryer at a guessed capacity; calling the row fake throws away a
true fact and calling it real launders an invented one.

### 4. Nothing may use data published after its issue date

Every feature row carries `available_date`. Every query filters on it. The database
refuses a row where it precedes `feature_date`.

If you add a data source, work out **when it actually publishes** and set
`available_date` accordingly. CHIRPS is about three weeks late. Getting this wrong makes
a model look excellent and perform badly, which is the worst failure mode available.

### 5. An honest failure stays published

B3 failed its own pre-registered test. C1 cannot be calibrated. Both still run, and both
say so in the `validation` column of every row they produce.

**Do not quietly improve a validation string.** If a model gets better, re-run the test
and record what the new run measured.

### 6. The sealed holdout may not be reopened

`seasons.open_split(..., "score")` raises `SealedHoldout` unless predictions have been
hashed first, and `check_frozen()` refuses a rerun whose predictions differ.

It was opened once, on 16 October 2026. Everything since is contaminated by knowing the
answer. If you need a fresh unbiased estimate, **seal a new split** — do not reuse that
one.

---

## Making a change

```bash
git checkout -b short-description-of-the-change
```

**Before opening a pull request:**

```bash
python standalone/db/check_sql.py      # SQL parses, no Oracle syntax
python standalone/jobs/audit.py        # every service still delivers
python -m pytest data/models/tests     # the model tests
```

If you touched the dashboard, render every page — a syntax check does not catch a broken
query:

```bash
python -c "
import glob, sys, os
sys.path[:0] = ['.', 'standalone', 'standalone/dashboard']
from standalone.config import load_env; load_env()
from streamlit.testing.v1 import AppTest
for p in sorted(glob.glob('standalone/dashboard/pages/*.py')):
    at = AppTest.from_file(p, default_timeout=240).run()
    print(('FAIL ' if at.exception else 'ok   ') + os.path.basename(p))
"
```

If you touched a palette, **run the validator rather than looking at it**:

```bash
python standalone/dashboard/validate_palette.py "<hex,hex,...>" --mode light --pairs all
```

Colour safety is computable. Eyeballing it is how ACT and NONE ended up 4.1 apart under
deuteranopia — invisible to roughly one man in sixteen — while looking perfectly fine to
everyone who had reviewed it.

---

## Things that would genuinely help

Roughly in order of how much they would improve the service.

| | What | Why it matters |
|---|---|---|
| **1** | **Confirm the six cooperatives whose ward is unknown** | one phone call per county office converts six real organisations from unreachable to reachable, with no modelling at all |
| **2** | **A surveyed list of collection points** | routing currently uses ward centroids. Real market locations change the data, not a line of code |
| **3** | **Real dryer capacity and opening hours** | the ordering of the dryer plan is real because it comes from A2; the timing is invented |
| **4** | **ERA5-Land for Mandera and Kilifi** | Earth Engine rate-limited those exports, so neither county gets B3 |
| **5** | **The 2019 and 2020 Tana crossings** | B1's nine days of warning rests on one event. Two more would make it a finding |
| **6** | **Grazing capacity from the county livestock office** | the current figures are estimated from ward area and measured vegetation, and every name ends in `(est.)` |
| **7** | **A second county with a forecast archive** | calibration outside Uasin Gishu is unestablished, which is the honest limit on the commercial claim |

Notice that **six of the seven are data, not code.** That is where this system is
actually short.

---

## Translation

Alert copy lives in `alert_template`, four rows per hazard: warning and watch, Kiswahili
and English.

Two constraints when writing copy:

- **160 characters.** One alert is one SMS, which is the whole unit economics. A body at
  161 doubles the cost. The approvals page counts characters and flags any that spill.
- **One action per message.** A farmer reading on a feature phone in a field needs to
  know what to do, not what the model thinks.

`02_alert_types.sql` raises if any hazard has fewer than four rows. An incomplete set
discards alerts silently — that is how 34 wards once lost theirs with no error anywhere.

Other Kenyan languages would be welcome. The schema takes a two-letter code and the USSD
flow asks on the first screen, so adding one is data plus a `CHECK` constraint.

---

## Style

Match what is there. Specifically:

- **Comments explain why, not what.** `rules.py` cites the paper a threshold came from.
  That is the comment worth writing.
- **Name the failure in the comment** when code exists because something broke. Several
  functions here carry a line about the bug they prevent, and those lines are the reason
  nobody reintroduces it.
- Python: 4 spaces, ~90 columns, type hints on anything public.
- SQL: lower-case keywords in Python strings, upper-case in `.sql` files, always
  re-runnable.

---

## Reporting something wrong

Open an issue with:

- what you expected and what happened
- the output of `python standalone/jobs/audit.py`
- the ward and alert type, if it is about a specific number

**If you have found a wrong number that reached a phone, say so in the first line.**
That is a different class of problem from a broken chart, and it should be read first.

---

## Licence

MIT. By contributing you agree your work is published under it.

The datasets carry their publishers' own terms, which MIT does not cover.
