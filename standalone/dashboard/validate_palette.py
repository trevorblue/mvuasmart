"""The six palette checks, in Python, because Node is not installed on this machine.

A direct port of the dataviz skill's `scripts/validate_palette.js`: same thresholds, same
Machado-Oliveira-Fernandes (2009) severity-1.0 colour-vision-deficiency transforms, same
OKLab Delta E x100 metric. The point of the original is that palette safety is computable
and must therefore be computed rather than eyeballed; that argument does not change
because the runtime is missing, so the checks are reimplemented rather than skipped.

The checks
----------
  1. Lightness band   OKLCH L inside [0.43, 0.77] light / [0.48, 0.67] dark
  2. Chroma floor     OKLCH C >= 0.10, below which a hue reads as grey
  3. CVD separation   OKLab Delta E x100 between slots under simulated protanopia and
                      deuteranopia; >= 8.0 target, 6.0-8.0 a warn band that is legal only
                      with secondary encoding
  4. Normal vision    worst unsimulated pair >= 15.0. A hard gate: below it, full-colour
                      readers cannot tell the pair apart either
  5. Contrast         WCAG ratio of each mark against the chart surface, >= 3.0

Usage:
    python standalone/dashboard/validate_palette.py "#d03b3b,#fab219" --mode light
    python standalone/dashboard/validate_palette.py "..." --pairs all
    python standalone/dashboard/validate_palette.py "..." --ordinal
"""
from __future__ import annotations

import argparse
import itertools
import math
import sys

BAND = {"light": (0.43, 0.77), "dark": (0.48, 0.67)}
CHROMA_FLOOR = 0.10
CVD_TARGET, CVD_FLOOR = 8.0, 6.0
NORMAL_FLOOR = 15.0
CONTRAST_MIN = 3.0
DEFAULT_SURFACE = {"light": "#fcfcfb", "dark": "#1a1a19"}
ORDINAL_MIN_DL = 0.06
ORDINAL_LIGHT_FLOOR = 2.0

# Machado, Oliveira & Fernandes (2009), severity 1.0, applied in LINEAR rgb.
MACHADO = {
    "protan": ((0.152286, 1.052583, -0.204868),
               (0.114503, 0.786281, 0.099216),
               (-0.003882, -0.048116, 1.051998)),
    "deutan": ((0.367322, 0.860646, -0.227968),
               (0.280085, 0.672501, 0.047413),
               (-0.011820, 0.042940, 0.968881)),
    "tritan": ((1.255528, -0.076749, -0.178779),
               (-0.078411, 0.930809, 0.147602),
               (0.004733, 0.691367, 0.303943)),
}


