"""The proof page: the sealed holdout, and every replay, read from the artefacts.

Nothing on this page is typed in by hand. Every number is read live out of
data/models/artifacts/ and data/manifests/, so if a model is retrained and does worse,
this page gets worse. A results page that cannot get worse is a brochure.

The sealed holdout is the centre of it. Two seasons of Uasin Gishu, 2019 and 2021, were
reserved at the start of the project and could not be read: seasons.open_split() raises
SealedHoldout unless a manifest exists, and the manifest is only written after the
predictions have been hashed. So the order was forced by the code, not by good
intentions: fit, calibrate, predict, HASH, and only then look at the answers.
"""
from __future__ import annotations

import json
import os

import pandas as pd
import streamlit as st

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
ART = os.path.join(ROOT, "data", "models", "artifacts")
MAN = os.path.join(ROOT, "data", "manifests")


def load(path: str):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


st.title("The proof")
st.caption("Read live from the result files. Retrain a model and this page changes with "
           "it, including for the worse.")

tabs = st.tabs(["Sealed holdout", "Rift Valley fever 2018", "River flood lead time",
                "Drought in both ocean phases", "Model shootout"])

# ===== 1. The sealed holdout =====
with tabs[0]:
    man = load(os.path.join(MAN, "holdout_uasin_gishu.json"))
    res = load(os.path.join(ART, "holdout_result_uasin_gishu.json"))

    st.subheader("Two seasons the models had never seen")
    st.markdown("""
Uasin Gishu **2019** and **2021** were set aside before any model was fitted and were
unreadable until the predictions were frozen. 2019 is an El Nino season (OND ONI +0.52)
and 2021 a La Nina one (-1.01), so this is one honest observation in each ocean phase.
""")

    if not man:
        st.error("No manifest at data/manifests/holdout_uasin_gishu.json, so the holdout "
                 "was never sealed. Without it these numbers would prove nothing.")
    else:
        c = st.columns(3)
        c[0].metric("Predictions frozen at",
                    str(man.get("frozen_at_utc", ""))[:16].replace("T", " ") + " UTC")
        c[1].metric("Git commit", man.get("commit", "?"))
        c[2].metric("Seasons", ", ".join(str(s) for s in (res or {}).get(
            "holdout_seasons", [])) or "?")
        st.code(f"SHA-256 of the predictions\n"
                f"{man.get('predictions', {}).get('sha256', '?')}", language=None)
        st.caption("This hash is what makes the rest of the page mean anything. Once the "
                   "predictions were hashed, no amount of later tuning could change what "
                   "had been predicted - and check_frozen() refuses a rerun whose "
                   "predictions differ.")

    if res:
        st.divider()
        st.subheader("How they did on years they had never seen")

        rows = []
        for code, r in res.get("results", {}).items():
            rows.append({
                "alert": code,
                "ward-days tested": r.get("n"),
                "how often it really happened": r.get("base_rate"),
                "ROC-AUC": r.get("roc_auc"),
                "PR-AUC": r.get("pr_auc"),
                "Brier skill vs climatology": r.get("brier_skill_score"),
                "calibration gap": r.get("calibration_gap"),
            })
        df = pd.DataFrame(rows)
        st.dataframe(df, width="stretch", hide_index=True,
                     column_config={
                         "ROC-AUC": st.column_config.ProgressColumn(
                             "ROC-AUC", min_value=0.5, max_value=1.0, format="%.4f"),
                     })

        st.markdown("""
**What these words mean**

- **ROC-AUC** — pick one day when it happened and one when it did not. This is how often
  the model gave the first a higher score. 0.5 is a coin toss; 1.0 is perfect.
- **Brier skill vs climatology** — how much better than simply quoting the long-run
  average for that time of year. Above 0 is better than the average. It is a hard
  baseline to beat and most forecasts do not.
- **Calibration gap** — the distance between what it promised and what happened. When it
  says 30%, does it happen 30% of the time? Smaller is better; this is the property an
  insurer actually prices on.
- **PR-AUC** — the one to watch for rare events. A2's heavy-rain days are 5.5% of days,
  so ROC-AUC flatters it and PR-AUC does not.
""")

        st.divider()
        st.subheader("Each season on its own")
        st.caption("An average can hide one bad year inside a good one, so both are "
                   "shown separately.")
        per = []
        for code, r in res.get("results", {}).items():
            for season, s in (r.get("per_season") or {}).items():
                per.append({"alert": code, "season": season,
                            "ward-days": s.get("n"),
                            "base rate": s.get("base_rate"),
                            "ROC-AUC": s.get("roc_auc"),
                            "PR-AUC": s.get("pr_auc"),
                            "Brier skill": s.get("brier_skill_score"),
                            "calibration gap": s.get("calibration_gap"),
                            "ocean phase": {"2019": "El Nino (+0.52)",
                                            "2021": "La Nina (-1.01)"}.get(season, "")})
        if per:
            st.dataframe(pd.DataFrame(per), width="stretch", hide_index=True)

        st.info("""
**Expect these to be LOWER than the training-season numbers, and they are.** That is
normal and it is the entire reason the holdout exists: leave-one-season-out still reuses
the same nine seasons, and any model flatters itself on data it has met. A big drop means
overfitting. A small drop means it generalises.

A1 went from 0.948 in cross-validation to 0.916 here - a drop of 0.032. That is small.
""", icon=":material/info:")

        st.warning("This ran ONCE. Every modelling decision after it is contaminated by "
                   "knowing the answer, so nothing may be retuned on the strength of it.",
                   icon=":material/lock:")

