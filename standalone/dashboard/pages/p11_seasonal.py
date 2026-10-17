"""The seasonal outlook: the v3 model, and the official forecasts it sits beside.

This is the one model on the dashboard that was not built here. `ngao-seasonal-v3` is the
team's seasonal model and it answers a different question from everything else: not "will
it rain in 48 hours in this ward" but "will the October-December season be wet across
this region of Kenya". Different timescale, different geography, different data - ocean
temperatures and winds measured in September, not a weather forecast.

It is included rather than ignored because the two answer different questions and a
farmer needs both: the season tells you whether to plant at all, the 48-hour forecast
tells you whether to cover what you already harvested.

It is also presented with its own caveat quoted in full, because that caveat is unusually
honest and deleting it would misrepresent the model: all wards in a season move together,
so ten years of data is effectively ten observations, and the confidence interval is wide.
"""
from __future__ import annotations

import json
import os

import pandas as pd
import streamlit as st

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
V3 = os.path.join(ROOT, "backend", "seasonal", "model", "ngao_seasonal_v3.json")
CTX = os.path.join(ROOT, "data", "models", "artifacts")
REPORT = os.path.join(ROOT, "data", "models", "seasonal_v3", "REPORT.md")


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


st.title("The season ahead")
st.caption("October to December 2026, across regions of Kenya. A different question, at "
           "a different scale, from the ward alerts.")

m = load(V3)
tabs = st.tabs(["What it says", "How good it is", "The ocean indices",
                "Official outlooks beside it"])

with tabs[0]:
    if not m:
        st.error(f"Model file not found at {V3}. It lives in the team's backend/ "
                 "directory; this page reads it and does not modify it.")
    else:
        c = st.columns(4)
        c[0].metric("Model", m.get("name", "?"))
        c[1].metric("Season", m.get("season", "?"))
        c[2].metric("Built", m.get("built_at", "?"))
        c[3].metric("Regions", m.get("regions", {}).get("count", "?"))
        st.caption(f"Issued at: {m.get('issue_point', '')}")

        st.info("""
**What this model is, in one line.** It reads the temperature of the Indian Ocean and the
winds above it at the end of September, and from that estimates whether the
October-December rains will be wet across each of six regions of Kenya.

**What it is not.** It is not a ward-level forecast and not a weather forecast. All the
wards in a region share one answer, and that answer covers three months.
""", icon=":material/public:")

        st.subheader("The six regions")
        regs = m.get("regions", {})
        pts = regs.get("wards") or []
        if pts:
            df = pd.DataFrame(pts, columns=["lat", "lon", "region"])
            st.caption(regs.get("method", ""))
            k = st.columns(2)
            k[0].metric("Wards mapped", f"{len(df):,}")
            k[1].metric("Regions", int(df.region.nunique()))
            # Region ids run south to north, so a sequential colour reads as geography.
            palette = [[33, 102, 172], [67, 147, 195], [146, 197, 222],
                       [244, 165, 130], [214, 96, 77], [178, 24, 43]]
            df["colour"] = df.region.map(lambda r: palette[int(r) % len(palette)])
            import pydeck as pdk
            st.pydeck_chart(pdk.Deck(
                layers=[pdk.Layer("ScatterplotLayer", df, get_position=["lon", "lat"],
                                  get_fill_color="colour", get_radius=4000,
                                  pickable=True)],
                initial_view_state=pdk.ViewState(latitude=0.5, longitude=37.8, zoom=5),
                map_style="road",
                tooltip={"text": "region {region}"}), height=460)
            st.caption("Region ids run south (0) to north (5). Each point is a ward "
                       "centroid, coloured by the region it was clustered into.")
            st.dataframe(
                df.groupby("region").size().rename("wards").reset_index(),
                width="stretch", hide_index=True)

        if m.get("caveats"):
            st.warning(f"**The model's own caveat, quoted in full.** {m['caveats']}",
                       icon=":material/warning:")

