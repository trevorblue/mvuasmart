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
import ui as _ui  # noqa: E402
from config import load_env  # noqa: E402

load_env()

# ---------------------------------------------------------------------------
# The palette. Every value below is from the validated reference palette, and the
# combination was checked with standalone/dashboard/validate_palette.py rather than
# chosen by eye. Run it to reproduce:
#
#   python standalone/dashboard/validate_palette.py #       "#d03b3b,#fab219,#898781,#0ca30c" --mode light --pairs all #       --labels "ACT,WATCH,ABSTAIN,NONE"
#
# The decision colours are the palette's STATUS slots, which are reserved: no heading,
# border, button or chart axis anywhere in this dashboard may use them, or a piece of
# chrome would read as a warning.
#
# THE MEASURED PROBLEM, AND THE FIX
# ---------------------------------
# ACT (critical red) against NONE (good green) measures OKLab Delta E 4.1 under
# simulated deuteranopia - far below the floor of 8. Deuteranopia is the commonest
# colour-vision deficiency, so for roughly one man in sixteen the single most important
# distinction in the system, "act now" against "nothing is happening", is invisible by
# hue. Every other pair passes:
#
#   ACT vs WATCH     24.4      WATCH vs ABSTAIN  21.1
#   ACT vs ABSTAIN    9.1      WATCH vs NONE     11.3
#   ACT vs NONE       4.1 <--  ABSTAIN vs NONE   10.7
#
# Lightness does not rescue it either: ACT sits at OKLCH L 0.575 and NONE at 0.621, so
# a greyscale reader cannot separate them from tone.
#
# So the map carries a channel that is neither hue nor lightness: HOW MUCH FILL there
# is. An ACT ward is painted solidly and outlined; a NONE ward is barely tinted with a
# hairline. The difference a colourblind reader sees is painted against nearly blank,
# which no simulation can take away. The alpha ladder in DECISION_RGBA below is that
# channel, and it is load-bearing - not styling.
# ---------------------------------------------------------------------------
DECISION_COLOUR = {
    "ACT":     "#d03b3b",   # status: critical
    "WATCH":   "#fab219",   # status: warning
    "ABSTAIN": "#898781",   # muted ink: deliberately no hue, it is an absence of answer
    "NONE":    "#0ca30c",   # status: good
}

# The non-colour channel. Alpha, not hue, is what separates urgent from quiet.
DECISION_RGBA = {
    "ACT":     [208, 59, 59, 205],
    "WATCH":   [250, 178, 25, 165],
    "ABSTAIN": [137, 135, 129, 70],
    "NONE":    [12, 163, 12, 26],
}
# Outline weight in pixels, a second non-colour channel for the same reason.
DECISION_STROKE = {"ACT": 2.2, "WATCH": 1.4, "ABSTAIN": 0.9, "NONE": 0.5}

# Chart chrome and ink. Nothing here is a status colour.
INK_PRIMARY   = "#0b0b0b"
INK_SECONDARY = "#52514e"
INK_MUTED     = "#898781"
SURFACE       = "#fcfcfb"
PAGE          = "#f9f9f7"
GRID          = "#e1e0d9"
AXIS          = "#c3c2b7"
BORDER        = "rgba(11,11,11,0.10)"
ACCENT        = "#2a78d6"   # categorical slot 1, for non-status emphasis

# Sequential ramp for magnitude - one hue, light to dark, never a rainbow.
SEQ_BLUE = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]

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


def chart_theme() -> dict:
    """One Altair theme for every chart, so no page invents its own axis colour.

    Recessive chrome, as the method requires: hairline grid in GRID, axis in AXIS, all
    label text in muted ink. Nothing here may be a status colour - a red axis would read
    as an alert.
    """
    return {
        "config": {
            "background": SURFACE,
            "view": {"stroke": "transparent"},
            "font": "-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif",
            "axis": {
                "domainColor": AXIS, "domainWidth": 1,
                "tickColor": AXIS, "tickSize": 4,
                "gridColor": GRID, "gridWidth": 1, "gridDash": [],
                "labelColor": INK_MUTED, "labelFontSize": 11, "labelPadding": 6,
                "titleColor": INK_SECONDARY, "titleFontSize": 11,
                "titleFontWeight": 500, "titlePadding": 10,
            },
            "axisX": {"grid": False},
            "legend": {
                "labelColor": INK_SECONDARY, "labelFontSize": 11,
                "titleColor": INK_SECONDARY, "titleFontSize": 11,
                "symbolType": "square", "symbolSize": 90, "offset": 8,
            },
            "title": {"color": INK_PRIMARY, "fontSize": 13, "fontWeight": 600,
                      "anchor": "start", "offset": 10},
        }
    }


