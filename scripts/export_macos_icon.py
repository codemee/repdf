"""Generate the macOS app icon: artwork on its own Apple-template squircle.

macOS adds a gray backing plate to icons without their own squircle, and shows
full-bleed icons too large. The squircle occupies 824px of the 1024px canvas.
Regenerate after changing ``repdf.png``:  uv run python scripts/export_macos_icon.py
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ASSETS = Path(__file__).resolve().parents[1] / "src" / "repdf" / "assets"
SRC = ASSETS / "repdf.png"
OUT = ASSETS / "repdf-macos.png"
S, T, SS = 1024, 824, 4
M = (S - T) // 2


def main():
    art = Image.open(SRC).convert("RGBA")
    art = art.crop(art.getchannel("A").point(lambda a: 255 if a >= 32 else 0).getbbox())
    # Superellipse polygon, supersampled for smooth edges.
    n, size, points = 5.0, T * SS, []
    for i in range(720):
        t = 2 * math.pi * i / 720
        c, s = math.cos(t), math.sin(t)
        x = math.copysign(abs(c) ** (2 / n), c)
        y = math.copysign(abs(s) ** (2 / n), s)
        points.append(((x + 1) / 2 * (size - 1), (y + 1) / 2 * (size - 1)))
    big = Image.new("L", (size, size), 0)
    ImageDraw.Draw(big).polygon(points, fill=255)
    mask = big.resize((T, T), Image.Resampling.LANCZOS)
    top, bottom = (250, 252, 254), (214, 224, 234)
    plate = Image.new("RGBA", (T, T))
    draw = ImageDraw.Draw(plate)
    for y in range(T):
        k = y / (T - 1)
        draw.line([(0, y), (T, y)], fill=tuple(round(top[i] * (1 - k) + bottom[i] * k) for i in range(3)) + (255,))
    plate.putalpha(mask)
    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    block = Image.new("RGBA", (T, T), (0, 0, 0, 0))
    block.putalpha(mask.point(lambda a: a * 70 // 255))
    shadow.paste(block, (M, M + 10), block)
    canvas = Image.alpha_composite(canvas, shadow.filter(ImageFilter.GaussianBlur(14)))
    canvas.alpha_composite(plate, (M, M))
    ratio = int(T * 0.68) / max(art.size)
    art = art.resize((round(art.width * ratio), round(art.height * ratio)), Image.Resampling.LANCZOS)
    canvas.alpha_composite(art, ((S - art.width) // 2, (S - art.height) // 2 + 6))
    canvas.save(OUT)


if __name__ == "__main__":
    main()
