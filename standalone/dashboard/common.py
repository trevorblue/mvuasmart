"""Shared pieces for the Ngao dashboard: the connection, the queries, the map, the theme.

Why there is a shared module at all
-----------------------------------
docs/ORACLE_APEX.md defines eleven pages, each for a different audience: an agricultural
officer, a vet, a health officer, a drought committee, a judge. They read different views
but they must agree on what a colour means and on how a ward is drawn, or the same ward
looks different depending on which page you are on. That agreement lives here.

The map
-------
The APEX spec is explicit: "Map region (polygon layer from boundary_geojson) ... colour by
decision (Act red, Watch amber, Abstain grey + tooltip reason)". So the map draws filled
ward polygons with a hover tooltip, not a scatter of dots. 196 ward outlines come from
geoBoundaries ADM3 and live in wards.boundary.
"""
from __future__ import annotations

import os
import sys

import pandas as pd
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import load_env  # noqa: E402

load_env()

# Act red, Watch amber, Abstain grey, quiet green. One definition, every page.
DECISION_COLOUR = {
    "ACT":     "#D32F2F",
    "WATCH":   "#F9A825",
    "ABSTAIN": "#9E9E9E",
    "NONE":    "#2E7D32",
}
# The same colours as RGBA for the map layer. Alpha is high enough to read the fill and
# low enough to see the basemap's rivers and roads underneath, which matters because a
# flood alert is about where the water is.
DECISION_RGBA = {
    "ACT":     [211, 47, 47, 170],
    "WATCH":   [249, 168, 37, 170],
    "ABSTAIN": [158, 158, 158, 120],
    "NONE":    [46, 125, 50, 90],
}

SERVICES = {
    "FARM": "MvuaSmart - farmers",
    "HERD": "Ngao Mifugo - herders",
    "HEALTH": "Ngao Afya - health",
}

# What the four words actually mean, in plain language. Nobody should have to guess what
# "ACT" is, and a colour key that only gives the word is not a legend, it is a riddle.
DECISION_MEANING = {
    "ACT": ("Do it now",
            "The threshold is crossed. An SMS goes out telling people to take the "
            "action - harvest, cover the maize, move the animals, boil the water."),
    "WATCH": ("Get ready",
              "Conditions are building but the threshold is not crossed. People are told "
              "to prepare, not to act. Costs them nothing if it passes."),
    "ABSTAIN": ("We will not say",
                "The model refuses to answer, and the reason is recorded. An honest "
                "refusal is worth more than a guess dressed up as a number."),
    "NONE": ("Nothing to send",
             "Conditions are normal. No message goes out, which is the right answer most "
             "days and is why a quiet map is not a broken one."),
}

# Why a cell is empty. Each of these is a deliberate blank, not missing data, and the
# dashboard says which it is instead of printing n/a and leaving you to wonder.
BLANK_REASON = {
    "confidence_pct":
        "Blank on purpose. The probability already IS the uncertainty - a second "
        "number beside it would be decoration. It is filled only where something real "
        "was measured: for A2 the share of five forecast runs that agree, for B4 the "
        "blend weight between model and persistence.",
    "probability":
        "Blank on purpose for C1 and B4_OBS. C1 is an uncalibrated index, not a "
        "frequency, so '0.40' does not mean '40 in 100'. B4_OBS is a measurement of "
        "today, and a measurement has no probability.",
    "validation":
        "No measured result exists for this alert type yet, and it says so rather than "
        "borrowing another alert's number.",
}


def explain_blank(col: str) -> str:
    return BLANK_REASON.get(col, "No value recorded.")


def legend(expanded: bool = False) -> None:
    """The colour key, with what each word means. On every page that shows a decision."""
    cols = st.columns(4)
    for col, (k, (short, _)) in zip(cols, DECISION_MEANING.items()):
        col.markdown(
            f"<div style='background:{DECISION_COLOUR[k]};color:#fff;padding:6px 10px;"
            f"border-radius:4px;text-align:center'>"
            f"<b>{k}</b><br/><span style='font-size:12px'>{short}</span></div>",
            unsafe_allow_html=True)
    with st.expander("What these four words mean, and why a blank cell is a blank cell",
                     expanded=expanded):
        for k, (short, long) in DECISION_MEANING.items():
            st.markdown(f"**{k} — {short}.** {long}")
        st.divider()
        st.markdown("**Why you see empty cells**")
        for col, why in BLANK_REASON.items():
            st.markdown(f"- `{col}` — {why}")


def boot(title: str, icon: str = "shield") -> None:
    """Every page starts the same way, so the chrome does not drift between pages."""
    st.title(title)


