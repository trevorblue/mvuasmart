"""Generate the logo and wordmark as light/dark SVG pairs.

Why pairs rather than one file using currentColor
-------------------------------------------------
`fill="currentColor"` is the elegant answer - one file that inherits whatever text colour
it sits beside. It does not work here. When an SVG is referenced through an `<img>` tag,
which is the only way GitHub will render one in a README, the document is isolated: there
is no inherited colour to pick up, so `currentColor` falls back to black and the wordmark
disappears into a dark page.

That was only visible by rendering it against a dark background and looking. So the mark
ships as two files generated from one template, which is the same approach the rest of
the README artwork uses, and they cannot drift apart because this script writes both.

Usage: python assets/make_marks.py
"""
from __future__ import annotations

import os

HERE = os.path.dirname(os.path.abspath(__file__))

# Ink per theme, from the documented palette. The two alert cells are mode-invariant:
# both status hues clear 3:1 on either surface, and keeping them fixed is what lets the
# mark mean the same thing in both themes.
THEMES = {"": "#0b0b0b", "-dark": "#f0efec"}
ACT, WATCH = "#d03b3b", "#fab219"

LOGO = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 140" width="120" height="140"
     role="img" aria-labelledby="t d">
  <title id="t">Ngao</title>
  <desc id="d">A shield divided into wards, one of them alerted.</desc>

  <!-- "Ngao" is Kiswahili for shield, so the silhouette is a shield. Inside it is the
       product: a territory divided into wards, with one carrying an alert and one on
       watch. The service does not warn a country, it warns a ward.

       Geometry only - no gradient, no bevel, no shadow - so it reads at 16px as a
       favicon and at 512px on a slide. The alerted ward is also the only FILLED cell,
       so the mark survives one-colour print and colour-vision deficiency, which is the
       same rule the live map follows. -->

  <defs>
    <clipPath id="ngao-shield">
      <path d="M8 10 H112 V68 C112 100 92 120 60 132 C28 120 8 100 8 68 Z"/>
    </clipPath>
  </defs>

  <g clip-path="url(#ngao-shield)">
    <rect x="0" y="0" width="120" height="140" fill="{ink}" opacity="0.055"/>
    <g stroke="{ink}" stroke-width="2" opacity="0.26" stroke-linecap="square">
      <path d="M34 0 V140 M60 0 V140 M86 0 V140"/>
      <path d="M0 40 H120 M0 70 H120 M0 100 H120"/>
    </g>
    <rect x="60" y="40" width="26" height="30" fill="{watch}"/>
    <rect x="34" y="70" width="26" height="30" fill="{act}"/>
  </g>

  <path d="M8 10 H112 V68 C112 100 92 120 60 132 C28 120 8 100 8 68 Z"
        fill="none" stroke="{ink}" stroke-width="7" stroke-linejoin="round"/>
</svg>
'''

WORDMARK = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 520 140" width="520" height="140"
     role="img" aria-labelledby="wt wd">
  <title id="wt">Ngao</title>
  <desc id="wd">Ngao - ward-level early warning for Kenyan farmers and herders.</desc>

  <!-- Mark, a hairline, then the name and what it does. The rule is doing work rather
       than decorating: it separates a symbol from words without drawing a box, and gives
       the strapline something to sit against.

       Letterforms stay as text rather than being converted to paths, so the name can be
       selected, searched and read aloud by a screen reader. -->

  <g transform="translate(6 10)">
    <defs>
      <clipPath id="wm-shield">
        <path d="M6 7 H84 V51 C84 75 69 90 45 99 C21 90 6 75 6 51 Z"/>
      </clipPath>
    </defs>
    <g clip-path="url(#wm-shield)">
      <rect x="0" y="0" width="90" height="105" fill="{ink}" opacity="0.055"/>
      <g stroke="{ink}" stroke-width="1.6" opacity="0.26" stroke-linecap="square">
        <path d="M25.5 0 V105 M45 0 V105 M64.5 0 V105"/>
        <path d="M0 29 H90 M0 51.5 H90 M0 74 H90"/>
      </g>
      <rect x="45" y="29" width="19.5" height="22.5" fill="{watch}"/>
      <rect x="25.5" y="51.5" width="19.5" height="22.5" fill="{act}"/>
    </g>
    <path d="M6 7 H84 V51 C84 75 69 90 45 99 C21 90 6 75 6 51 Z"
          fill="none" stroke="{ink}" stroke-width="5.2" stroke-linejoin="round"/>
  </g>

  <line x1="116" y1="26" x2="116" y2="114" stroke="{ink}" stroke-width="1.4"
        opacity="0.22"/>

  <g font-family="Segoe UI, -apple-system, BlinkMacSystemFont, Inter, Helvetica Neue, Arial, sans-serif">
    <text x="142" y="68" font-size="52" font-weight="650" letter-spacing="-1.4"
          fill="{ink}">Ngao</text>
    <text x="144" y="98" font-size="15.5" letter-spacing="0.2"
          fill="{ink}" opacity="0.62">Ward-level early warning for Kenya</text>
  </g>
</svg>
'''


def main() -> None:
    for suffix, ink in THEMES.items():
        for name, tpl in (("logo", LOGO), ("wordmark", WORDMARK)):
            path = os.path.join(HERE, f"{name}{suffix}.svg")
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(tpl.format(ink=ink, act=ACT, watch=WATCH))
            print(f"  wrote {os.path.basename(path)}  (ink {ink})")


if __name__ == "__main__":
    main()
