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


def ward_map(df: pd.DataFrame, height: int = 560,
             tooltip_extra: str = "") -> None:
    """Filled ward polygons, coloured by decision, with a hover tooltip.

    df needs: boundary_geojson, ward_name, county, decision, and ideally probability.
    Wards with no outline are dropped rather than drawn in the wrong place, and the
    caption says how many, so a missing ward is visible instead of silently absent.
    """
    import json

    import pydeck as pdk

    if df.empty:
        st.info("Nothing to draw for these filters.")
        return

    have = df[df["boundary_geojson"].notna()].copy()
    missing = len(df) - len(have)
    if have.empty:
        st.warning("No ward outlines are loaded. Run: python standalone/db/load_data.py")
        return

    def feature(r) -> dict:
        geom = r["boundary_geojson"]
        if isinstance(geom, str):
            geom = json.loads(geom)
        p = r.get("probability")
        pct = f"{float(p) * 100:.0f}%" if pd.notna(p) else "n/a"
        conf = r.get("confidence_pct")
        return {
            "type": "Feature",
            "geometry": geom,
            "properties": {
                "name": f"{r['ward_name']}, {r.get('county', '')}",
                "decision": r.get("decision") or "NONE",
                "alert": r.get("alert_name") or r.get("alert_type") or "",
                "prob": pct,
                # An absent confidence is shown as absent, with the reason, rather than
                # as a blank or a zero.
                "conf": (f"{int(conf)}%" if pd.notna(conf)
                         else (r.get("confidence_basis") or "no separate confidence")),
                "note": r.get("abstain_reason") or r.get("validation") or "",
                "fill": DECISION_RGBA.get(r.get("decision") or "NONE",
                                          DECISION_RGBA["NONE"]),
            },
        }

    fc = {"type": "FeatureCollection",
          "features": [feature(r) for _, r in have.iterrows()]}

    layer = pdk.Layer(
        "GeoJsonLayer", fc,
        pickable=True, stroked=True, filled=True,
        get_fill_color="properties.fill",
        get_line_color=[255, 255, 255, 200],
        line_width_min_pixels=1,
        auto_highlight=True,
    )

    lat = pd.to_numeric(have["lat"], errors="coerce").mean()
    lon = pd.to_numeric(have["lon"], errors="coerce").mean()
    # One county fills the screen at zoom 8; the whole set of seven needs 5.5.
    zoom = 8 if have["county"].nunique() == 1 else 5.5

    st.pydeck_chart(pdk.Deck(
        layers=[layer],
        initial_view_state=pdk.ViewState(latitude=float(lat), longitude=float(lon),
                                         zoom=zoom),
        map_style="road",
        tooltip={"html": "<b>{name}</b><br/>{alert}<br/>"
                         "<b>{decision}</b> &nbsp; probability {prob}<br/>"
                         "confidence: {conf}<br/><i>{note}</i>" + tooltip_extra,
                 "style": {"backgroundColor": "#111", "color": "white",
                           "fontSize": "12px", "maxWidth": "320px"}},
        height=height,
    ))

    legend = " &nbsp; ".join(
        f"<span style='background:{c};color:#fff;padding:2px 8px;border-radius:3px;"
        f"font-size:12px'>{k}</span>" for k, c in DECISION_COLOUR.items())
    st.markdown(legend, unsafe_allow_html=True)
    st.caption("Hover a ward for its alert, probability and confidence. "
               + (f"{missing} ward(s) had no outline and are not drawn." if missing else ""))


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
