#!/usr/bin/env python3
"""One-off: draw the feed and site icon (a page of news) into assets/icon.png and favicon.ico."""
import pathlib

from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parent.parent
INK, WHITE, AMBER, GREY = (14, 15, 18), (255, 255, 255), (242, 166, 90), (120, 124, 135)
S = 512
im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(im)
d.rounded_rectangle([0, 0, S - 1, S - 1], radius=112, fill=INK)
d.rounded_rectangle([112, 128, 400, 176], radius=14, fill=AMBER)
for y, w in ((222, 288), (272, 288), (322, 200), (372, 240)):
    d.rounded_rectangle([112, y, 112 + w, y + 24], radius=12, fill=WHITE if y < 300 else GREY)
im.save(ROOT / "assets" / "icon.png", optimize=True)
im.resize((32, 32), Image.LANCZOS).save(ROOT / "favicon.ico", sizes=[(16, 16), (32, 32)])
print("wrote assets/icon.png and favicon.ico")
