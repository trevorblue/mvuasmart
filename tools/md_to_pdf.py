"""Render a Markdown document to a printable PDF.

Why this exists and why it works this way
-----------------------------------------
The usual converters are not available on this machine: pandoc and wkhtmltopdf are not
installed, and weasyprint imports but cannot run because it needs GTK libraries Windows
does not ship. What IS always present on Windows is Microsoft Edge, which can print a
local HTML file to PDF headlessly. So the path is Markdown -> styled HTML -> Edge -> PDF,
with no new system dependencies.

The stylesheet targets paper rather than a screen: a serif face for body text, tables
that do not split across a page break, and headings that keep their first lines with the
text underneath.

Usage:
    python tools/md_to_pdf.py PITCH_REPORT.md
    python tools/md_to_pdf.py PITCH_REPORT.md BACKEND_INTEGRATION.md --out-dir docs/pdf
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

_UNUSED_EDGE = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]

# Characters outside Latin-1 that appear in the documents, and what to print instead.
SUBSTITUTIONS = {
    "⚠️": "!", "⚠": "!", "⭐": "*",
    "✅": "[yes]", "❌": "[no]",
    "→": "->", "←": "<-", "↓": "v", "↑": "^",
    "×": "x", "≥": ">=", "≤": "<=", "≈": "~",
    "—": " - ", "–": "-", "‑": "-",
    "’": "'", "‘": "'", "“": '"', "”": '"',
    "…": "...", "³": "3", "²": "2",
    "⁻": "-", "⁵": "5", "⁰": "0",
    "°": " deg", "µ": "u", "−": "-",
    "─": "-", "│": "|", "┌": "+", "┐": "+",
    "└": "+", "┘": "+", "├": "+", "┤": "+",
    "┬": "+", "┴": "+", "┼": "+",
    # Tall bracket pieces from the Henderson equation, and the flow-diagram arrowhead.
    "⎡": "[", "⎢": "|", "⎣": "[",
    "⎤": "]", "⎥": "|", "⎦": "]",
    "▼": "v", "▲": "^", "•": "-",
}

CSS = """
@page { size: a4 portrait; margin: 1.6cm 1.4cm 1.8cm 1.4cm; }
body {
  font-family: Helvetica, sans-serif;
  font-size: 10.2pt; line-height: 1.5; color: #15202b;
  max-width: 100%; margin: 0;
}
h1 {
  font-family: Helvetica, sans-serif;
  font-size: 19pt; color: #0b3c5d; margin: 20pt 0 8pt;
  border-bottom: 2.5pt solid #0b3c5d; padding-bottom: 5pt;
  page-break-after: avoid;
}
h1:first-of-type { margin-top: 0; }
h2 {
  font-family: Helvetica, sans-serif;
  font-size: 14pt; color: #0b3c5d; margin: 16pt 0 6pt;
  border-bottom: 0.6pt solid #b8c6d0; padding-bottom: 3pt;
  page-break-after: avoid;
}
h3 {
  font-family: Helvetica, sans-serif;
  font-size: 11.5pt; color: #1b4f72; margin: 12pt 0 4pt;
  page-break-after: avoid;
}
h4 { font-family: Helvetica, sans-serif; font-size: 10.5pt; margin: 10pt 0 3pt; }
p { margin: 0 0 7pt; orphans: 2; widows: 2; }
table {
  border-collapse: collapse; width: 100%; margin: 8pt 0 12pt;
  font-size: 9pt; page-break-inside: avoid;
}
th {
  background: #0b3c5d; color: #fff; text-align: left;
  padding: 5pt 7pt; font-family: Helvetica, sans-serif;
  font-size: 8.8pt; font-weight: 600;
}
td { padding: 4.5pt 7pt; border-bottom: 0.5pt solid #d8e0e6; vertical-align: top; }
tr:nth-child(even) td { background: #f4f8fa; }
code {
  font-family: Courier, monospace; font-size: 8.8pt;
  background: #eef3f6; padding: 1pt 3pt; border-radius: 2pt; color: #0b3c5d;
}
pre {
  background: #f4f8fa; border-left: 2.5pt solid #0b3c5d;
  padding: 8pt 10pt; overflow-x: auto; page-break-inside: avoid;
  border-radius: 0 3pt 3pt 0; margin: 8pt 0;
}
pre code { background: none; padding: 0; font-size: 8.2pt; line-height: 1.35; }
blockquote {
  border-left: 3pt solid #4a90b8; margin: 8pt 0; padding: 4pt 0 4pt 11pt;
  color: #2c3e50; font-style: italic; background: #f7fbfd;
  page-break-inside: avoid;
}
ul, ol { margin: 0 0 8pt; padding-left: 18pt; }
li { margin-bottom: 3pt; }
hr { border: none; border-top: 0.8pt solid #b8c6d0; margin: 14pt 0; }
strong { color: #0b2c42; }
a { color: #1b4f72; text-decoration: none; }
"""


def to_html(md_text: str, title: str) -> str:
    import markdown

    # The built-in PDF fonts (Helvetica, Courier) cover Latin-1 only. Anything outside
    # it prints as a blank box, silently - an arrow in "ocean -> rainfall -> vegetation"
    # would simply vanish and change the meaning. So every non-Latin-1 character used in
    # these documents is mapped to an ASCII equivalent before rendering.
    for src, dst in SUBSTITUTIONS.items():
        md_text = md_text.replace(src, dst)
    body = markdown.markdown(
        md_text,
        extensions=["tables", "fenced_code", "sane_lists"],
    )
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{title}</title><style>{CSS}</style></head>"
        f"<body>{body}</body></html>"
    )


def render(md_path: str, out_dir: str) -> str:
    """Markdown -> styled HTML -> PDF, with no browser and no system libraries.

    An earlier version drove headless Edge with --print-to-pdf. It worked once and then
    stopped: Edge exits with code 0, writes nothing to stderr, and silently produces no
    file once another Edge process holds the profile lock. A failure that reports
    success is worse than one that reports failure, so the browser path was dropped
    entirely in favour of xhtml2pdf, which is pure Python.
    """
    from xhtml2pdf import pisa

    with open(md_path, encoding="utf-8") as fh:
        md_text = fh.read()
    title = os.path.splitext(os.path.basename(md_path))[0].replace("_", " ").title()
    html = to_html(md_text, title)

    os.makedirs(out_dir, exist_ok=True)
    out_pdf = os.path.join(
        out_dir, os.path.splitext(os.path.basename(md_path))[0] + ".pdf"
    )
    with open(out_pdf, "wb") as fh:
        status = pisa.CreatePDF(html, dest=fh, encoding="utf-8")
    if status.err or not os.path.exists(out_pdf) or os.path.getsize(out_pdf) < 1000:
        raise SystemExit(f"failed to produce {out_pdf}")
    return out_pdf


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", nargs="+", help="Markdown files to render")
    ap.add_argument("--out-dir", default="docs/pdf")
    a = ap.parse_args()

    for md in a.files:
        if not os.path.exists(md):
            print(f"  missing: {md}")
            continue
        pdf = render(md, a.out_dir)
        print(f"  {os.path.basename(md):28} -> {pdf}  "
              f"({os.path.getsize(pdf):,} bytes)")


if __name__ == "__main__":
    main()
