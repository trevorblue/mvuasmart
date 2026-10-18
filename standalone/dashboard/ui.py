"""The component library. Hand-built HTML and inline SVG, not Streamlit defaults.

Why this module exists
----------------------
Streamlit's own widgets are built to be neutral, which is the right default for a
notebook and the wrong one for a product: `st.metric` cannot carry a note or a trend,
`st.progress` paints a themed bar on a meaningless grey track, and a row of `st.metric`
calls puts three lines of chrome between every pair of numbers. So the pieces that carry
meaning on this dashboard are built here, to the figure contract in the dataviz method,
and the Streamlit widgets are kept for input only.

Two details from that contract which are easy to get backwards, and were:

  * **Proportional figures for display numbers, tabular only in columns.**
    `tabular-nums` gives every digit the width of a zero, so at 54px a number like 121
    looks loose and badly spaced. Tabular belongs in a column of numbers that must line
    up vertically - table rows and axis ticks - and nowhere else.
  * **A meter track is a lighter step of the fill's own ramp**, so the state reads across
    the whole bar. A grey track says nothing about the value.

Every colour here comes in as an argument from `common.py`, which holds the validated
palette. Nothing in this file picks a colour, so no component can quietly introduce a
status red into the furniture.
"""
from __future__ import annotations

import streamlit as st


def compact(n) -> str:
    """Auto-compact a figure, per the stat-tile contract: 1,284 / 12.9K / 4.2M."""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return str(n)
    if abs(n) >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if abs(n) >= 10_000:
        return f"{n / 1_000:.1f}K".replace(".0K", "K")
    return f"{n:,.0f}"


def sparkline(values, accent: str, track: str,
              width: int = 112, height: int = 26) -> str:
    """A 12-point trend as inline SVG: the line in the de-emphasis hue, the current
    point in the accent.

    Inline SVG rather than a charting call, because a 112x26 trend needs no axis, no
    legend and no tooltip, and a chart library would bring all three plus a container.
    """
    vals = [float(v) for v in values if v is not None][-12:]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    pad = 3
    step = (width - 2 * pad) / (len(vals) - 1)
    pts = [(pad + i * step, height - pad - (v - lo) / span * (height - 2 * pad))
           for i, v in enumerate(vals)]
    path = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}"
                    for i, (x, y) in enumerate(pts))
    cx, cy = pts[-1]
    return (f"<svg width='{width}' height='{height}' "
            f"viewBox='0 0 {width} {height}' style='display:block'>"
            f"<path d='{path}' fill='none' stroke='{track}' stroke-width='1.5' "
            f"stroke-linecap='round' stroke-linejoin='round'/>"
            f"<circle cx='{cx:.1f}' cy='{cy:.1f}' r='2.7' fill='{accent}'/></svg>")


def masthead(title: str, standfirst: str, meta: list[tuple],
             ink: str, ink2: str, muted: str, rule: str) -> None:
    """Title, a standfirst sentence, then a metadata strip under a hairline.

    Editorial rather than dashboard convention, because the question a page answers is a
    sentence and a sentence does more work under a title than a row of chrome does. The
    metadata strip replaces the scattered captions that used to sit below the heading.
    """
    bits = "".join(
        f"<span style='margin-right:28px;white-space:nowrap'>"
        f"<span style='color:{muted};font-size:10px;letter-spacing:.1em;"
        f"text-transform:uppercase;font-weight:600'>{k}</span>"
        f"<span style='color:{ink};font-size:12.5px;font-weight:600;"
        f"margin-left:7px'>{v}</span></span>"
        for k, v in (meta or []))
    st.markdown(
        f"<div style='margin:0 0 20px'>"
        f"<div style='font-size:28px;font-weight:650;letter-spacing:-.022em;"
        f"color:{ink};line-height:1.14'>{title}</div>"
        + (f"<div style='font-size:14.5px;color:{ink2};max-width:68ch;margin-top:6px;"
           f"line-height:1.5'>{standfirst}</div>" if standfirst else "")
        + f"<div style='border-top:1px solid {rule};margin-top:14px;"
          f"padding-top:10px'>{bits}</div>"
        + "</div>", unsafe_allow_html=True)


def hero(value, label: str, note: str, accent: str,
         ink: str, ink2: str, muted: str, track: str, trend=None) -> None:
    """The one number a page leads with. Exactly one per view.

    Proportional figures, deliberately: see the note at the top of this module.
    """
    spark = sparkline(trend, accent, track) if trend else ""
    st.markdown(
        f"<div style='display:flex;align-items:flex-end;gap:24px;margin:4px 0 10px'>"
        f"<div><div style='font-size:10px;letter-spacing:.11em;text-transform:uppercase;"
        f"color:{muted};font-weight:650;margin-bottom:3px'>{label}</div>"
        f"<div style='font-size:54px;font-weight:650;line-height:.92;color:{accent};"
        f"letter-spacing:-.032em;font-variant-numeric:proportional-nums'>{value}</div>"
        f"</div>"
        + (f"<div style='padding-bottom:8px'>{spark}</div>" if spark else "")
        + (f"<div style='padding-bottom:10px;font-size:13px;color:{ink2};max-width:34ch;"
           f"line-height:1.45'>{note}</div>" if note else "")
        + "</div>", unsafe_allow_html=True)


