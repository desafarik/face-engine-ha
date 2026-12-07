"""Загрузка config.yaml с значениями по умолчанию и подстановкой переменных окружения."""

from __future__ import annotations

import copy
import os
import re
from pathlib import Path
from typing import Any

import yaml

try:
    from dotenv import load_dotenv
except ImportError:  # python-dotenv необязателен
    load_dotenv = None

DEFAULTS: dict[str, Any] = {
    "models": {
        "pack": "buffalo_l",
        "dir": "models_store",
        "det_size": 640,
        "device": "auto",
        "gpu_id": "auto",
    },
    "cameras": [{"name": "laptop", "source": 0, "enabled": True}],
    "processing": {"process_fps": 10},
    "quality": {
        "min_face_size": 50,
        "min_det_score": 0.6,
        "max_yaw": 40,
        "min_blur": 15,
    },
    "recognition": {
        "known_threshold": 0.42,
        "unknown_threshold": 0.28,
        "confirm_frames": 3,
        "margin": 0.04,  # два знакомых ближе друг к другу по сходству — не решать (не путать похожих)
        "window": 7,
        "track_max_age": 1.5,
    },
    "learning": {
        "enabled": True,
        "min_similarity": 0.50,
        "min_quality": 0.45,
        "max_redundancy": 0.85,
        "max_per_person": 30,
        "interval": 2.0,
    },
    "unknowns": {"enabled": True, "keep_days": 14, "max_embeddings": 10, "merge_threshold": 0.5},
    "events": {
        "cooldown": 60,
        "log_file": "data/events.jsonl",
        "save_snapshots": True,
    },
    "storage": {"dir": "data"},
    "display": {"show_window": True},
}

_ENV_RE = re.compile(r"\$\{(\w+)(?::-([^}]*))?\}")


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _expand(value: Any) -> Any:
    if isinstance(value, str):
        return _ENV_RE.sub(lambda m: os.environ.get(m.group(1), m.group(2) or ""), value)
    if isinstance(value, list):
        return [_expand(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    return value


def load_config(path: str | Path = "config.yaml") -> dict:
    path = Path(path).resolve()
    base_dir = path.parent
    if load_dotenv is not None:
        load_dotenv(base_dir / ".env")

    user: dict = {}
    if path.exists():
        with open(path, encoding="utf-8") as f:
            user = yaml.safe_load(f) or {}

    cfg = _expand(_merge(DEFAULTS, user))

    # Относительные пути — от папки с конфигом, а не от текущей директории.
    def _abs(p: str) -> str:
        p = Path(p)
        return str(p if p.is_absolute() else base_dir / p)

    cfg["models"]["dir"] = _abs(cfg["models"]["dir"])
    cfg["storage"]["dir"] = _abs(cfg["storage"]["dir"])
    if cfg["events"].get("log_file"):
        cfg["events"]["log_file"] = _abs(cfg["events"]["log_file"])
    return cfg


def parse_source(source: Any) -> int | str | None:
    """0 / "0" → номер веб-камеры; строка → URL или путь к видео; пусто → None."""
    if source is None:
        return None
    if isinstance(source, int):
        return source
    source = str(source).strip()
    if not source:
        return None
    if source.isdigit():
        return int(source)
    return source


def mask_source(source: Any) -> str:
    """Скрыть в URL для логов логин, пароль и параметры запроса (там бывают токены доступа)."""
    text = re.sub(r"//[^/@]+@", "//***@", str(source))
    return re.sub(r"\?.*$", "?***", text)
