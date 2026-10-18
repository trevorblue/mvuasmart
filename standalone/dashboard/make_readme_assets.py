"""Render the README's images: an animated handset, and a composed hero.

Why these two
-------------
Ngao is not a dashboard with a phone attached. It is a phone service with a dashboard
attached - the officer's map changes nothing until a message reaches somebody holding a
feature phone in a field. So the README leads with the handset, animated, walking the
real USSD flow; and the hero puts that handset beside the map it came from, which is the
whole product in one frame.

Everything is drawn, not screenshotted. A screenshot of a browser is a picture of a
browser; these are laid out for the page they sit on. The USSD text is pulled live from
`standalone.api.ussd.handle()`, the same function Africa's Talking calls, so the screens
cannot drift away from what the service actually says.

Usage: python standalone/dashboard/make_readme_assets.py
"""
from __future__ import annotations

import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(ROOT, "assets", "screens")
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from config import database_url  # noqa: E402

# The validated palette. The status colours are mode-invariant by design - all four
# clear 3:1 on the dark surface too - so only the chrome and ink change between themes.
# The dark column is SELECTED from the documented palette, not an automatic inversion of
# the light one; inverting a surface gives you a grey that no check was ever run against.
ACT, WATCH, ABSTAIN, NONE = "#d03b3b", "#fab219", "#898781", "#0ca30c"
ACCENT_LIGHT, ACCENT_DARK = "#2a78d6", "#3987e5"

THEMES = {
    "light": dict(ink="#0b0b0b", ink2="#52514e", muted="#898781",
                  surface="#fcfcfb", page="#f3f2ee", rule="#e1e0d9",
                  accent=ACCENT_LIGHT,
                  body="#15171a", screen="#dfe7da", screen_ink="#101a12",
                  key="#22262b", key_ink="#e9ece9", key_sub="#6f767c"),
    "dark":  dict(ink="#f0efec", ink2="#c3c2b7", muted="#898781",
                  surface="#1a1a19", page="#0d0d0d", rule="#2c2c2a",
                  accent=ACCENT_DARK,
                  body="#000000", screen="#c9d4c4", screen_ink="#0b140d",
                  key="#141719", key_ink="#e9ece9", key_sub="#6f767c"),
}
T = THEMES["light"]          # rebound by main() for each pass
INK = INK2 = MUTED = SURFACE = PAGE = RULE = ACCENT = None
BODY = SCREEN = SCREEN_INK = None


def use(mode: str) -> None:
    """Bind the module-level names to one theme, so the drawing code stays readable."""
    global T, INK, INK2, MUTED, SURFACE, PAGE, RULE, ACCENT
    global BODY, SCREEN, SCREEN_INK
    T = THEMES[mode]
    INK, INK2, MUTED = T["ink"], T["ink2"], T["muted"]
    SURFACE, PAGE, RULE, ACCENT = T["surface"], T["page"], T["rule"], T["accent"]
    BODY, SCREEN, SCREEN_INK = T["body"], T["screen"], T["screen_ink"]

F = "C:/Windows/Fonts/"


def font(name: str, size: int):
    try:
        return ImageFont.truetype(F + name, size)
    except OSError:
        return ImageFont.load_default()


UI = lambda s: font("segoeui.ttf", s)        # noqa: E731
UIB = lambda s: font("segoeuib.ttf", s)      # noqa: E731
UISB = lambda s: font("seguisb.ttf", s)      # noqa: E731
MONO = lambda s: font("consola.ttf", s)      # noqa: E731


def wrap(draw, text: str, fnt, width: int) -> list[str]:
    out = []
    for para in text.split("\n"):
        if not para:
            out.append("")
            continue
        line = ""
        for word in para.split(" "):
            trial = (line + " " + word).strip()
            if draw.textlength(trial, font=fnt) <= width:
                line = trial
            else:
                out.append(line)
                line = word
        out.append(line)
    return out


def rounded(draw, box, r, fill=None, outline=None, w=1):
    draw.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=w)