@st.cache_resource
def engine():
    from sqlalchemy import create_engine
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        st.error("DATABASE_URL is not set. Put it in the .env file in the project root; "
                 "see standalone/.env.example.")
        st.stop()
    return create_engine(url.replace("postgres://", "postgresql://", 1), pool_pre_ping=True)


@st.cache_data(ttl=300)
def q(sql: str, params: dict | None = None) -> pd.DataFrame:
    """Run a query. Cached for five minutes, which is far shorter than the daily cycle."""
    from sqlalchemy import text
    with engine().connect() as c:
        return pd.read_sql(text(sql), c, params=params or {})


def latest_score_date():
    df = q("SELECT MAX(score_date) AS d FROM risk_scores WHERE is_replay = FALSE")
    return df["d"].iloc[0] if not df.empty else None


def freshness_banner() -> None:
    """Say how old the data is, on every page.

    A dashboard showing last week's probabilities while looking live is worse than one
    that is plainly down, so the age is never hidden behind a menu.
    """
    from datetime import date
    d = latest_score_date()
    if d is None:
        st.error("No scored rows in the database. Run: python standalone/jobs/run_daily.py")
        return
    age = (date.today() - d).days
    if age <= 2:
        st.caption(f"Scored for {d} - {age} day(s) old.")
    else:
        st.warning(f"STALE: the newest scoring is {d}, {age} days old. "
                   f"Run the daily job before trusting anything on this page.")


def sidebar_filters(key: str, with_service: bool = True,
                    with_alert_type: bool = True) -> dict:
    """The select lists the APEX spec puts on page 1: service, alert type, county, date."""
    st.sidebar.markdown("### Filters")
    out: dict = {}

    counties = q("SELECT DISTINCT county FROM wards ORDER BY county")["county"].tolist()
    out["county"] = st.sidebar.selectbox("County", ["All Kenya"] + counties,
                                         key=f"{key}_county")

    if with_service:
        label = st.sidebar.selectbox("Service", ["All"] + list(SERVICES.values()),
                                     key=f"{key}_service")
        out["service"] = next((k for k, v in SERVICES.items() if v == label), None)

    if with_alert_type:
        types = q("""SELECT alert_type, alert_type || '  ' || name AS label
                       FROM alert_types ORDER BY alert_type""")
        if out.get("service"):
            types = q("""SELECT alert_type, alert_type || '  ' || name AS label
                           FROM alert_types WHERE service = :s ORDER BY alert_type""",
                      {"s": out["service"]})
        picked = st.sidebar.selectbox("Alert", ["All"] + types["label"].tolist(),
                                      key=f"{key}_type")
        out["alert_type"] = (None if picked == "All"
                             else types.loc[types.label == picked, "alert_type"].iloc[0])

    dates = q("""SELECT DISTINCT score_date FROM risk_scores
                  WHERE is_replay = FALSE ORDER BY score_date DESC LIMIT 60""")
    out["score_date"] = (st.sidebar.selectbox("Date", dates["score_date"].tolist(),
                                              key=f"{key}_date")
                         if not dates.empty else None)

    st.sidebar.divider()
    out["include_demo"] = st.sidebar.checkbox(
        "Include demo rows", value=False, key=f"{key}_demo",
        help="Demo rows exist so a screen is not empty. They never produce a performance "
             "number, the database refuses to let them carry a confidence, and they are "
             "marked wherever they appear.")
    return out


def where_clause(f: dict) -> tuple[str, dict]:
    """Turn the filter dict into SQL. One place, so every page filters identically."""
    parts, params = ["1=1"], {}
    if not f.get("include_demo"):
        parts.append("COALESCE(is_demo, FALSE) = FALSE")
    if f.get("county") and f["county"] != "All Kenya":
        parts.append("county = :county")
        params["county"] = f["county"]
    if f.get("service"):
        parts.append("service = :service")
        params["service"] = f["service"]
    if f.get("alert_type"):
        parts.append("alert_type = :alert_type")
        params["alert_type"] = f["alert_type"]
    if f.get("score_date"):
        parts.append("score_date = :score_date")
        params["score_date"] = f["score_date"]
    return " AND ".join(parts), params


def _pct(v) -> str:
    return f"{float(v) * 100:.0f}%" if pd.notna(v) else "-"


