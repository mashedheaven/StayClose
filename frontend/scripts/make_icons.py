"""Regenerate the PWA icons and the invite link-preview image.

    python -m venv .venv && .venv/bin/pip install pillow
    .venv/bin/python scripts/make_icons.py

The mark is two overlapping rings: two people, staying close.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "public"
SAGE = (79, 122, 99)
PAPER = (251, 248, 243)
INK = (43, 38, 34)
MUTED = (107, 98, 90)
WHITE = (255, 255, 255)
SS = 4  # supersampling factor for smooth edges


def rings(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, width: float, color) -> None:
    offset = r * 0.5
    for x in (cx - offset, cx + offset):
        draw.ellipse((x - r, cy - r, x + r, cy + r), outline=color, width=round(width))


def icon(size: int, *, maskable: bool = False, rounded: bool = True) -> Image.Image:
    big = size * SS
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    if maskable or not rounded:
        draw.rectangle((0, 0, big, big), fill=SAGE)
    else:
        draw.rounded_rectangle((0, 0, big - 1, big - 1), radius=big * 0.22, fill=SAGE)
    scale = 0.62 if maskable else 0.8  # keep the mark inside the maskable safe zone
    r = big * 0.25 * scale
    rings(draw, big / 2, big / 2, r, big * 0.055 * scale, WHITE)
    return img.resize((size, size), Image.LANCZOS)


def og_image() -> Image.Image:
    w, h = 1200, 630
    big = Image.new("RGB", (w * SS, h * SS), PAPER)
    draw = ImageDraw.Draw(big)
    rings(draw, 300 * SS, h / 2 * SS, 120 * SS, 18 * SS, SAGE)
    img = big.resize((w, h), Image.LANCZOS)
    draw = ImageDraw.Draw(img)
    title = ImageFont.load_default(size=72)
    body = ImageFont.load_default(size=34)
    draw.text((520, 210), "StayClose", font=title, fill=INK)
    draw.text((520, 312), "A gentle way to keep in touch", font=body, fill=MUTED)
    draw.text((520, 360), "with the people who matter.", font=body, fill=MUTED)
    draw.text((520, 440), "No feeds. No streaks. No pressure.", font=body, fill=SAGE)
    return img


def main() -> None:
    OUT.mkdir(exist_ok=True)
    icon(192).save(OUT / "icon-192.png")
    icon(512).save(OUT / "icon-512.png")
    icon(512, maskable=True).save(OUT / "icon-maskable-512.png")
    icon(180, rounded=False).convert("RGB").save(OUT / "apple-touch-icon.png")
    og_image().save(OUT / "og-invite.png", optimize=True)
    print("icons written to", OUT)


if __name__ == "__main__":
    main()