def handset(screen_text: str, caption: str = "", w: int = 460, h: int = 620,
            signal: str = "Safaricom", tag: str = "") -> Image.Image:
    """One frame of the phone: body, LCD, the USSD text, a keypad hint."""
    img = Image.new("RGB", (w, h), PAGE)
    d = ImageDraw.Draw(img)

    bx0, by0, bx1, by1 = 70, 28, w - 70, h - 28
    rounded(d, (bx0, by0, bx1, by1), 34, fill=BODY)
    rounded(d, (bx0 + 3, by0 + 3, bx1 - 3, by1 - 3), 31,
             outline=T["key"], w=1)

    # earpiece
    d.rounded_rectangle((w // 2 - 30, by0 + 20, w // 2 + 30, by0 + 26), radius=3,
                        fill=T["key"])

    sx0, sy0, sx1, sy1 = bx0 + 22, by0 + 42, bx1 - 22, by0 + 330
    rounded(d, (sx0, sy0, sx1, sy1), 8, fill=SCREEN)

    # status bar inside the LCD
    d.text((sx0 + 12, sy0 + 9), signal, font=MONO(13), fill="#5c6b5f")
    if tag:
        tw = d.textlength(tag, font=MONO(12))
        rounded(d, (sx1 - 14 - tw - 14, sy0 + 7, sx1 - 12, sy0 + 25), 9, fill=ACCENT)
        d.text((sx1 - 20 - tw, sy0 + 10), tag, font=MONO(12), fill="#ffffff")
    d.line((sx0 + 10, sy0 + 32, sx1 - 10, sy0 + 32), fill="#c3d2c5", width=1)

    body = screen_text[4:] if screen_text[:3] in ("CON", "END") else screen_text
    f = MONO(16)
    y = sy0 + 46
    for line in wrap(d, body, f, sx1 - sx0 - 26):
        d.text((sx0 + 13, y), line, font=f, fill=SCREEN_INK)
        y += 25

    # Keypad: three columns, centred inside the body rather than offset from its left
    # edge. The previous version started at a fixed inset and ran the third column past
    # the phone, which is the sort of thing a screenshot would never show you.
    keyw, keyh, gap = 84, 46, 13
    block = keyw * 3 + gap * 2
    kx0 = bx0 + ((bx1 - bx0) - block) / 2
    ky = sy1 + 30
    keys = [("1", ".,?"), ("2", "abc"), ("3", "def"),
            ("4", "ghi"), ("5", "jkl"), ("6", "mno")]
    for i, (num, sub) in enumerate(keys):
        col, row = i % 3, i // 3
        kx = kx0 + col * (keyw + gap)
        kyy = ky + row * (keyh + gap)
        rounded(d, (kx, kyy, kx + keyw, kyy + keyh), 9, fill=T["key"])
        d.text((kx + keyw / 2 - d.textlength(num, font=UISB(18)) / 2, kyy + 6),
               num, font=UISB(18), fill=T["key_ink"])
        d.text((kx + keyw / 2 - d.textlength(sub, font=UI(10)) / 2, kyy + 28),
               sub, font=UI(10), fill=T["key_sub"])

    if caption:
        cf = UISB(15)
        d.text((w / 2 - d.textlength(caption, font=cf) / 2, by1 - 40),
               caption, font=cf, fill="#8e959b")
    return img


def ussd_frames() -> list[tuple[str, str, str]]:
    """Walk the real USSD flow and keep what each screen says.

    Uses a throwaway handset so the demo subscribers are untouched, and removes it
    afterwards: a README asset must not leave rows behind in a live database.
    """
    import psycopg2
    conn = psycopg2.connect(database_url())
    from standalone.api import ussd as U

    phone = "+254700009999"
    with conn.cursor() as c:
        c.execute("DELETE FROM reports WHERE payload->>'phone' = %s", (phone,))
        c.execute("DELETE FROM subscribers WHERE phone = %s", (phone,))
    conn.commit()

    steps = [("", "Dial *384*5050#", "DIALLING"),
             ("1", "Choose Kiswahili", "1"),
             ("1*2", "Register", "2"),
             ("1*2*1", "Pick the co-operative", "1"),
             ("1*2*1*1", "I am a farmer", "1"),
             ("1*2*1*1*1", "Agree to receive alerts", "1")]
    out = []
    for text, caption, tag in steps:
        screen = U.handle(conn, session_id="readme-gif", phone=phone, text=text)
        conn.commit()
        out.append((screen, caption, tag))

    # and the alert that follows, in both languages
    with conn.cursor() as c:
        c.execute("""SELECT a.body FROM alerts a JOIN wards w ON w.ward_id = a.ward_id
                      WHERE a.lang = 'sw' ORDER BY a.alert_id LIMIT 1""")
        row = c.fetchone()
    if row:
        out.append((f"END SMS\n\n{row[0]}", "The SMS arrives", "SMS"))

    with conn.cursor() as c:
        c.execute("DELETE FROM reports WHERE payload->>'phone' = %s", (phone,))
        c.execute("DELETE FROM subscribers WHERE phone = %s", (phone,))
        c.execute("DELETE FROM ussd_sessions WHERE phone = %s", (phone,))
    conn.commit()
    conn.close()
    return out


def make_gif(suffix: str = "") -> None:
    frames = []
    screens = ussd_frames()
    for screen, caption, tag in screens:
        img = handset(screen, caption, tag=tag)
        # each screen held long enough to read, the last one longer
        frames.append(img)
    durations = [1500] * len(frames)
    durations[0] = 1100
    durations[-1] = 3200
    path = os.path.join(OUT, f"ussd{suffix}.gif")
    frames[0].save(path, save_all=True, append_images=frames[1:],
                   duration=durations, loop=0, optimize=True)
    print(f"  wrote {path}  ({len(frames)} frames)")


def make_hero(suffix: str = "") -> None:
    """The product in one frame: the handset, the instruction, the evidence."""
    W, H = 1600, 760
    img = Image.new("RGB", (W, H), PAGE)
    d = ImageDraw.Draw(img)

    # left: the phone, scaled down
    screens = ussd_frames()
    phone = handset(screens[-1][0], "", w=460, h=620, tag="SMS")
    phone = phone.resize((int(460 * 1.06), int(620 * 1.06)), Image.LANCZOS)
    img.paste(phone, (54, 62))

    x = 560
    d.text((x, 86), "One instruction.", font=UIB(50), fill=INK)
    d.text((x, 146), "Not a forecast.", font=UIB(50), fill=ACCENT)

    for i, line in enumerate([
            "A farmer in Eldoret and a herder in Garissa hear the same",
            "radio forecast and need opposite actions. Ngao turns free",
            "satellite data into one sentence for one ward, on a phone",
            "with no internet, in the language the farmer chose."]):
        d.text((x, 226 + i * 30), line, font=UI(21), fill=INK2)

    # the evidence strip: four figures, hairline divided, same as the dashboard band
    by = 380
    rounded(d, (x, by, W - 60, by + 128), 10, fill=SURFACE, outline=RULE, w=1)
    stats = [("196", "wards", ACT), ("10", "alert types", WATCH),
             ("751", "decisions a day", ACCENT), ("0.000", "calibration gap", NONE)]
    cw = (W - 60 - x) / len(stats)
    for i, (v, k, c) in enumerate(stats):
        cx = x + 26 + i * cw
        if i:
            d.line((x + i * cw, by + 22, x + i * cw, by + 106), fill=RULE, width=1)
        d.rounded_rectangle((cx, by + 24, cx + 26, by + 27), radius=2, fill=c)
        d.text((cx, by + 38), v, font=UIB(36), fill=INK)
        d.text((cx, by + 86), k.upper(), font=UISB(12), fill=MUTED)

    # the decision chips, which are the product's vocabulary
    cy = 560
    cx = x
    for name, colour, meaning in [("ACT", ACT, "do it now"),
                                  ("WATCH", WATCH, "get ready"),
                                  ("ABSTAIN", ABSTAIN, "we will not say"),
                                  ("NONE", NONE, "nothing to send")]:
        tw = d.textlength(name, font=UIB(14))
        rounded(d, (cx, cy, cx + tw + 24, cy + 30), 15, fill=colour)
        d.text((cx + 12, cy + 6), name, font=UIB(14), fill="#ffffff")
        mw = d.textlength(meaning, font=UI(15))
        d.text((cx + tw + 34, cy + 7), meaning, font=UI(15), fill=INK2)
        cx += tw + 44 + mw + 26

    d.line((x, 636, W - 60, 636), fill=RULE, width=1)
    d.text((x, 656),
           "Every probability is calibrated. A confidence number is blank unless it "
           "means something.", font=UI(17), fill=MUTED)
    d.text((x, 684),
           "Two of the twelve alerts failed their own tests. Both say so on every row "
           "they produce.", font=UI(17), fill=MUTED)

    path = os.path.join(OUT, f"hero{suffix}.png")
    img.save(path)
    print(f"  wrote {path}  ({W}x{H})")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for mode in ("light", "dark"):
        use(mode)
        sfx = "" if mode == "light" else "-dark"
        print(f"{mode}:")
        make_gif(sfx)
        make_hero(sfx)
