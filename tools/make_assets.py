#!/usr/bin/env python3
"""One-off: draw the section banners and the feed icon into assets/.
Re-run only when sections or colours change in build.py."""
import pathlib
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from build import SECTIONS  # noqa: E402

FONT = "/usr/share/fonts/opentype/inter/"
title_font = ImageFont.truetype(FONT + "InterDisplay-Bold.otf", 92)
kick_font = ImageFont.truetype(FONT + "Inter-SemiBold.otf", 26)
out = ROOT / "assets"
out.mkdir(exist_ok=True)


def hex2rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(c, w, t):
    return tuple(round(a + (b - a) * t) for a, b in zip(c, w))


W, H = 1200, 400
for slug, (title, color) in SECTIONS.items():
    base = hex2rgb(color)
    img = Image.new("RGB", (W, H), base)
    d = ImageDraw.Draw(img)
    # soft diagonal bands for texture
    for i, t in enumerate((0.06, 0.1, 0.14)):
        x0 = W - 520 + i * 150
        d.polygon([(x0, 0), (x0 + 260, 0), (x0 + 60, H), (x0 - 200, H)], fill=mix(base, (255, 255, 255), t))
    d.text((72, 70), "D A I L Y", font=kick_font, fill=mix(base, (255, 255, 255), 0.65))
    d.text((70, H - 80), title, font=title_font, fill=(255, 255, 255), anchor="ls")
    img.save(out / f"s-{slug}.png", optimize=True)

# icon: dark rounded square, white "D", amber bar
S = 512
icon = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(icon)
d.rounded_rectangle([0, 0, S - 1, S - 1], radius=112, fill=(27, 26, 23))
f = ImageFont.truetype(FONT + "InterDisplay-Bold.otf", 330)
d.text((S / 2 - 6, S / 2 + 10), "D", font=f, fill=(255, 253, 249), anchor="mm")
d.rounded_rectangle([140, 400, 372, 424], radius=12, fill=hex2rgb("#f59e0b"))
icon.save(out / "icon.png", optimize=True)
print("assets written to", out)
