"""Страница Face Engine в боковом меню Home Assistant (только для администраторов).

Страница — веб-компонент из папки frontend/. С интеграцией она общается через websocket Home Assistant
(команды face_engine/…), токен дополнения в браузер не попадает. Фото людей страница берёт через
/api/face_engine/<запись>/photo/<id> с авторизацией Home Assistant.
"""

from __future__ import annotations

import base64
import binascii
from pathlib import Path
from typing import Any

try:  # Home Assistant 2026+ использует probatio, более ранние — voluptuous (API совпадает)
    import probatio as vol
except ImportError:  # pragma: no cover
    import voluptuous as vol

from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .api import BridgeError
from .const import DOMAIN, signal_update
from .hub import capture_frames

PANEL_URL = "face-engine"
STATIC_URL = "/face_engine_static"
FRONTEND_DIR = Path(__file__).parent / "frontend"
MAX_PHOTOS = 10


async def async_register_panel(hass: HomeAssistant, version: str) -> None:
    await hass.http.async_register_static_paths([StaticPathConfig(STATIC_URL, str(FRONTEND_DIR), False)])
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL,
        webcomponent_name="face-engine-panel",
        module_url=f"{STATIC_URL}/face-engine-panel.js?v={version}",  # версия — чтобы браузер не держал старую
        sidebar_title="Face Engine",
        sidebar_icon="mdi:face-recognition",
        require_admin=True,
    )
    for command in (ws_state, ws_subscribe, ws_rename, ws_merge, ws_delete, ws_delete_unknowns,
                    ws_merge_duplicates, ws_settings, ws_set_zone, ws_add_photos, ws_add_from_camera, ws_stats,
                    ws_angles, ws_delete_angle, ws_delete_main_photo, ws_save_visit_face):
        websocket_api.async_register_command(hass, command)