def _alt():
    """Altair with the house theme registered once."""
    import altair as alt
    try:
        alt.themes.register("ngao", chart_theme)
        alt.themes.enable("ngao")
    except Exception:
        # Altair 5+ moved the registry; fall back to per-chart configuration.
        pass
    return alt


def legend_row() -> None:
    """One slim line of chips under a map. Takes no vertical space worth mentioning."""
    chips = "".join(
        f"<span style='background:{DECISION_COLOUR[k]};color:#fff;padding:3px 10px;"
        f"border-radius:12px;font-size:11.5px;margin-right:6px;white-space:nowrap'>"
        f"<b>{k}</b> {short.lower()}</span>"
        for k, (short, _) in DECISION_MEANING.items())
    st.markdown(
        f"<div style='padding:2px 0 4px'>{chips}"
        f"<span style='font-size:11.5px;color:#52514e'>click a ward for detail</span>"
        f"</div>", unsafe_allow_html=True)


def legend(expanded: bool = False) -> None:
    """The full key, for pages that want the explanation as well as the colours."""
    legend_row()
    with st.expander("What these words mean, and why some cells are empty",
                     expanded=expanded):
        for k, (short, long) in DECISION_MEANING.items():
            st.markdown(f"**{k} — {short}.** {long}")
        st.divider()
        st.markdown("**Why you see empty cells**")
        for col, why in BLANK_REASON.items():
            st.markdown(f"- `{col}` — {why}")


# ---------------------------------------------------------------------------
# The components, bound to the palette. Pages call these without passing colours, so
# no page can introduce a status red into the furniture by accident.
# ---------------------------------------------------------------------------
def masthead(title: str, standfirst: str = "", meta: list[tuple] | None = None) -> None:
    _ui.masthead(title, standfirst, meta or [],
                 INK_PRIMARY, INK_SECONDARY, INK_MUTED, GRID)


def hero(value, label: str, note: str = "", accent: str | None = None,
         trend=None) -> None:
    _ui.hero(value, label, note, accent or INK_PRIMARY,
             INK_PRIMARY, INK_SECONDARY, INK_MUTED, AXIS, trend)


def tile_band(tiles: list[dict]) -> None:
    _ui.tile_band(tiles, SURFACE, BORDER, GRID,
                  INK_PRIMARY, INK_SECONDARY, INK_MUTED, AXIS)


def kpi(items: list[tuple]) -> None:
    """Shim for the older (label, value, note, accent) tuples."""
    tile_band([{"label": a, "value": b, "note": c, "accent": d} for a, b, c, d in items])


def meter(fraction: float, accent: str | None = None, label: str = "") -> None:
    _ui.meter(fraction, accent or ACCENT, SEQ_BLUE[0], label=label, muted=INK_MUTED)


def chip(text: str, colour: str, filled: bool = True) -> str:
    return _ui.chip(text, colour, filled, INK_PRIMARY)


def section(title: str, note: str = "") -> None:
    _ui.section(title, note, INK_PRIMARY, INK_SECONDARY)


def note(text: str, accent: str | None = None) -> None:
    _ui.note(text, INK_SECONDARY, GRID, accent)


def empty_state(title: str, body: str) -> None:
    _ui.empty_state(title, body, INK_PRIMARY, INK_SECONDARY, AXIS)


def compact(n) -> str:
    return _ui.compact(n)