def ward_panel(row: pd.Series, all_for_ward: pd.DataFrame | None = None) -> None:
    """The detail panel: everything known about one ward, beside the map.

    This exists because a hover tooltip is the wrong place for it. A tooltip has room for
    four short lines, disappears when the mouse moves, and cannot hold the one thing that
    matters most here - WHY a number is missing. So the map selects, and the panel
    explains.
    """
    d = row.get("decision") or "NONE"
    short, long = DECISION_MEANING.get(d, ("", ""))

    st.markdown(
        f"<div style='background:{DECISION_COLOUR.get(d, '#555')};color:#fff;"
        f"padding:10px 14px;border-radius:6px'>"
        f"<div style='font-size:19px;font-weight:600'>{row['ward_name']}</div>"
        f"<div style='font-size:13px;opacity:.9'>{row.get('county','')} County</div>"
        f"<div style='margin-top:8px;font-size:15px'><b>{d}</b> &mdash; {short}</div>"
        f"</div>", unsafe_allow_html=True)
    st.caption(long)

    alert = row.get("alert_name") or row.get("alert_type") or ""
    code = row.get("alert_type") or ""
    st.markdown(f"#### {code} &nbsp; {alert}")

    p = row.get("probability")
    if pd.notna(p):
        st.metric("Probability", _pct(p))
        st.progress(min(max(float(p), 0.0), 1.0))
        st.caption(f"Out of 100 days that look like today, about "
                   f"{float(p) * 100:.0f} would see this happen.")
    else:
        st.metric("Probability", "not a probability")
        st.caption(explain_blank("probability"))
        if pd.notna(row.get("raw_score")):
            st.metric("Index value", f"{float(row['raw_score']):.3f}")

    conf = row.get("confidence_pct")
    if pd.notna(conf):
        st.metric("Confidence", f"{int(conf)}%")
        st.caption(row.get("confidence_basis") or "")
    else:
        st.metric("Confidence", "none given")
        st.caption(row.get("confidence_basis") or explain_blank("confidence_pct"))

    if row.get("abstain_reason"):
        st.warning(row["abstain_reason"], icon=":material/pause_circle:")

    v = row.get("validation")
    if v:
        (st.success if str(v).startswith("validated") else st.error)(
            f"**How this was tested** — {v}",
            icon=":material/verified:" if str(v).startswith("validated")
            else ":material/science:")
    else:
        st.info(explain_blank("validation"))

    if row.get("model_version"):
        st.caption(f"Model `{row['model_version']}`  ·  scored {row.get('score_date','')}")
    if row.get("is_demo"):
        st.error("This row is DEMO data. It fills a screen and never counts as a "
                 "measurement.", icon=":material/dangerous:")

    if all_for_ward is not None and len(all_for_ward) > 1:
        st.divider()
        st.markdown("**Every alert for this ward**")
        show = all_for_ward[["alert_type", "decision", "probability"]].copy()
        show["probability"] = show["probability"].map(_pct)
        st.dataframe(show, width="stretch", hide_index=True)