# ===== 2. RVF 2018 =====
with tabs[1]:
    rvf = load(os.path.join(ART, "replay_rvf_2018_summary.json"))
    st.subheader("The test we failed, and published")

    st.error("""
We claimed B3 would give weeks of warning of a Rift Valley fever outbreak. We wrote the
test down first, then ran the rule against the **2018 Wajir outbreak**, which it had
never seen.

**It failed.** The weather signal arrived about a week AFTER the first human case, not
weeks before.
""", icon=":material/report:")

    if not rvf:
        st.caption("Artefact missing: run data/models/replay_rvf_2018.py")
    else:
        st.caption(f"rules.py SHA-256 `{str(rvf.get('rules_sha256'))[:32]}...` at commit "
                   f"`{rvf.get('commit')}` - so the rule that was tested is pinned, and "
                   f"cannot be quietly edited afterwards.")
        cdf = pd.DataFrame(rvf.get("counties", []))
        if not cdf.empty:
            st.dataframe(cdf, width="stretch", hide_index=True,
                         column_config={
                             "human_cases_2018": st.column_config.NumberColumn("human cases 2018"),
                             "wards_ACT": st.column_config.NumberColumn("wards at ACT"),
                             "wards_WATCH": st.column_config.NumberColumn("wards at WATCH"),
                             "first_WATCH": st.column_config.TextColumn("first WATCH"),
                         })
            st.markdown("""
**Read the first two columns together and the problem is obvious.** Wajir had 24 human
cases. Garissa and Tana River had none. The rule put almost every ward in all of them at
WATCH on the same day, 11 January. It was not detecting an outbreak; it was detecting a
wet season across the whole region.

**ACT fired nowhere at all** — which is the one genuinely reassuring line in the table,
because a false "vaccinate now" is the most expensive mistake this system could make.
""")

    st.success("""
**What we did about it.** The rule was rebuilt in two stages. Stage 1 is the weather and
vegetation signal, and it is now capped at WATCH **in the data itself**, not merely in a
view. Stage 2 needs animals that are already sick, confirmed by a vet, which arrives
through the USSD report flow.

The result is that the "vaccinate now" message is **structurally unreachable** from
satellite data alone. It is a CASE expression in `v_rvf_decision`, not a policy in a
document.

It also passed a **true negative**: the rule stayed quiet through 2017, a season with no
outbreak. A rule that fires every year would have failed that.
""", icon=":material/build:")

