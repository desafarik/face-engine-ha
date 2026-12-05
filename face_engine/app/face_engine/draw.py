"""Отрисовка рамок и подписей. Текст рисуется через Pillow, чтобы работала кириллица."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = [
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]

COLORS = {  # BGR
    "known": (80, 200, 60),
    "unknown": (0, 140, 255),
    "pending": (180, 180, 180),
    "poor": (90, 90, 90),
}


@lru_cache(maxsize=8)
def _font(size: int):
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def annotate(frame: np.ndarray, items: list[dict], header: str = "") -> np.ndarray:
    """items: {bbox, text, sub, style}. Возвращает копию кадра с разметкой."""
    out = frame.copy()
    scale = max(1.0, out.shape[1] / 1280)
    thick = max(2, int(2 * scale))
    for it in items:
        x1, y1, x2, y2 = map(int, it["bbox"])
        cv2.rectangle(out, (x1, y1), (x2, y2), COLORS[it["style"]], thick)

    img = Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(img)
    font, small = _font(int(20 * scale)), _font(int(14 * scale))
    for it in items:
        x1, y1, x2, y2 = map(int, it["bbox"])
        b, g, r = COLORS[it["style"]]
        text = it["text"]
        tw, th = draw.textbbox((0, 0), text, font=font)[2:]
        ty = y1 - th - 8 if y1 - th - 8 > 0 else y2 + 4
        draw.rectangle([x1, ty, x1 + tw + 10, ty + th + 6], fill=(r, g, b))
        draw.text((x1 + 5, ty + 1), text, font=font, fill=(0, 0, 0))
        if it.get("sub"):
            draw.text((x1 + 2, y2 + 4 if ty < y1 else ty + th + 10), it["sub"], font=small, fill=(r, g, b))
    if header:
        draw.rectangle([0, 0, draw.textbbox((0, 0), header, font=small)[2] + 12, int(24 * scale)], fill=(0, 0, 0))
        draw.text((6, 3), header, font=small, fill=(255, 255, 255))
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


def placeholder(text: str, size: tuple[int, int] = (640, 360)) -> np.ndarray:
    img = np.zeros((size[1], size[0], 3), np.uint8)
    return annotate(img, [], header=text)
