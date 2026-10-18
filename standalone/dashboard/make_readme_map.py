"""Render the ward risk map as a static image for the README.

Why not a browser screenshot
----------------------------
deck.gl needs WebGL, and headless Edge will not give it one, so a screenshot of the live
dashboard shows every panel except the map. Rendering the same data straight from
PostGIS geometry with matplotlib gives a real map of the real scores, and lets the figure
be laid out for a README rather than cropped out of a browser window.

It uses the same palette and, importantly, the same TWO NON-COLOUR CHANNELS as the live
map - fill alpha and outline weight - because ACT and NONE sit 4.1 apart under
deuteranopia and hue alone cannot carry that distinction. See common.py on DECISION_RGBA.

Usage: python standalone/dashboard/make_readme_map.py
"""
from __future__ import annotations

import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.patheffects as pe  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import psycopg2  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.dirname(HERE))

from config import database_url  # noqa: E402

OUT_DIR = os.path.join(ROOT, "assets", "screens")

# The validated palette. Identical to common.py; see the note there on why these four
# and why the alpha ladder is load-bearing rather than decorative.
COLOUR = {"ACT": "#d03b3b", "WATCH": "#fab219", "ABSTAIN": "#898781", "NONE": "#0ca30c"}
ALPHA = {"ACT": 0.80, "WATCH": 0.65, "ABSTAIN": 0.28, "NONE": 0.10}
STROKE = {"ACT": 1.0, "WATCH": 0.65, "ABSTAIN": 0.4, "NONE": 0.25}
EDGE = {"ACT": "#6d1f1f", "WATCH": "#8a6210", "ABSTAIN": "#9a988f", "NONE": "#b9c4b9"}

# Two selected themes, not an inversion. The status hues are mode-invariant; only the
# chrome, the ink and the polygon edges change.
THEMES = {
    "light": dict(ink="#0b0b0b", ink2="#52514e", muted="#898781",
                  surface="#fcfcfb",
                  edge={"ACT": "#6d1f1f", "WATCH": "#8a6210",
                        "ABSTAIN": "#9a988f", "NONE": "#b9c4b9"},
                  alpha={"ACT": 0.80, "WATCH": 0.65, "ABSTAIN": 0.28, "NONE": 0.10}),
    "dark":  dict(ink="#f0efec", ink2="#c3c2b7", muted="#898781",
                  surface="#1a1a19",
                  # on a dark surface the edges must be LIGHTER than the fill, and the
                  # quiet wards need a touch more fill or they vanish entirely
                  edge={"ACT": "#f0a0a0", "WATCH": "#ffd98a",
                        "ABSTAIN": "#b4b2ab", "NONE": "#7fd07f"},
                  alpha={"ACT": 0.82, "WATCH": 0.62, "ABSTAIN": 0.34, "NONE": 0.20}),
}
INK = INK2 = MUTED = SURFACE = None
RULE = "#e1e0d9"


def use(mode: str) -> None:
    global INK, INK2, MUTED, SURFACE, ALPHA, EDGE
    t = THEMES[mode]
    INK, INK2, MUTED, SURFACE = t["ink"], t["ink2"], t["muted"], t["surface"]
    ALPHA, EDGE = t["alpha"], t["edge"]


