#!/usr/bin/env python3
"""Put a short caption above each real EZ Trivia screen capture.

Usage: compose_eztrivia_screenshots.py CAPTURES_DIR OUTPUT_DIR

CAPTURES_DIR holds one folder per device, as the "App Store screenshots" and
"Android Play Store Images" workflows make them. The app screen is scaled and never cropped, retouched or
drawn, and each output keeps the exact pixel size of its capture, which is a
size its store accepts.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageStat

SCENES = [
    ("01-friend", "Challenge your friends", "Same ten questions. Who scores higher?", ("#4F46E5", "#0EA5E9")),
    ("02-daily", "A new quiz every day", "Ten questions. Everyone plays the same set.", ("#F97316", "#DB2777")),
    ("03-answered", "Learn something new", "Every answer comes with an explanation.", ("#2563EB", "#4F46E5")),
    ("04-daily-result", "Keep your streak going", "Finish the Daily Challenge each day.", ("#F59E0B", "#EA580C")),
    ("05-categories", "Pick your category", "18 categories, from history to video games.", ("#9333EA", "#4F46E5")),
    ("06-achievements", "Earn achievements", "19 to unlock as you play.", ("#0D9488", "#2563EB")),
]
FONT_DIRS = [Path("/usr/share/fonts/opentype/inter"), Path("/usr/share/fonts/truetype/inter")]


def font(name, size):
    for folder in FONT_DIRS:
        for suffix in (".otf", ".ttf"):
            path = folder / (name + suffix)
            if path.exists():
                return ImageFont.truetype(str(path), size)
    raise SystemExit("Inter is not installed (apt-get install fonts-inter)")


def rgb(value):
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def background(size, colors):
    top, bottom = map(rgb, colors)
    strip = Image.new("RGB", (1, size[1]))
    for y in range(size[1]):
        t = y / (size[1] - 1)
        strip.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    return strip.resize(size)


def compose(capture, title, subtitle, colors):
    width, height = capture.size
    canvas = background(capture.size, colors)
    draw = ImageDraw.Draw(canvas)

    title_font = font("Inter-Bold", round(width * 0.074))
    subtitle_font = font("Inter-Medium", round(width * 0.036))
    for text, face in ((title, title_font), (subtitle, subtitle_font)):
        if draw.textlength(text, font=face) > width * 0.92:
            raise SystemExit(f"caption does not fit: {text}")
    draw.text((width / 2, height * 0.052), title, font=title_font, fill="white", anchor="mm")
    draw.text((width / 2, height * 0.052 + width * 0.075), subtitle, font=subtitle_font, fill="white", anchor="mm")

    # Whole screen, scaled to the space left under the caption.
    top = round(height * 0.052 + width * 0.135)
    scale = (height - top - round(height * 0.025)) / height
    screen = capture.resize((round(width * scale), round(height * scale)), Image.Resampling.LANCZOS)
    mask = Image.new("L", screen.size, 0)
    # An iPad puts the clock close to the corner, so its corners are tighter.
    radius = 0.05 if height > width * 1.6 else 0.018
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, *screen.size), radius=round(width * radius), fill=255)
    canvas.paste(screen, ((width - screen.width) // 2, top), mask)
    return canvas


def main(source, output):
    devices = sorted(p for p in Path(source).iterdir() if p.is_dir())
    if not devices:
        raise SystemExit("no device folders in " + str(source))
    for device in devices:
        target = Path(output) / device.name
        target.mkdir(parents=True, exist_ok=True)
        for name, title, subtitle, colors in SCENES:
            path = device / (name + ".png")
            if not path.is_file():
                raise SystemExit(f"missing capture: {path}")
            capture = Image.open(path).convert("RGB")
            if ImageStat.Stat(capture.resize((80, 150))).stddev[0] < 5:
                raise SystemExit(f"blank capture: {path}")
            compose(capture, title, subtitle, colors).save(target / path.name)
            print(target / path.name, capture.size)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