def hex2rgb(h: str) -> tuple[float, float, float]:
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def s2lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin2s(c: float) -> float:
    c = min(1.0, max(0.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def rgb2oklab(rgb) -> tuple[float, float, float]:
    r, g, b = (s2lin(x) for x in rgb)
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_, m_, s_ = (math.copysign(abs(v) ** (1 / 3), v) for v in (l, m, s))
    return (0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
            1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
            0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_)


def oklch(rgb) -> tuple[float, float, float]:
    L, a, b = rgb2oklab(rgb)
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def delta_e(c1, c2) -> float:
    """Euclidean distance in OKLab, x100 — the metric the thresholds are calibrated to."""
    a, b = rgb2oklab(c1), rgb2oklab(c2)
    return 100 * math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def simulate(rgb, kind: str):
    m = MACHADO[kind]
    lin = [s2lin(x) for x in rgb]
    out = [sum(m[i][j] * lin[j] for j in range(3)) for i in range(3)]
    return tuple(lin2s(v) for v in out)


def luminance(rgb) -> float:
    r, g, b = (s2lin(x) for x in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(rgb1, rgb2) -> float:
    a, b = luminance(rgb1), luminance(rgb2)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def check(hexes: list[str], mode: str, surface: str, pairs: str,
          labels: list[str] | None = None) -> bool:
    cols = [hex2rgb(h) for h in hexes]
    surf = hex2rgb(surface)
    names = labels or [f"slot {i + 1}" for i in range(len(cols))]
    lo, hi = BAND[mode]
    rows, ok = [], True

    # 1. lightness band
    out = [f"{names[i]} {hexes[i]} L={oklch(c)[0]:.3f}"
           for i, c in enumerate(cols) if not (lo <= oklch(c)[0] <= hi)]
    rows.append(("Lightness band", not out,
                 f"outside [{lo}, {hi}]: {out}" if out
                 else f"all {len(cols)} inside [{lo}, {hi}]"))

    # 2. chroma floor — a neutral grey is EXPECTED to fail this, and that is correct:
    #    it is not carrying a hue, so it must carry its meaning by label.
    low = [f"{names[i]} {hexes[i]} C={oklch(c)[1]:.3f}"
           for i, c in enumerate(cols) if oklch(c)[1] < CHROMA_FLOOR]
    rows.append(("Chroma floor", not low,
                 f"reads as grey: {low}" if low else f"all {len(cols)} >= {CHROMA_FLOOR}"))

    # 3 and 4. pair separation
    idx = (list(zip(range(len(cols) - 1), range(1, len(cols)))) if pairs == "adjacent"
           else list(itertools.combinations(range(len(cols)), 2)))
    worst_cvd, worst_cvd_pair = 999.0, None
    worst_nor, worst_nor_pair = 999.0, None
    for i, j in idx:
        d = min(delta_e(simulate(cols[i], "protan"), simulate(cols[j], "protan")),
                delta_e(simulate(cols[i], "deutan"), simulate(cols[j], "deutan")))
        if d < worst_cvd:
            worst_cvd, worst_cvd_pair = d, (names[i], names[j])
        n = delta_e(cols[i], cols[j])
        if n < worst_nor:
            worst_nor, worst_nor_pair = n, (names[i], names[j])

    state = "PASS" if worst_cvd >= CVD_TARGET else "WARN" if worst_cvd >= CVD_FLOOR else "FAIL"
    rows.append((f"CVD separation ({pairs})", state != "FAIL",
                 f"worst {worst_cvd:.1f} on {worst_cvd_pair} "
                 f"(target >={CVD_TARGET}, floor {CVD_FLOOR})"
                 + ("  [legal only with secondary encoding]" if state == "WARN" else "")))
    rows.append((f"Normal-vision floor ({pairs})", worst_nor >= NORMAL_FLOOR,
                 f"worst {worst_nor:.1f} on {worst_nor_pair} (hard floor >={NORMAL_FLOOR})"))

    # 5. contrast vs surface
    thin = [f"{names[i]} {hexes[i]} {contrast(c, surf):.2f}:1"
            for i, c in enumerate(cols) if contrast(c, surf) < CONTRAST_MIN]
    rows.append(("Contrast vs surface", not thin,
                 f"below {CONTRAST_MIN}:1 — needs a visible label: {thin}" if thin
                 else f"all {len(cols)} >= {CONTRAST_MIN}:1"))

    print(f"\n  palette: {', '.join(hexes)}")
    print(f"  mode: {mode}   surface: {surface}   pairs: {pairs}\n")
    for name, passed, detail in rows:
        glyph = passed if isinstance(passed, bool) else True
        tag = "PASS" if glyph is True else "FAIL"
        if name.startswith("CVD") and state == "WARN":
            tag = "WARN"
        if not glyph:
            ok = False
        print(f"  [{tag}] {name:<34} {detail}")
    return ok


def check_ordinal(hexes: list[str], mode: str, surface: str) -> bool:
    cols = [hex2rgb(h) for h in hexes]
    ls = [oklch(c)[0] for c in cols]
    thin = [f"{hexes[i]}->{hexes[i+1]} dL={abs(ls[i+1]-ls[i]):.3f}"
            for i in range(len(cols) - 1) if abs(ls[i + 1] - ls[i]) < ORDINAL_MIN_DL]
    light = max(range(len(cols)), key=lambda i: ls[i])
    cr = contrast(cols[light], hex2rgb(surface))
    hues = [oklch(c)[2] for c in cols]
    spread = max(hues) - min(hues)
    print(f"\n  ordinal ramp: {', '.join(hexes)}   mode: {mode}\n")
    ok = True
    for name, passed, detail in (
            ("Monotonic lightness", ls == sorted(ls) or ls == sorted(ls, reverse=True),
             f"L: {', '.join(f'{v:.3f}' for v in ls)}"),
            ("Step separation", not thin,
             f"too close: {thin}" if thin else f"all gaps >= {ORDINAL_MIN_DL}"),
            ("Light-end contrast", cr >= ORDINAL_LIGHT_FLOOR,
             f"{hexes[light]} at {cr:.2f}:1 vs surface (floor {ORDINAL_LIGHT_FLOOR}:1)"),
            ("Single hue", spread <= 40, f"hue spread {spread:.0f} degrees (<=40)")):
        if not passed:
            ok = False
        print(f"  [{'PASS' if passed else 'FAIL'}] {name:<24} {detail}")
    return ok


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("palette")
    ap.add_argument("--mode", default="light", choices=["light", "dark"])
    ap.add_argument("--surface", default=None)
    ap.add_argument("--pairs", default="adjacent", choices=["adjacent", "all"])
    ap.add_argument("--ordinal", action="store_true")
    ap.add_argument("--labels", default=None, help="comma-separated names for the slots")
    a = ap.parse_args()

    hexes = [h.strip() for h in a.palette.split(",") if h.strip()]
    surface = a.surface or DEFAULT_SURFACE[a.mode]
    labels = [s.strip() for s in a.labels.split(",")] if a.labels else None

    ok = (check_ordinal(hexes, a.mode, surface) if a.ordinal
          else check(hexes, a.mode, surface, a.pairs, labels))
    print(f"\n  -> {'ALL CHECKS PASS' if ok else 'FAILED - fix the marked checks'}\n")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