def main(mode: str = "light") -> None:
    use(mode)
    suffix = "" if mode == "light" else "-dark"
    conn = psycopg2.connect(database_url())
    cur = conn.cursor()
    # One row per ward: the most urgent decision it holds, which is what the live map
    # paints. A ward at ACT for floods is not quiet because its drought alert is.
    cur.execute("""
        SELECT w.ward_id, w.ward_name, w.county, w.boundary,
               MIN(CASE r.decision WHEN 'ACT' THEN 0 WHEN 'WATCH' THEN 1
                                   WHEN 'ABSTAIN' THEN 2 ELSE 3 END) AS rank
          FROM wards w
          JOIN risk_scores r ON r.ward_id = w.ward_id AND r.is_replay = FALSE
         WHERE w.boundary IS NOT NULL AND COALESCE(r.is_demo, FALSE) = FALSE
         GROUP BY w.ward_id, w.ward_name, w.county, w.boundary""")
    rows = cur.fetchall()
    cur.execute("""SELECT MAX(score_date) FROM risk_scores WHERE is_replay = FALSE""")
    as_of = cur.fetchone()[0]
    conn.close()

    if not rows:
        sys.exit("no scored wards with boundaries; run load_data.py first")

    names = ["ACT", "WATCH", "ABSTAIN", "NONE"]
    counts = {n: 0 for n in names}

    fig, ax = plt.subplots(figsize=(12.2, 7.4), dpi=170)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)

    def draw(coords, d):
        for ring_i, ring in enumerate(coords):
            xs = [p[0] for p in ring]
            ys = [p[1] for p in ring]
            if ring_i == 0:
                ax.fill(xs, ys, color=COLOUR[d], alpha=ALPHA[d], zorder=1,
                        linewidth=0)
            ax.plot(xs, ys, color=EDGE[d], linewidth=STROKE[d], zorder=2,
                    solid_joinstyle="round")

    for _wid, _name, _county, geom, rank in rows:
        d = names[int(rank)]
        counts[d] += 1
        g = geom if isinstance(geom, dict) else json.loads(geom)
        if g["type"] == "Polygon":
            draw(g["coordinates"], d)
        elif g["type"] == "MultiPolygon":
            for poly in g["coordinates"]:
                draw(poly, d)

    ax.set_aspect("equal")
    ax.axis("off")

    # Title block, in the same voice as the dashboard masthead.
    fig.text(0.035, 0.955, "Ward risk map", fontsize=19, fontweight="semibold",
             color=INK, ha="left", va="top")
    fig.text(0.035, 0.915,
             f"Most urgent alert per ward  ·  {len(rows)} wards  ·  scored {as_of}",
             fontsize=10.5, color=INK2, ha="left", va="top")

    # County labels, so the two clusters read as places rather than as blobs. Uasin
    # Gishu sits at 35E and the ASAL counties at 39-41E, so the gap between them is real
    # geography, not a layout fault - labelling it is better than cropping it away.
    # Only counties that actually have a ward on this map. Labelling a county whose
    # wards were never scored puts a name over empty space, which is a map that lies.
    drawn = {r[2] for r in rows}
    cur2 = psycopg2.connect(database_url()).cursor()
    cur2.execute("""SELECT w.county, AVG(w.centroid_lon), MAX(w.centroid_lat)
                      FROM wards w
                     WHERE w.boundary IS NOT NULL
                       AND EXISTS (SELECT 1 FROM risk_scores r
                                    WHERE r.ward_id = w.ward_id
                                      AND r.is_replay = FALSE
                                      AND COALESCE(r.is_demo, FALSE) = FALSE)
                     GROUP BY w.county""")
    for county, lon, lat in cur2.fetchall():
        if county not in drawn:
            continue
        ax.text(float(lon), float(lat) + 0.22, county.upper(), fontsize=7.4,
                color=INK2, ha="center", va="bottom", fontweight="bold",
                path_effects=[pe.withStroke(linewidth=2.6, foreground=SURFACE)],
                zorder=5)
    cur2.connection.close()

    # Legend as chips along the bottom, each carrying the WORD. Positions are measured
    # from the rendered text rather than guessed, which is what stopped them colliding.
    fig.canvas.draw()
    x = 0.035
    for n in names:
        label = {"ACT": "do it now", "WATCH": "get ready",
                 "ABSTAIN": "we will not say", "NONE": "nothing to send"}[n]
        chip = fig.text(x, 0.045, f" {n} ", fontsize=8.4, fontweight="bold",
                        color="#ffffff", ha="left", va="center",
                        bbox=dict(boxstyle="round,pad=0.40", facecolor=COLOUR[n],
                                  edgecolor="none"))
        fig.canvas.draw()
        cw = chip.get_window_extent().width / (fig.dpi * fig.get_figwidth())
        tail = fig.text(x + cw + 0.014, 0.045, f"{label}", fontsize=8.6,
                        color=INK2, ha="left", va="center")
        fig.canvas.draw()
        tw = tail.get_window_extent().width / (fig.dpi * fig.get_figwidth())
        fig.text(x + cw + 0.020 + tw, 0.045, f"{counts[n]}", fontsize=8.6,
                 color=INK, ha="left", va="center", fontweight="bold")
        x += cw + tw + 0.075

    fig.text(0.035, 0.012,
             "Fill weight and outline weight carry the same signal as hue, so the map "
             "still reads under colour-vision deficiency.",
             fontsize=7.6, color=MUTED, ha="left", va="center")

    fig.subplots_adjust(left=0.02, right=0.98, top=0.885, bottom=0.095)
    out = os.path.join(OUT_DIR, f"ward-risk{suffix}.png")
    os.makedirs(OUT_DIR, exist_ok=True)
    fig.savefig(out, facecolor=SURFACE, bbox_inches="tight", pad_inches=0.28)
    print(f"  wrote {out}")
    print("  " + "   ".join(f"{n} {counts[n]}" for n in names))


if __name__ == "__main__":
    for m in ("light", "dark"):
        print(f"{m}:")
        main(m)
