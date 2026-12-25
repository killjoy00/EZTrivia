#!/usr/bin/env python3
"""Compose the 1.1 App Store screenshots from real simulator captures.

Usage: ultttt_screenshots_v11.py CAPTURES OUTPUT PROPOSAL_JSON
Reads CAPTURES/<locale>/<device>/<scene>.png and writes the same tree to OUTPUT,
with the title from the proposal above the untouched capture.
"""
import json
from pathlib import Path
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageStat

LOCALES = ("en-US", "en-GB")
# Apple's accepted portrait sizes for APP_IPHONE_67 and APP_IPAD_PRO_3GEN_129.
DEVICES = {"iphone": ((1290, 2796), (1320, 2868), (1260, 2736)),
           "ipad": ((2064, 2752), (2048, 2732))}
FONTS = ("/System/Library/Fonts/Supplemental/Arial Bold.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf")


def font(size):
    for path in FONTS:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    raise SystemExit("No bold system font found")


def compose(capture, title, device):
    if capture.size not in DEVICES[device]:
        raise SystemExit(f"Unexpected {device} capture size {capture.size}")
    if ImageStat.Stat(capture.convert("L").resize((80, 150))).stddev[0] < 8:
        raise SystemExit("Blank capture")
    w, h = capture.size
    canvas = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(canvas)
    for y in range(h):
        t = y / (h - 1)
        draw.line((0, y, w, y), fill=(round(45 + 73 * t), round(146 - 70 * t), round(243 - 28 * t)))
    lines, size = title.split("\n"), round(w * (0.088 if device == "iphone" else 0.06))
    while max(draw.textlength(line, font=font(size)) for line in lines) > w * 0.9:
        size -= 2
    top = round(h * 0.03)
    for line in lines:
        draw.text((w // 2, top), line, font=font(size), fill="white", anchor="mt")
        top += round(size * 1.2)
    top += round(h * 0.018)
    height = h - top - round(h * 0.03)
    app = capture.convert("RGB").resize((round(w * height / h), height), Image.Resampling.LANCZOS)
    x, radius = (w - app.width) // 2, round(w * 0.045)
    mask = Image.new("L", app.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, app.width - 1, app.height - 1), radius=radius, fill=255)
    shadow = Image.new("L", (w, h), 0)
    shadow.paste(mask.point(lambda v: v * 140 // 255), (x, top + 15))
    canvas.paste((13, 18, 62), (0, 0), shadow.filter(ImageFilter.GaussianBlur(24)))
    canvas.paste(app, (x, top), mask)
    return canvas


def main(source, output, proposal):
    scenes = json.loads(Path(proposal).read_text())["screenshots"]
    for locale in LOCALES:
        for device in DEVICES:
            previous = []
            for index, item in enumerate(scenes, 1):
                with Image.open(Path(source, locale, device, item["scene"] + ".png")) as capture:
                    image = compose(capture, item["title"], device)
                    raw = capture.convert("RGB").copy()
                if any(p.size == raw.size and ImageChops.difference(p, raw).getbbox() is None for p in previous):
                    raise SystemExit(f"Two {locale} {device} captures are identical: {item['scene']}")
                previous.append(raw)
                target = Path(output, locale, device, f"ultttt-11-{index:02d}-{item['scene']}.png")
                target.parent.mkdir(parents=True, exist_ok=True)
                image.save(target, "PNG", optimize=True)
                print(target, image.size)


if __name__ == "__main__":
    main(*sys.argv[1:])