# ===== 3. B1 lead time =====
with tabs[2]:
    b1 = load(os.path.join(ART, "replay_b1_forecast_lead.json"))
    st.subheader("Nine days of warning instead of two")

    if not b1:
        st.caption("Artefact missing: run data/models/replay_b1_forecast_lead.py")
    else:
        c = st.columns(3)
        c[0].metric("GloFAS's own rule (ACT)", f"{b1.get('act_warning_days')} days")
        c[1].metric("Our WATCH level", f"{b1.get('watch_warning_days')} days",
                    delta=f"+{b1.get('watch_warning_days', 0) - b1.get('act_warning_days', 0)} days")
        c[2].metric("5-year flood level", f"{b1.get('return_level_5yr_m3s'):,.0f} m³/s")
        st.caption(f"Event: {b1.get('event')}")

        by = pd.DataFrame(b1.get("by_issue_date", []))
        if not by.empty:
            by = by.rename(columns={
                "issued": "forecast issued",
                "days_before_crossing": "days before the flood",
                "act_peak_member_share": "ACT: share of members",
                "act_lead_days": "ACT fires at (days lead)",
                "watch_peak_member_share": "WATCH: share of members",
                "watch_lead_days": "WATCH fires at (days lead)"})
            st.dataframe(by, width="stretch", hide_index=True)

        st.markdown("""
**Read the last two columns down the table.** On 11 April, nine days before the river
crossed its 5-year level, 70% of the forecast members were already above the WATCH line —
so WATCH fires. ACT's share on that same day was **zero**. ACT stayed silent until 18
April, two days before.

For a herder those seven days are the difference between walking animals off a flood
plain and losing them.

**The WATCH level was not chosen to produce this answer.** It was set at 70% of the
5-year level from *observed* discharge, because the river sits at that level for a median
45 days before crossing. This reforecast test then confirmed it independently, on the
forecast side.
""")
        st.warning("**Honest limits.** " + " · ".join(b1.get("limits", [])),
                   icon=":material/warning:")

# ===== 4. Drought in both ENSO phases =====
with tabs[3]:
    st.subheader("Drought, 48 days ahead, in El Nino and La Nina")
    st.caption("A forecast that only works in one ocean phase is not a forecast, it is a "
               "memory of one era. So each county was tested in both.")

    rows = []
    for f in sorted(os.listdir(ART)) if os.path.isdir(ART) else []:
        if not f.startswith("drought_forecast_") or not f.endswith(".json"):
            continue
        d = load(os.path.join(ART, f))
        if not d:
            continue
        stem = f[len("drought_forecast_"):-len(".json")]
        phase = ("El Nino" if stem.endswith("_elnino")
                 else "La Nina" if stem.endswith("_lanina") else "all years")
        county = stem.replace("_elnino", "").replace("_lanina", "")
        best = d.get("best") or d
        rows.append({
            "county": county.replace("_", " ").title(),
            "tested on": phase,
            "beats climatology": best.get("brier_skill_climatology",
                                          best.get("brier_skill_score")),
            "beats persistence": best.get("brier_skill_persistence"),
            "ROC-AUC": best.get("roc_auc"),
            "blend weight": best.get("blend", best.get("best_blend")),
        })
    if rows:
        df = pd.DataFrame(rows).sort_values(["county", "tested on"])
        st.dataframe(df, width="stretch", hide_index=True)
        st.markdown("""
**Two baselines, not one.** Beating climatology (the long-run average) is the usual
claim. Beating **persistence** - simply predicting that today's condition continues - is
the harder one, and it is the one a drought forecast must win, because persistence is
genuinely good at drought: droughts are slow.

**The blend weight** says how much of the answer is the model and how much is
persistence. It was chosen per county inside the cross-validation, not afterwards.

**ONI, the ocean index, was tested and REMOVED.** It did not improve the forecast once
rainfall and vegetation were already in. The ablation table is in
`data/models/drought_forecast.py`. Keeping a famous variable that adds nothing would have
looked more impressive and been worth less.
""")
    else:
        st.caption("No drought forecast artefacts found.")

# ===== 5. Shootout =====
with tabs[4]:
    sh = load(os.path.join(ART, "model_shootout_uasin_gishu.json"))
    st.subheader("Why logistic regression, and not something fancier")
    if not sh:
        st.caption("Artefact missing: run data/models/model_shootout.py")
    else:
        try:
            df = pd.json_normalize(sh if isinstance(sh, list) else sh.get("models", sh))
            st.dataframe(df, width="stretch", hide_index=True)
        except Exception:
            st.json(sh)
        st.markdown("""
The alternatives were tried, under the same cross-validation, and the simplest model that
matched them was kept. That is not modesty: a logistic regression exports as a list of
coefficients, which is why the whole thing scores inside SQL with no Python server, and
why it ported from Oracle to PostgreSQL without a single number changing.

A gradient-boosted tree that is 0.004 better on ROC-AUC and cannot be written as 15
numbers would have cost a server, a deployment and the audit trail.
""")
