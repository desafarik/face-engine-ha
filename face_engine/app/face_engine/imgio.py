"""Чтение и запись картинок, работающие с кириллицей в путях (cv2.imread/imwrite на Windows не умеют)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def imread(path: str | Path) -> np.ndarray | None:
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


def imwrite(path: str | Path, image: np.ndarray, quality: int = 92) -> bool:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(path.suffix or ".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if ok:
        buf.tofile(str(path))
    return bool(ok)


def expand_crop(frame: np.ndarray, bbox: np.ndarray, factor: float = 1.8) -> np.ndarray:
    """Вырезать область вокруг лица с запасом — для снимков и превью."""
    h, w = frame.shape[:2]
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    half = max(bbox[2] - bbox[0], bbox[3] - bbox[1]) * factor / 2
    x1, y1 = int(max(0, cx - half)), int(max(0, cy - half))
    x2, y2 = int(min(w, cx + half)), int(min(h, cy + half))
    return frame[y1:y2, x1:x2].copy()