def decision_bar(df: pd.DataFrame, by: str = "county", height: int = 300) -> None:
    """Stacked bars of decisions by county or alert type, in the decision colours.

    A table of 196 wards does not show that one county carries almost all the risk. This
    does, in one glance, which is the whole reason to draw a chart instead of listing
    rows.
    """
    if df.empty or by not in df.columns:
        return
    try:
        alt = _alt()
    except ImportError:
        st.bar_chart(df.groupby([by, "decision"]).size().unstack(fill_value=0))
        return

    g = (df.groupby([by, "decision"]).size().rename("wards").reset_index())
    order = [k for k in ("ACT", "WATCH", "ABSTAIN", "NONE") if k in set(g.decision)]
    # 4px rounded data-end on the top segment only, and a 2px surface gap between
    # segments so adjacent fills never touch.
    chart = (alt.Chart(g)
             .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4,
                       stroke=SURFACE, strokeWidth=2)
             .encode(
                 x=alt.X(f"{by}:N", title=None,
                         sort=alt.EncodingSortField("wards", op="sum", order="descending"),
                         axis=alt.Axis(labelAngle=-30)),
                 y=alt.Y("wards:Q", title="wards", stack="zero"),
                 color=alt.Color("decision:N", title=None,
                                 scale=alt.Scale(domain=order,
                                                 range=[DECISION_COLOUR[k] for k in order]),
                                 legend=alt.Legend(orient="top")),
                 tooltip=[by, "decision", "wards"])
             .properties(height=height))
    st.altair_chart(chart, use_container_width=True)