with tabs[1]:
    st.subheader("Measured on seasons it had never seen, 2016-2025")
    if os.path.exists(REPORT):
        txt = open(REPORT, encoding="utf-8").read()
        # The report's own tables, rendered rather than retyped, so this page cannot
        # drift away from the measured result.
        st.markdown(txt[txt.find("## Test scores"):txt.find("## Differences")]
                    if "## Test scores" in txt else txt[:4000])
    else:
        st.caption(f"Report not found at {REPORT}")

    st.markdown("""
**Read the confidence interval, not the headline.** ROC-AUC 0.774 sounds strong, and the
90% interval is **0.43 to 0.90**. The bottom of that range is worse than a coin toss.

That is not a flaw in the measurement, it is the honest consequence of the data: every
ward in a season moves together, so ten years of ward-seasons is effectively **ten**
observations, not thousands. No amount of wards makes it more.

**Where it clearly failed.** The backtest table shows 2020, 2022, 2024 and 2025: seasons
that were wet, which the ocean conditions of the preceding June to September did not
explain. 2020 observed 0.39 against a predicted 0.05. That is a miss, and it is in the
table rather than in a footnote.

**Where it clearly worked.** 2019 observed 1.00 against 0.80 predicted, and 2023 observed
0.71 against 0.80. Both El Nino seasons.
""")
    st.info("Compare this with B4, the 48-day drought forecast on the Drought page. B4 is "
            "validated against two baselines in six counties and in both ocean phases. "
            "This seasonal model is directional. Both are useful; only one of them is "
            "proven, and the dashboard says which.", icon=":material/compare_arrows:")

with tabs[2]:
    st.subheader("The ocean, year by year")
    if m and m.get("indices"):
        idx = pd.DataFrame(m["indices"]).T
        idx.index.name = "year"
        st.dataframe(idx.reset_index(), width="stretch", hide_index=True)
        feats = m.get("features", {})
        st.markdown("**What each index is**")
        for k, v in feats.items():
            st.markdown(f"- **{k}** — {v}")
        plot = [c for c in ("dmi", "nino34", "slp_grad", "u850_ceio") if c in idx.columns]
        if plot:
            st.line_chart(idx[plot].astype(float))
            st.caption("DMI is the Indian Ocean Dipole: the western ocean minus the "
                       "eastern. Positive DMI pushes rain towards East Africa. Nino34 is "
                       "the Pacific El Nino index.")
    else:
        st.caption("No indices in the model file.")

with tabs[3]:
    st.subheader("What the official forecasters say")
    st.caption("Ngao does not replace KMD or ICPAC. These are their published statements, "
               "stored with their URLs and validity dates so a claim can be traced.")
    found = sorted(f for f in os.listdir(CTX) if f.startswith("seasonal_context_"))
    if not found:
        st.info("No seasonal context artefact. Run data/models/seasonal_context.py")
    else:
        ctx = load(os.path.join(CTX, found[-1]))
        if ctx:
            st.caption(f"Snapshot: {ctx.get('snapshot_name')}  ·  "
                       f"published {ctx.get('published_at')}")
            for s in ctx.get("sources", []):
                with st.container(border=True):
                    st.markdown(f"**{s.get('organization')}** — {s.get('title')}")
                    st.caption(f"valid {s.get('valid_from')} to {s.get('valid_to')}  ·  "
                               f"{s.get('geographic_scale', '')}")
                    for r in s.get("rainfall_statements", []):
                        st.markdown(
                            f"- {r.get('area')}: **{r.get('event')}** — "
                            f"{r.get('probability_percent')}% {r.get('qualifier', '')}")
                    for n in s.get("notes", []):
                        st.caption(f"Note: {n}")
                    if s.get("url"):
                        st.markdown(f"[source]({s['url']})")
            st.warning("The notes matter. Two statements about different areas and "
                       "different rainfall events must not be multiplied together into "
                       "one Kenya-wide probability - which is exactly the mistake a "
                       "slide deck makes.", icon=":material/warning:")