def ward_map(df: pd.DataFrame, height: int = 560, key: str = "map",
             panel: bool = True) -> int | None:
    """Filled ward polygons coloured by decision. Click one to open its panel.

    Returns the selected ward_id, or None.

    df needs: ward_id, boundary_geojson, ward_name, county, decision. Wards with no
    outline are dropped rather than drawn in the wrong place, and the caption says how
    many, so a missing ward is visible rather than silently absent.
    """
    import json

    import pydeck as pdk

    if df.empty:
        st.info("Nothing to draw for these filters.")
        return None

    have = df[df["boundary_geojson"].notna()].copy()
    missing = len(df) - len(have)
    if have.empty:
        st.warning("No ward outlines are loaded. Run: python standalone/db/load_data.py")
        return None

    def feature(r) -> dict:
        geom = r["boundary_geojson"]
        if isinstance(geom, str):
            geom = json.loads(geom)
        d = r.get("decision") or "NONE"
        conf = r.get("confidence_pct")
        return {
            "type": "Feature",
            "geometry": geom,
            "properties": {
                "ward_id": int(r["ward_id"]),
                "name": f"{r['ward_name']}, {r.get('county', '')}",
                "decision": f"{d} - {DECISION_MEANING.get(d, ('', ''))[0]}",
                "alert": f"{r.get('alert_type', '')} {r.get('alert_name', '')}".strip(),
                # Every field says what it is rather than printing n/a. "not a
                # probability" is information; "n/a" is not.
                "prob": (_pct(r.get("probability")) if pd.notna(r.get("probability"))
                         else "index, not a probability"),
                "conf": (f"{int(conf)}%" if pd.notna(conf) else "none given - see panel"),
                "fill": DECISION_RGBA.get(d, DECISION_RGBA["NONE"]),
            },
        }

    fc = {"type": "FeatureCollection",
          "features": [feature(r) for _, r in have.iterrows()]}

    layer = pdk.Layer(
        "GeoJsonLayer", fc, id="wards",
        pickable=True, stroked=True, filled=True,
        get_fill_color="properties.fill",
        get_line_color=[255, 255, 255, 210],
        line_width_min_pixels=1,
        auto_highlight=True,
        highlight_color=[33, 150, 243, 210],
    )

    lat = pd.to_numeric(have["lat"], errors="coerce").mean()
    lon = pd.to_numeric(have["lon"], errors="coerce").mean()
    zoom = 8 if have["county"].nunique() == 1 else 5.5

    deck = pdk.Deck(
        layers=[layer],
        initial_view_state=pdk.ViewState(latitude=float(lat), longitude=float(lon),
                                         zoom=zoom),
        map_style="road",
        tooltip={"html": "<b>{name}</b><br/>{alert}<br/><b>{decision}</b><br/>"
                         "probability {prob}<br/>confidence {conf}"
                         "<br/><i>click for the full panel</i>",
                 "style": {"backgroundColor": "#111", "color": "white",
                           "fontSize": "12px", "maxWidth": "300px"}},
    )

    if not panel:
        st.pydeck_chart(deck, height=height)
        legend()
        return None

    left, right = st.columns([3, 2], gap="medium")
    with left:
        # on_select makes the map an input, not a picture. selection_mode is single
        # because the panel describes one ward.
        try:
            ev = st.pydeck_chart(deck, height=height, key=key,
                                 on_select="rerun", selection_mode="single-object")
            picked = None
            objs = (ev.selection or {}).get("objects", {}) if ev else {}
            for feats in objs.values():
                if feats:
                    picked = (feats[0].get("properties", {}) or feats[0]).get("ward_id")
                    break
        except TypeError:
            # Older Streamlit: the chart is not selectable, so fall back to the list.
            st.pydeck_chart(deck, height=height)
            picked = None
        legend()
        st.caption(
            "Hover for a summary, click a ward for the full panel. "
            + (f"{missing} ward(s) have no outline and are not drawn." if missing else ""))

    with right:
        options = have.sort_values(["county", "ward_name"])
        ids = options.ward_id.tolist()
        if picked is None or int(picked) not in ids:
            picked = st.session_state.get(f"{key}_ward", ids[0])
            if picked not in ids:
                picked = ids[0]
        picked = int(picked)
        st.session_state[f"{key}_ward"] = picked

        names = {int(r.ward_id): f"{r.ward_name} ({r.county})"
                 for r in options.itertuples()}
        chosen = st.selectbox("Ward", ids, index=ids.index(picked),
                              format_func=lambda i: names[int(i)], key=f"{key}_select")
        chosen = int(chosen)
        st.session_state[f"{key}_ward"] = chosen

        row = have[have.ward_id == chosen].iloc[0]
        siblings = df[df.ward_id == chosen]
        ward_panel(row, siblings)

    return st.session_state[f"{key}_ward"]


def risk_table(df: pd.DataFrame, cols: list[str] | None = None) -> None:
    """The standard grid. probability as a bar, confidence blank when it is blank."""
    cols = cols or ["county", "ward_name", "alert_type", "alert_name", "decision",
                    "probability", "confidence_pct", "validation", "is_demo"]
    cols = [c for c in cols if c in df.columns]
    st.dataframe(
        df[cols], width="stretch", hide_index=True,
        column_config={
            "probability": st.column_config.ProgressColumn(
                "probability", min_value=0.0, max_value=1.0, format="%.3f"),
            "confidence_pct": st.column_config.NumberColumn(
                "confidence",
                help="Blank means there is no honest second number. The probability "
                     "already is the uncertainty."),
            "validation": st.column_config.TextColumn("how it was proven", width="large"),
            "ward_name": st.column_config.TextColumn("ward"),
        })


def kpi_row(df: pd.DataFrame) -> None:
    c = st.columns(5)
    c[0].metric("Wards", int(df["ward_id"].nunique()) if "ward_id" in df else 0)
    c[1].metric("ACT", int((df.get("decision") == "ACT").sum()))
    c[2].metric("WATCH", int((df.get("decision") == "WATCH").sum()))
    c[3].metric("Abstaining", int((df.get("decision") == "ABSTAIN").sum()))
    demo = int(df["is_demo"].sum()) if "is_demo" in df else 0
    c[4].metric("Demo rows", demo, help="Never counted as a measurement.")