def tile_band(tiles: list[dict], surface: str, border: str, rule: str,
              ink: str, ink2: str, muted: str, track: str) -> None:
    """Stat tiles as one band split by hairlines, not as a row of separate cards.

    A row of bordered boxes puts three lines of chrome between every pair of numbers.
    One band with hairline dividers puts one, so the figures read as a set that can be
    compared down the row - which is the only reason to put figures in a row.

    Each tile is {label, value, note, accent?, trend?}.
    """
    cells = []
    for i, t in enumerate(tiles):
        edge = (f"border-left:1px solid {rule};padding-left:22px;" if i
                else "padding-left:2px;")
        accent = t.get("accent") or rule
        spark = sparkline(t["trend"], t.get("accent") or ink, track) if t.get("trend") else ""
        cells.append(
            f"<div style='flex:1;{edge}padding-right:18px;min-width:0'>"
            f"<div style='height:3px;width:28px;background:{accent};border-radius:2px;"
            f"margin-bottom:10px'></div>"
            f"<div style='font-size:10px;letter-spacing:.1em;text-transform:uppercase;"
            f"color:{muted};font-weight:650'>{t['label']}</div>"
            f"<div style='font-size:29px;font-weight:650;line-height:1.1;color:{ink};"
            f"letter-spacing:-.026em;margin:2px 0 3px;"
            f"font-variant-numeric:proportional-nums'>{t['value']}</div>"
            f"<div style='font-size:11.5px;color:{ink2};line-height:1.4'>"
            f"{t.get('note', '')}</div>"
            + (f"<div style='margin-top:9px'>{spark}</div>" if spark else "")
            + "</div>")
    st.markdown(
        f"<div style='display:flex;align-items:stretch;background:{surface};"
        f"border:1px solid {border};border-radius:8px;padding:17px 19px;"
        f"margin-bottom:4px'>{''.join(cells)}</div>", unsafe_allow_html=True)


def meter(fraction: float, accent: str, track_light: str,
          height: int = 7, label: str = "", muted: str = "#898781") -> None:
    """A same-ramp meter: the track is a pale step of the fill's own ramp."""
    f = min(max(float(fraction), 0.0), 1.0)
    st.markdown(
        f"<div style='margin:5px 0 2px'>"
        f"<div style='background:{track_light};border-radius:{height}px;"
        f"height:{height}px;overflow:hidden'>"
        f"<div style='width:{f * 100:.1f}%;height:100%;background:{accent};"
        f"border-radius:{height}px'></div></div>"
        + (f"<div style='font-size:11px;color:{muted};margin-top:5px'>{label}</div>"
           if label else "")
        + "</div>", unsafe_allow_html=True)


def chip(text: str, colour: str, filled: bool = True, ink: str = "#0b0b0b") -> str:
    """One decision pill, returned as HTML for inline use.

    It always carries the WORD. ACT and NONE sit 4.1 apart under deuteranopia, so the
    hue cannot be the only thing distinguishing them - see common.py on DECISION_RGBA.
    """
    if filled:
        return (f"<span style='background:{colour};color:#fff;padding:2px 10px;"
                f"border-radius:11px;font-size:11px;font-weight:650;"
                f"letter-spacing:.02em;white-space:nowrap'>{text}</span>")
    return (f"<span style='border:1.5px solid {colour};color:{ink};padding:1px 9px;"
            f"border-radius:11px;font-size:11px;font-weight:650;"
            f"white-space:nowrap'>{text}</span>")


def section(title: str, note: str, ink: str, ink2: str) -> None:
    """A section head: a short dark rule, the title, an optional one-line note.

    The rule is 34px of ink rather than a full-width divider, because a full-width line
    between every section turns a page into a stack of boxes.
    """
    st.markdown(
        f"<div style='margin:28px 0 12px'>"
        f"<div style='height:2px;width:34px;background:{ink};margin-bottom:11px'></div>"
        f"<div style='font-size:15.5px;font-weight:645;color:{ink};"
        f"letter-spacing:-.008em'>{title}</div>"
        + (f"<div style='font-size:12.5px;color:{ink2};margin-top:4px;max-width:74ch;"
           f"line-height:1.5'>{note}</div>" if note else "")
        + "</div>", unsafe_allow_html=True)


def note(text: str, ink2: str, rule: str, accent: str = None) -> None:
    """A quiet aside: indented behind a hairline, for a caveat that must be read but
    should not shout. Streamlit's st.info paints a blue box, which competes with the
    data for attention."""
    bar = accent or rule
    st.markdown(
        f"<div style='border-left:2px solid {bar};padding:2px 0 2px 14px;"
        f"margin:10px 0 14px;font-size:12.5px;color:{ink2};max-width:78ch;"
        f"line-height:1.55'>{text}</div>", unsafe_allow_html=True)


def empty_state(title: str, body: str, ink: str, ink2: str, rule: str) -> None:
    """What a panel shows when it has nothing, which on this dashboard is often the
    correct answer rather than a fault. It says what would fill it."""
    st.markdown(
        f"<div style='border:1px dashed {rule};border-radius:8px;padding:22px 24px;"
        f"margin:6px 0 14px'>"
        f"<div style='font-size:13.5px;font-weight:620;color:{ink}'>{title}</div>"
        f"<div style='font-size:12.5px;color:{ink2};margin-top:5px;max-width:72ch;"
        f"line-height:1.55'>{body}</div></div>", unsafe_allow_html=True)