def _hub(hass: HomeAssistant, entry_id: str | None):
    """Хаб записи интеграции; без entry_id — первой загруженной."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    for entry in entries:
        if entry_id in (None, entry.entry_id):
            return entry.runtime_data
    return None


def _error(connection, msg: dict, err: Exception | str) -> None:
    text = str(err).split(": ", 1)[-1] if isinstance(err, BridgeError) else str(err)
    connection.send_error(msg["id"], "face_engine_error", text)


def _state(hass: HomeAssistant, hub) -> dict[str, Any]:
    ent_reg = er.async_get(hass)
    entry_id = hub.entry.entry_id
    streams = []
    for sid in hub.streams:
        status = hub.stream_status.get(sid, {})
        streams.append({
            "id": sid,
            "label": hub.stream_label(sid),
            "entity_id": ent_reg.async_get_entity_id("camera", DOMAIN, f"{entry_id}_{sid}_camera"),
            "zone": hub.zone(sid),
            "connected": bool(status.get("connected")),
            "camera_fps": status.get("camera_fps"),
            "analysis_fps": status.get("analysis_fps"),
            "frame_ms": status.get("frame_ms"),
            "analyzing": status.get("analyzing"),
            "night": bool(status.get("night")),
            "present": [p.get("name") for p in hub.presence.get(sid, [])],
        })
    return {
        "entry_id": entry_id,
        "title": hub.entry.title,
        "connected": hub.connected,
        "version": hub.version,
        "device": hub.device,
        "settings": hub.settings,
        "persons": list(hub.persons.values()),
        "streams": streams,
    }


def _entry_schema(fields: dict | None = None) -> dict:
    return {vol.Optional("entry_id"): str, **(fields or {})}


@websocket_api.websocket_command({vol.Required("type"): "face_engine/state", **_entry_schema()})
@websocket_api.require_admin
@callback
def ws_state(hass: HomeAssistant, connection, msg: dict) -> None:
    hub = _hub(hass, msg.get("entry_id"))
    entries = [{"entry_id": e.entry_id, "title": e.title} for e in hass.config_entries.async_loaded_entries(DOMAIN)]
    connection.send_result(msg["id"], {"entries": entries, "hub": _state(hass, hub) if hub else None})


@websocket_api.websocket_command({vol.Required("type"): "face_engine/subscribe", **_entry_schema()})
@websocket_api.require_admin
@callback
def ws_subscribe(hass: HomeAssistant, connection, msg: dict) -> None:
    """Сообщать странице, что что-то изменилось (люди, камеры, кто в кадре) — она сама перечитает состояние."""
    hub = _hub(hass, msg.get("entry_id"))
    if hub is None:
        _error(connection, msg, "Интеграция Face Engine не загружена")
        return

    @callback
    def forward() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], {"changed": True}))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, signal_update(hub.entry.entry_id), forward)
    connection.send_result(msg["id"])


def _command(name: str, fields: dict | None = None):
    """Асинхронная команда страницы: найти хаб, выполнить, вернуть результат или текст ошибки."""
    def wrap(func):
        @websocket_api.websocket_command({vol.Required("type"): f"face_engine/{name}", **_entry_schema(fields)})
        @websocket_api.require_admin
        @websocket_api.async_response
        async def handler(hass: HomeAssistant, connection, msg: dict) -> None:
            hub = _hub(hass, msg.get("entry_id"))
            if hub is None:
                _error(connection, msg, "Интеграция Face Engine не загружена")
                return
            try:
                result = await func(hass, hub, msg)
            except (BridgeError, ValueError) as err:
                _error(connection, msg, err)
                return
            connection.send_result(msg["id"], result)
        return handler
    return wrap


@_command("rename", {vol.Required("person_id"): int, vol.Required("name"): str})
async def ws_rename(hass, hub, msg):
    return await hub.api.rename_person(msg["person_id"], msg["name"])


@_command("merge", {vol.Required("person_id"): int, vol.Required("into_id"): int})
async def ws_merge(hass, hub, msg):
    """«Это тот же человек»: перенести все фото и векторы в другого и удалить исходного."""
    target = hub.persons.get(msg["into_id"])
    if target is None or msg["into_id"] == msg["person_id"]:
        raise ValueError("Выберите другого человека")
    return await hub.api.rename_person(msg["person_id"], target["name"])


@_command("delete", {vol.Required("person_id"): int})
async def ws_delete(hass, hub, msg):
    await hub.api.delete_person(msg["person_id"])
    return {}


@_command("delete_unknowns")
async def ws_delete_unknowns(hass, hub, msg):
    return {"deleted": await hub.api.delete_unknowns()}


@_command("merge_duplicates")
async def ws_merge_duplicates(hass, hub, msg):
    return {"merged": await hub.api.merge_unknowns()}


@_command("settings", {vol.Optional("remember_unknowns"): bool, vol.Optional("motion_only"): bool,
                       # пороги: {ключ: число} или "default" — сброс к настройкам дополнения
                       vol.Optional("thresholds"): vol.Any("default", {str: vol.Coerce(float)})})
async def ws_settings(hass, hub, msg):
    changes = {k: msg[k] for k in ("remember_unknowns", "motion_only", "thresholds") if k in msg}
    hub.settings = await hub.api.set_settings(**changes)
    return hub.settings


@_command("set_zone", {vol.Required("stream_id"): str, vol.Optional("zone"): vol.Any(None, [vol.Coerce(float)])})
async def ws_set_zone(hass, hub, msg):
    if msg["stream_id"] not in hub.streams:
        raise ValueError("Нет такой камеры")
    zone = msg.get("zone")
    if zone is not None:
        if len(zone) != 4 or not (0 <= zone[0] < zone[2] <= 1 and 0 <= zone[1] < zone[3] <= 1):
            raise ValueError("Зона: четыре числа от 0 до 1 (лево < право, верх < низ)")
        if (zone[2] - zone[0]) < 0.05 or (zone[3] - zone[1]) < 0.05:
            raise ValueError("Зона слишком маленькая")
        if zone == [0, 0, 1, 1]:
            zone = None
    await hub.async_set_zone(msg["stream_id"], zone)
    return {"zone": zone}


@_command("stats", {vol.Optional("days", default=1): vol.All(vol.Coerce(int), vol.Range(min=1, max=180)),
                    vol.Optional("person_id"): int})
async def ws_stats(hass, hub, msg):
    """Статистика визитов: всего, по часам, по дням, по людям, последние появления."""
    stats = await hub.api.stats(msg["days"], msg.get("person_id"))
    labels = {sid: hub.stream_label(sid) for sid in hub.streams}
    stats["cameras"] = labels
    return stats


async def _refresh_persons(hass, hub) -> None:
    """Число ракурсов и главное фото поменялись — перечитать людей и сообщить странице."""
    hub.persons = {p["id"]: p for p in await hub.api.persons()}
    hub._notify()


@_command("angles", {vol.Required("person_id"): int})
async def ws_angles(hass, hub, msg):
    """Ракурсы человека (фото каждого — /api/face_engine/<запись>/angle/<id>)."""
    return await hub.api.angles(msg["person_id"])


@_command("delete_angle", {vol.Required("angle_id"): int})
async def ws_delete_angle(hass, hub, msg):
    result = await hub.api.delete_angle(msg["angle_id"])
    await _refresh_persons(hass, hub)
    return result


@_command("delete_main_photo", {vol.Required("person_id"): int})
async def ws_delete_main_photo(hass, hub, msg):
    result = await hub.api.delete_main_photo(msg["person_id"])
    await _refresh_persons(hass, hub)
    return result


@_command("save_visit_face", {vol.Required("photo"): vol.Match(r"^[0-9a-f]{16}$"), vol.Required("name"): str,
                              vol.Optional("person_id"): vol.Any(None, int)})
async def ws_save_visit_face(hass, hub, msg):
    """Сохранить лицо с фото визита в базу под именем (фото — /api/face_engine/<запись>/visit/<photo>)."""
    result = await hub.api.save_visit_face(msg["photo"], msg["name"], msg.get("person_id"))
    await _refresh_persons(hass, hub)
    return result


@_command("add_photos", {vol.Required("name"): str, vol.Required("images"): [str]})
async def ws_add_photos(hass, hub, msg):
    if not msg["images"]:
        raise ValueError("Выберите хотя бы одно фото")
    try:
        images = [base64.b64decode(i.split(",", 1)[-1]) for i in msg["images"][:MAX_PHOTOS]]
    except (binascii.Error, ValueError):
        raise ValueError("Не удалось прочитать фото") from None
    return await hub.api.add_person(msg["name"], images)


@_command("add_from_camera", {vol.Required("name"): str, vol.Required("camera"): str,
                                vol.Optional("seconds", default=8): vol.All(vol.Coerce(float), vol.Range(min=3, max=30))})
async def ws_add_from_camera(hass, hub, msg):
    images = await capture_frames(hass, msg["camera"], msg["seconds"])
    if not images:
        raise ValueError("Не удалось получить снимки с камеры")
    return await hub.api.add_person(msg["name"], images)
