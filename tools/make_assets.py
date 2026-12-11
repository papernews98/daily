#!/usr/bin/env python3
"""One-off: draw the feed and site icon into assets/icon.png."""
import pathlib

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
FONT = "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf"

S = 512
icon = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(icon)
d.rounded_rectangle([0, 0, S - 1, S - 1], radius=112, fill=(14, 15, 18))
d.text((S / 2 - 6, S / 2 + 10), "D", font=ImageFont.truetype(FONT, 330), fill=(255, 255, 255), anchor="mm")
d.rounded_rectangle([140, 400, 372, 424], radius=12, fill=(242, 166, 90))
icon.save(ROOT / "assets" / "icon.png", optimize=True)
print("wrote assets/icon.png")