def probability_hist(df: pd.DataFrame, height: int = 220) -> None:
    """Where the probabilities actually sit.

    This is the chart that exposes a miscalibrated model: if every ward scores 0.6, the
    model is not discriminating and the map is just a flat colour.
    """
    s = pd.to_numeric(df.get("probability"), errors="coerce").dropna()
    if s.empty:
        st.caption("No probabilities to plot - this alert type carries an index, not a "
                   "probability.")
        return
    try:
        alt = _alt()
    except ImportError:
        st.bar_chart(s.value_counts(bins=20).sort_index())
        return
    # One series, so no legend: the heading names it. Accent, not a status colour -
    # this is a distribution, not a decision.
    chart = (alt.Chart(pd.DataFrame({"probability": s}))
             .mark_bar(color=ACCENT, cornerRadiusTopLeft=3, cornerRadiusTopRight=3,
                       stroke=SURFACE, strokeWidth=1)
             .encode(x=alt.X("probability:Q", bin=alt.Bin(maxbins=24),
                             title="calibrated probability"),
                     y=alt.Y("count():Q", title="wards"),
                     tooltip=["count():Q"])
             .properties(height=height))
    st.altair_chart(chart, use_container_width=True)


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
    """One ward, as a compact horizontal card strip UNDER the map.

    It used to sit in a right-hand column, which took two fifths of the width and left
    the map too small to navigate. The map is the instrument on these pages, so it gets
    the whole width and this goes beneath it: four cards across, then the explanation.
    """
    d = row.get("decision") or "NONE"
    short, long = DECISION_MEANING.get(d, ("", ""))
    colour = DECISION_COLOUR.get(d, "#555")
    p = row.get("probability")
    conf = row.get("confidence_pct")

    def card(title: str, value: str, note: str, accent: str = "#e1e0d9") -> str:
        return (
            f"<div style='background:#fff;border:1px solid rgba(11,11,11,0.10);border-left:4px solid "
            f"{accent};border-radius:8px;padding:12px 14px;height:100%'>"
            f"<div style='font-size:11px;letter-spacing:.06em;text-transform:uppercase;"
            f"color:#52514e'>{title}</div>"
            f"<div style='font-size:22px;font-weight:650;color:#0b0b0b;margin:2px 0 4px'>"
            f"{value}</div>"
            f"<div style='font-size:11.5px;color:#52514e;line-height:1.35'>{note}</div>"
            f"</div>")

    cols = st.columns(4, gap="small")
    cols[0].markdown(
        card("Ward", row["ward_name"],
             f"{row.get('county', '')} County", "#2a78d6"), unsafe_allow_html=True)
    cols[1].markdown(
        card("Decision", f"{d}", f"{short}. {long}", colour), unsafe_allow_html=True)
    cols[2].markdown(
        card("Probability",
             _pct(p) if pd.notna(p) else "not a probability",
             (f"Out of 100 days like today, about {float(p) * 100:.0f} see this"
              if pd.notna(p) else explain_blank("probability")),
             "#2E7D32" if pd.notna(p) else "#9E9E9E"), unsafe_allow_html=True)
    cols[3].markdown(
        card("Confidence",
             f"{int(conf)}%" if pd.notna(conf) else "none given",
             row.get("confidence_basis") or explain_blank("confidence_pct"),
             "#2E7D32" if pd.notna(conf) else "#9E9E9E"), unsafe_allow_html=True)

    st.write("")
    alert = row.get("alert_name") or row.get("alert_type") or ""
    st.markdown(f"**{row.get('alert_type', '')} · {alert}**")

    if pd.notna(p):
        st.progress(min(max(float(p), 0.0), 1.0))

    if row.get("abstain_reason"):
        st.warning(row["abstain_reason"], icon=":material/pause_circle:")
    if row.get("is_demo"):
        st.warning("This row is demo data and never counts as a measurement.",
                   icon=":material/science:")

    bits = []
    if row.get("model_version"):
        bits.append(f"model `{row['model_version']}`")
    if row.get("score_date"):
        bits.append(f"scored {row['score_date']}")
    if row.get("validation"):
        bits.append(str(row["validation"]))
    if bits:
        st.caption("  ·  ".join(bits))

    if all_for_ward is not None and len(all_for_ward) > 1:
        show = all_for_ward[["alert_type", "alert_name", "decision",
                             "probability"]].copy()
        show["probability"] = show["probability"].map(_pct)
        with st.expander(f"All {len(show)} alerts for {row['ward_name']}"):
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
                # The second non-colour channel. An ACT ward is outlined; a quiet one
                # is barely drawn. See the note on DECISION_RGBA for why this matters.
                "stroke": DECISION_STROKE.get(d, 0.5),
                "line": ([38, 20, 20, 235] if d == "ACT"
                         else [90, 70, 20, 200] if d == "WATCH"
                         else [120, 120, 114, 90]),
            },
        }

    fc = {"type": "FeatureCollection",
          "features": [feature(r) for _, r in have.iterrows()]}

    layer = pdk.Layer(
        "GeoJsonLayer", fc, id="wards",
        pickable=True, stroked=True, filled=True,
        get_fill_color="properties.fill",
        get_line_color="properties.line",
        get_line_width="properties.stroke",
        line_width_units="pixels",
        line_width_min_pixels=0.5,
        auto_highlight=True,
        highlight_color=[42, 120, 214, 190],   # categorical slot 1, never a status colour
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

    # The map gets the full width. It is the instrument on these pages, and a map you
    # cannot navigate is worse than a table.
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
        # Older Streamlit: the chart is not selectable, so the list below is the only way
        # to choose a ward.
        st.pydeck_chart(deck, height=height)
        picked = None

    legend_row()
    if missing:
        st.caption(f"{missing} ward(s) have no outline and are not drawn.")

    if not panel:
        return None

    options = have.sort_values(["county", "ward_name"])
    ids = options.ward_id.tolist()
    if picked is None or int(picked) not in ids:
        picked = st.session_state.get(f"{key}_ward", ids[0])
        if picked not in ids:
            picked = ids[0]
    st.session_state[f"{key}_ward"] = int(picked)

    names = {int(r.ward_id): f"{r.ward_name} ({r.county})" for r in options.itertuples()}
    sel_col, _ = st.columns([2, 3])
    chosen = int(sel_col.selectbox(
        "Click a ward on the map, or pick one here",
        ids, index=ids.index(int(picked)),
        format_func=lambda i: names[int(i)], key=f"{key}_select"))
    st.session_state[f"{key}_ward"] = chosen

    ward_panel(have[have.ward_id == chosen].iloc[0], df[df.ward_id == chosen])
    return chosen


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
