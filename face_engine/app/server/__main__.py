"""Точка входа дополнения: python -m server

В дополнении Home Assistant настройки берутся из /data/options.json (вкладка «Конфигурация»),
данные (модели, база лиц, токен) хранятся в /data. Вне Home Assistant (обычный Docker) —
переменные окружения FACE_* и папка FACE_DATA_DIR.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import secrets
import shutil
import socket
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import aiohttp
from aiohttp import web

from face_engine.config import DEFAULTS

from . import __version__
from .server import create_app
from .service import FaceService

logger = logging.getLogger("server")

DATA = Path(os.environ.get("FACE_DATA_DIR", "/data"))
HA_CONFIG = Path(os.environ.get("FACE_HA_CONFIG", "/homeassistant"))
INTEGRATION_SRC = Path(os.environ.get("FACE_INTEGRATION_SRC", "/integration/face_engine"))
PORT = int(os.environ.get("FACE_PORT", "8765"))

OPTION_DEFAULTS = {
    "install_integration": True,
    "model": "buffalo_l",
    "det_size": 640,
    "process_fps": 3.0,
    "known_threshold": 0.42,
    "unknown_threshold": 0.28,
    "remember_unknowns": True,
    "unknown_keep_days": 14,
    "unknown_merge_threshold": 0.5,
    "learning": True,
    "save_snapshots": False,
    "log_level": "info",
}


def load_options() -> dict:
    opts = dict(OPTION_DEFAULTS)
    path = DATA / "options.json"
    if path.exists():
        opts.update(json.loads(path.read_text(encoding="utf-8")))
    for key, default in OPTION_DEFAULTS.items():  # переопределение через окружение (обычный Docker)
        env = os.environ.get(f"FACE_{key.upper()}")
        if env is not None:
            opts[key] = env.lower() in ("1", "true", "yes") if isinstance(default, bool) else type(default)(env)
    return opts


def engine_config(opts: dict) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    cfg["models"].update(pack=opts["model"], dir=str(DATA / "models"), det_size=int(opts["det_size"]),
                         device="auto", gpu_id="auto")
    cfg["cameras"] = []
    cfg["processing"]["process_fps"] = float(opts["process_fps"])
    cfg["recognition"].update(known_threshold=float(opts["known_threshold"]),
                              unknown_threshold=float(opts["unknown_threshold"]))
    cfg["unknowns"].update(enabled=bool(opts["remember_unknowns"]), keep_days=float(opts["unknown_keep_days"]),
                           merge_threshold=float(opts["unknown_merge_threshold"]))
    cfg["learning"]["enabled"] = bool(opts["learning"])
    cfg["events"].update(log_file=str(DATA / "events.jsonl"), save_snapshots=bool(opts["save_snapshots"]))
    cfg["storage"]["dir"] = str(DATA)
    cfg["display"]["show_window"] = False
    return cfg


def setup_logging(level: str) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%H:%M:%S"))
    file = RotatingFileHandler(DATA / "engine.log", maxBytes=5_000_000, backupCount=2, encoding="utf-8")
    file.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [console, file]
    root.setLevel(getattr(logging, str(level).upper(), logging.INFO))
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)


def get_token() -> str:
    if os.environ.get("FACE_TOKEN"):
        return os.environ["FACE_TOKEN"]
    path = DATA / "token"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    token = secrets.token_urlsafe(24)
    path.write_text(token, encoding="utf-8")
    return token


def _version(manifest: Path) -> str | None:
    try:
        return json.loads(manifest.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError):
        return None


def install_integration() -> None:
    """Скопировать интеграцию в config/custom_components, если её там нет или она старее."""
    if not HA_CONFIG.is_dir() or not INTEGRATION_SRC.is_dir():
        logger.info("Папка конфигурации Home Assistant недоступна — интеграцию установите вручную")
        return
    target = HA_CONFIG / "custom_components" / "face_engine"
    new, old = _version(INTEGRATION_SRC / "manifest.json"), _version(target / "manifest.json")
    if new == old:
        logger.info("Интеграция face_engine %s уже установлена", new)
        return
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(INTEGRATION_SRC, target, ignore=shutil.ignore_patterns("__pycache__"))
    logger.warning("Интеграция face_engine %s %s. Перезапустите Home Assistant "
                   "(Настройки → Система → Перезапуск), чтобы она загрузилась.",
                   new, "обновлена" if old else "установлена")


async def announce(token: str) -> None:
    """Сообщить Home Assistant о себе: появится карточка «Обнаружено: Face Engine»."""
    supervisor_token = os.environ.get("SUPERVISOR_TOKEN")
    if not supervisor_token:
        return
    payload = {"service": "face_engine", "config": {"host": socket.gethostname(), "port": PORT, "token": token}}
    for attempt in range(10):
        try:
            async with aiohttp.ClientSession() as s, s.post(
                "http://supervisor/discovery", json=payload,
                headers={"Authorization": f"Bearer {supervisor_token}"}, timeout=aiohttp.ClientTimeout(total=15),
            ) as r:
                if r.status == 200:
                    logger.info("Home Assistant уведомлён о дополнении (адрес %s:%d)", payload["config"]["host"], PORT)
                    return
                logger.warning("Supervisor не принял обнаружение: %s %s", r.status, await r.text())
                return
        except (aiohttp.ClientError, TimeoutError) as e:
            logger.debug("Supervisor недоступен (%s), повтор", e)
            await asyncio.sleep(5 * (attempt + 1))


def main() -> None:
    opts = load_options()
    setup_logging(opts["log_level"])
    logger.info("Face Engine %s", __version__)
    if opts["install_integration"]:
        install_integration()
    token = get_token()

    service = FaceService(engine_config(opts))
    logger.info("Модель %s на %s, база: %s", opts["model"], service.analyzer.device, service.db.stats())
    app = create_app(service, token, presence_timeout=2.0)

    async def on_startup(_app):
        asyncio.get_running_loop().create_task(announce(token))

    app.on_startup.append(on_startup)
    logger.info("API на порту %d. Для ручного подключения интеграции: адрес %s, токен в файле %s",
                PORT, socket.gethostname(), DATA / "token")
    web.run_app(app, host="0.0.0.0", port=PORT, print=None, access_log=None)


if __name__ == "__main__":
    main()
