"""Скачивание и поиск ONNX-моделей InsightFace (детектор SCRFD + распознавание ArcFace).

Модели InsightFace распространяются для некоммерческого использования.
"""

from __future__ import annotations

import logging
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

logger = logging.getLogger(__name__)

PACK_URL = "https://github.com/deepinsight/insightface/releases/download/v0.7/{pack}.zip"


def _find(pack_dir: Path) -> tuple[Path | None, Path | None]:
    det = next(iter(sorted(pack_dir.glob("det_*.onnx"))), None)
    rec = next(iter(sorted(pack_dir.glob("w600k_*.onnx"))), None)
    return det, rec


def _download(url: str, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    logger.info("Скачиваю %s", url)
    with urllib.request.urlopen(url, timeout=60) as resp, open(tmp, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if total and sys.stderr.isatty():
                sys.stderr.write(f"\r  {done / 1e6:6.1f} / {total / 1e6:.1f} МБ")
                sys.stderr.flush()
    if total and sys.stderr.isatty():
        sys.stderr.write("\n")
    tmp.replace(dest)


def ensure_models(pack: str, models_dir: str | Path) -> tuple[Path, Path]:
    """Вернуть пути (детектор, распознавание); скачать пакет при первом запуске."""
    pack_dir = Path(models_dir) / pack
    det, rec = _find(pack_dir)
    if det and rec:
        return det, rec

    pack_dir.mkdir(parents=True, exist_ok=True)
    archive = pack_dir.parent / f"{pack}.zip"
    if not archive.exists():
        _download(PACK_URL.format(pack=pack), archive)

    with zipfile.ZipFile(archive) as zf:
        for member in zf.namelist():
            name = Path(member).name
            if name.endswith(".onnx") and (name.startswith("det_") or name.startswith("w600k_")):
                with zf.open(member) as src, open(pack_dir / name, "wb") as dst:
                    shutil.copyfileobj(src, dst)
    archive.unlink(missing_ok=True)

    det, rec = _find(pack_dir)
    if not (det and rec):
        raise RuntimeError(f"В пакете {pack} не нашлись det_*.onnx и w600k_*.onnx")
    logger.info("Модели готовы: %s, %s", det.name, rec.name)
    return det, rec
