"""Regenerate the PWA icons and the invite link-preview image.

    python -m venv .venv && .venv/bin/pip install pillow
    .venv/bin/python scripts/make_icons.py

The mark is two overlapping rings: two people, staying close.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "public"
# The design's palette (src/index.css).
PRIMARY = (47, 84, 67)
SAGE = (61, 106, 83)
PAPER = (243, 240, 234)
INK = (35, 32, 29)
MUTED = (90, 82, 75)
WHITE = (255, 255, 255)
GLOW_SAGE = (134, 180, 153)
GLOW_PEACH = (240, 196, 156)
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
        draw.rectangle((0, 0, big, big), fill=PRIMARY)
    else:
        draw.rounded_rectangle((0, 0, big - 1, big - 1), radius=big * 0.22, fill=PRIMARY)
    scale = 0.62 if maskable else 0.8  # keep the mark inside the maskable safe zone
    r = big * 0.25 * scale
    rings(draw, big / 2, big / 2, r, big * 0.055 * scale, WHITE)
    return img.resize((size, size), Image.LANCZOS)


def glow(img: Image.Image, cx: int, cy: int, radius: int, color, strength: float) -> None:
    """A soft radial light, like the ones behind the app's glass."""
    falloff = ImageChops.invert(Image.radial_gradient("L")).resize((radius * 2, radius * 2), Image.BICUBIC)
    mask = falloff.point(lambda v: int(max(0, v - 80) / 175 * 255 * strength))
    img.paste(Image.new("RGB", mask.size, color), (cx - radius, cy - radius), mask)


def font(name: str, size: int, weight: int | None = None) -> ImageFont.FreeTypeFont:
    face = ImageFont.truetype(OUT / "fonts" / f"{name}.woff2", size)
    if weight:
        face.set_variation_by_axes([weight])
    return face


def og_image() -> Image.Image:
    w, h = 1200, 630
    img = Image.new("RGB", (w, h), PAPER)
    glow(img, 120, 60, 460, GLOW_SAGE, 0.6)
    glow(img, 1060, 620, 480, GLOW_PEACH, 0.55)
    mark = Image.new("L", (w * SS, h * SS), 0)
    rings(ImageDraw.Draw(mark), 290 * SS, h / 2 * SS, 112 * SS, 17 * SS, 255)
    img.paste(Image.new("RGB", (w, h), SAGE), (0, 0), mark.resize((w, h), Image.LANCZOS))
    draw = ImageDraw.Draw(img)
    draw.text((530, 170), "StayClose", font=font("instrument-serif-latin", 118), fill=INK)
    body = font("instrument-sans-latin", 37, 400)
    draw.text((534, 322), "A gentle way to keep in touch", font=body, fill=MUTED)
    draw.text((534, 372), "with the people who matter.", font=body, fill=MUTED)
    draw.text((534, 450), "No feeds. No streaks. No pressure.", font=font("instrument-sans-latin", 32, 600), fill=SAGE)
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
