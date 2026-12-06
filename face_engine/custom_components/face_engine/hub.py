"""Связь с дополнением: какие потоки нужны правилам, WebSocket, снимки для камер без потока."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from urllib.parse import urlparse
from dataclasses import dataclass, field

import aiohttp

from homeassistant.components.camera import async_get_image, async_get_stream_source
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .api import BridgeError, FaceBridgeApi
from .const import (
    CONF_CAMERA,
    CONF_VIDEO_MODE,
    CONF_ZONES,
    DOMAIN,
    EVENT_FACE,
    SERVER_CAMERA_PREFIX,
    SNAPSHOT_FPS,
    SUBENTRY_RULE,
    URL_SCHEMES,
    VIDEO_AUTO,
    VIDEO_SNAPSHOTS,
    VIDEO_STREAM,
    signal_update,
)

_LOGGER = logging.getLogger(__name__)
_MODE_RANK = {VIDEO_AUTO: 0, VIDEO_STREAM: 1, VIDEO_SNAPSHOTS: 2}
REAPPEAR_GAP = 60  # с: вернулся в кадр быстрее — это то же появление, а не новое
STREAM_REFRESH_AFTER = 60  # с: столько поток камеры может не работать, прежде чем брать свежий адрес
REFRESH_ATTEMPTS = 2  # «Авто»: после стольких неудачных обновлений адреса — перейти на снимки


def mask_url(url: str) -> str:
    return re.sub(r"\?.*$", "", re.sub(r"//[^/@]+@", "//", url))


async def capture_frames(hass: HomeAssistant, entity_id: str, seconds: float) -> list[bytes]:
    """Снимки с камеры Home Assistant в течение seconds секунд (примерно 1,4 в секунду) — для добавления человека."""
    images, loop = [], asyncio.get_running_loop()
    end = loop.time() + seconds
    while loop.time() < end:
        started = loop.time()
        try:
            images.append((await async_get_image(hass, entity_id, timeout=10)).content)
        except HomeAssistantError:
            pass
        await asyncio.sleep(max(0.0, 0.7 - (loop.time() - started)))
    return images


def stream_id_for(camera: str) -> str:
    """Стабильный id потока в дополнении для значения «камера» из правила."""
    if camera.startswith(SERVER_CAMERA_PREFIX):
        base = "server_" + camera[len(SERVER_CAMERA_PREFIX):]
    elif camera.startswith("camera."):
        base = "ha_" + camera[len("camera."):]
    else:
        return "url_" + hashlib.sha1(camera.encode()).hexdigest()[:12]
    sid = re.sub(r"[^a-z0-9_]", "_", base.lower())
    if sid != base.lower():  # были не-латинские символы — добавить хэш, чтобы не было совпадений
        sid = f"{sid[:50]}_{hashlib.sha1(base.encode()).hexdigest()[:8]}"
    return sid[:64]


@dataclass
class StreamInfo:
    id: str
    camera: str  # значение из правила: server:<имя>, camera.xxx или адрес
    label: str
    mode: str = VIDEO_AUTO
    spec: dict | None = None  # что отправлено в дополнение
    rules: list[str] = field(default_factory=list)
    offline_since: float | None = None  # когда поток камеры Home Assistant перестал работать
    refreshes: int = 0  # сколько раз подряд брали у камеры свежий адрес, а поток так и не заработал
    use_snapshots: bool = False  # «Авто»: видеопоток не открывается — перешли на снимки


class FaceEngineHub:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: FaceBridgeApi) -> None:
        self.hass = hass
        self.entry = entry
        self.api = api
        self.connected = False
        self.version: str | None = None
        self.device: str | None = None
        self.persons: dict[int, dict] = {}
        self.presence: dict[str, list[dict]] = {}
        self.stream_status: dict[str, dict] = {}
        self.settings: dict = {}
        # pid → {"appeared": начало текущего/последнего появления, "camera", "in_view", "left": когда ушёл}
        self.seen: dict[int, dict] = {}
        self.streams: dict[str, StreamInfo] = self._collect_streams()
        self._push_tasks: dict[str, asyncio.Task] = {}
        self._unresolved = False
        self._error_logged = False
        self.skip_reload = False  # настройки изменены самим хабом (зона) — перезагрузка интеграции не нужна

    # ---------- потоки, нужные правилам ----------

    def stream_label(self, sid: str) -> str:
        """Понятное имя камеры потока (имя камеры Home Assistant может появиться позже запуска)."""
        return self._label(self.streams[sid].camera)

    def _label(self, camera: str) -> str:
        if camera.startswith(SERVER_CAMERA_PREFIX):
            return camera[len(SERVER_CAMERA_PREFIX):]
        if camera.startswith("camera."):
            state = self.hass.states.get(camera)
            return (state and state.attributes.get("friendly_name")) or camera
        parsed = urlparse(camera)
        return f"{parsed.hostname}:{parsed.port}" if parsed.port else (parsed.hostname or mask_url(camera))

    def _collect_streams(self) -> dict[str, StreamInfo]:
        streams: dict[str, StreamInfo] = {}
        for sub_id, sub in self.entry.subentries.items():
            if sub.subentry_type != SUBENTRY_RULE:
                continue
            camera = sub.data[CONF_CAMERA]
            mode = sub.data.get(CONF_VIDEO_MODE, VIDEO_AUTO)
            sid = stream_id_for(camera)
            info = streams.setdefault(sid, StreamInfo(sid, camera, self._label(camera), mode))
            if _MODE_RANK.get(mode, 0) > _MODE_RANK.get(info.mode, 0):
                info.mode = mode
            info.rules.append(sub_id)
        return streams

    def zone(self, sid: str) -> list[float] | None:
        """Зона анализа камеры из настроек интеграции (доли кадра: лево, верх, право, низ)."""
        return self.entry.options.get(CONF_ZONES, {}).get(sid)

    async def _resolve(self, info: StreamInfo) -> dict | None:
        spec = await self._resolve_source(info)
        if spec is not None:
            spec["zone"] = self.zone(info.id)
        return spec

    async def _resolve_source(self, info: StreamInfo) -> dict | None:
        """Как дополнение будет получать видео. None — камера Home Assistant ещё не загрузилась."""
        cam = info.camera
        if cam.startswith(SERVER_CAMERA_PREFIX):
            return {"id": info.id, "kind": "server", "camera": cam[len(SERVER_CAMERA_PREFIX):]}
        if cam.lower().startswith(URL_SCHEMES):
            return {"id": info.id, "kind": "url", "url": cam}
        if info.mode != VIDEO_SNAPSHOTS and not info.use_snapshots:
            try:
                source = await async_get_stream_source(self.hass, cam)
            except HomeAssistantError:
                return None
            if source and str(source).lower().startswith(URL_SCHEMES):
                return {"id": info.id, "kind": "url", "url": str(source)}
            if info.mode == VIDEO_STREAM:
                _LOGGER.warning("У камеры %s нет видеопотока — использую снимки", cam)
        elif self.hass.states.get(cam) is None:
            return None
        return {"id": info.id, "kind": "push"}

    async def _sync_streams(self) -> None:
        specs, self._unresolved = [], False
        for info in self.streams.values():
            info.spec = await self._resolve(info)
            if info.spec is None:
                self._unresolved = True
            else:
                specs.append(info.spec)
        result = await self.api.set_streams(specs)
        for err in result.get("errors", []):
            _LOGGER.error("Дополнение не запустило поток: %s", err)
        self._update_push_tasks()

    def _update_push_tasks(self) -> None:
        wanted = {sid: info for sid, info in self.streams.items() if info.spec and info.spec["kind"] == "push"}
        for sid in list(self._push_tasks):
            if sid not in wanted:
                self._push_tasks.pop(sid).cancel()
        for sid, info in wanted.items():
            if sid not in self._push_tasks or self._push_tasks[sid].done():
                self._push_tasks[sid] = self.entry.async_create_background_task(
                    self.hass, self._push_loop(sid, info.camera), f"{DOMAIN} snapshots {sid}"
                )

    async def _push_loop(self, sid: str, entity_id: str) -> None:
        """Камеры без видеопотока: брать снимки через Home Assistant и отправлять в дополнение."""
        period = 1.0 / SNAPSHOT_FPS
        loop = asyncio.get_running_loop()
        while True:
            started = loop.time()
            if self.connected:
                try:
                    image = await async_get_image(self.hass, entity_id, timeout=10)
                    await self.api.push_frame(sid, image.content)
                except (HomeAssistantError, BridgeError) as err:
                    _LOGGER.debug("Снимок с %s не отправлен: %s", entity_id, err)
                    await asyncio.sleep(5)
                    continue
            await asyncio.sleep(max(0.05, period - (loop.time() - started)))

    # ---------- связь с дополнением ----------

    async def async_start(self) -> None:
        """Первое подключение (ошибка → интеграция повторит позже) и запуск фоновой связи."""
        info = await self.api.info()
        self.version, self.device = info.get("version"), info.get("device")
        self.settings = info.get("settings", {})
        self.persons = {p["id"]: p for p in await self.api.persons()}
        dr.async_get(self.hass).async_get_or_create(
            config_entry_id=self.entry.entry_id,
            identifiers={(DOMAIN, self.entry.entry_id)},
            name="Face Engine",
            manufacturer="Face Engine",
            model=f"Дополнение распознавания лиц ({self.device})",
            sw_version=self.version,
            configuration_url=self.api.base,
        )
        self.entry.async_create_background_task(self.hass, self._run(), f"{DOMAIN} websocket")

    async def _run(self) -> None:
        backoff = 1
        while True:
            try:
                await self._sync_streams()
                async with self.api.ws_connect() as ws:
                    backoff = 1
                    if self._error_logged:
                        _LOGGER.info("Связь с дополнением Face Engine восстановлена")
                        self._error_logged = False
                    retry = self.entry.async_create_background_task(
                        self.hass, self._maintain_streams(), f"{DOMAIN} maintain streams"
                    )
                    try:
                        async for msg in ws:
                            if msg.type == aiohttp.WSMsgType.TEXT:
                                self._handle(msg.json())
                            elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                                break
                    finally:
                        retry.cancel()
            except (BridgeError, aiohttp.ClientError, TimeoutError) as err:
                if not self._error_logged:
                    _LOGGER.warning("Нет связи с дополнением Face Engine (%s): %s — переподключаюсь", self.api.base, err)
                    self._error_logged = True
            if self.connected or self.presence:
                self.connected = False
                self.presence = {}
                self._update_seen()
                self._notify()
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)

    def _stale_streams(self, now: float) -> bool:
        """Видеопотоки камер Home Assistant, которые не работают дольше STREAM_REFRESH_AFTER секунд.

        Адрес потока у таких камер часто временный (токен у облачных и операторских камер), поэтому
        сначала берём у камеры свежий адрес. Не помогло REFRESH_ATTEMPTS раз — в режиме «Авто»
        переходим на снимки через Home Assistant (камера в Home Assistant работает, раз даёт снимки).
        """
        changed = False
        for sid, info in self.streams.items():
            is_ha_stream = info.camera.startswith("camera.") and info.spec and info.spec["kind"] == "url"
            if not is_ha_stream or self.stream_online(sid):
                info.offline_since = None
                if is_ha_stream:
                    info.refreshes = 0
                continue
            if info.offline_since is None:
                info.offline_since = now
                continue
            if now - info.offline_since < STREAM_REFRESH_AFTER:
                continue
            info.offline_since = None
            info.refreshes += 1
            if info.refreshes > REFRESH_ATTEMPTS and info.mode == VIDEO_AUTO:
                info.use_snapshots = True
                _LOGGER.warning("Видеопоток камеры %s не открывается — беру снимки через Home Assistant", info.camera)
            else:
                _LOGGER.info("Видеопоток камеры %s не работает — запрашиваю у камеры свежий адрес", info.camera)
            changed = True
        return changed

    async def _maintain_streams(self) -> None:
        """Раз в 30 с: подключить камеры, которые ещё не загрузились, и починить неработающие потоки."""
        loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(30)
            if not (self._stale_streams(loop.time()) or self._unresolved):
                continue
            try:
                await self._sync_streams()
            except BridgeError as err:
                _LOGGER.debug("Повторная настройка потоков не удалась: %s", err)

    def _handle(self, msg: dict) -> None:
        kind = msg.get("type")
        if kind == "hello":
            self.connected = True
            self.version, self.device = msg.get("version"), msg.get("device")
            self.persons = {p["id"]: p for p in msg.get("persons", [])}
            self.presence = msg.get("presence", {})
            self._update_seen()
            self.stream_status = msg.get("streams", {})
            self.settings = msg.get("settings", self.settings)
        elif kind == "presence":
            self.presence[msg["stream"]] = msg.get("present", [])
            self._update_seen()
        elif kind == "streams":
            self.stream_status = msg.get("streams", {})
        elif kind == "settings":
            self.settings = msg.get("settings", {})
        elif kind == "persons":
            self.persons = {p["id"]: p for p in msg.get("persons", [])}
        elif kind == "event":
            ev = msg["event"]
            info = self.streams.get(ev.get("camera"))
            self.hass.bus.async_fire(EVENT_FACE, {
                "type": ev.get("type"),
                "name": ev.get("name"),
                "person_id": ev.get("person_id"),
                "is_unknown": ev.get("is_unknown"),
                "similarity": ev.get("similarity"),
                "camera": info.camera if info else ev.get("camera"),
                "camera_name": info.label if info else ev.get("camera"),
                "night": bool(ev.get("night")),
            })
            return
        self._notify()

    def _update_seen(self) -> None:
        """Отметить появления знакомых людей. Пропал из кадра меньше чем на REAPPEAR_GAP секунд и вернулся —
        это то же появление (человек отвернулся или его заслонили)."""
        now = time.time()
        visible: dict[int, tuple[float, str]] = {}
        for sid, items in self.presence.items():
            for p in items:
                pid = p.get("person_id", -1)
                if pid < 0 or p.get("is_unknown"):
                    continue
                first = float(p.get("first_seen") or now)
                if pid not in visible or first < visible[pid][0]:
                    visible[pid] = (first, sid)
        for pid, (first, sid) in visible.items():
            label = self._label(self.streams[sid].camera) if sid in self.streams else sid
            rec = self.seen.get(pid)
            if rec is None or (not rec["in_view"] and now - (rec.get("left") or 0) > REAPPEAR_GAP):
                self.seen[pid] = {"appeared": first, "camera": label, "in_view": True, "left": None}
            else:
                rec.update(in_view=True, camera=label, left=None)
        for pid, rec in self.seen.items():
            if pid not in visible and rec["in_view"]:
                rec.update(in_view=False, left=now)

    async def async_set_zone(self, sid: str, zone: list[float] | None) -> None:
        """Сохранить зону анализа камеры и сразу отправить её в дополнение (без перезагрузки интеграции)."""
        zones = dict(self.entry.options.get(CONF_ZONES, {}))
        if zone:
            zones[sid] = [round(float(v), 4) for v in zone]
        else:
            zones.pop(sid, None)
        if self.hass.config_entries.async_update_entry(self.entry, options={**self.entry.options, CONF_ZONES: zones}):
            self.skip_reload = True
        await self._sync_streams()
        self._notify()

    def _notify(self) -> None:
        async_dispatcher_send(self.hass, signal_update(self.entry.entry_id))

    # ---------- устройства и сущности ----------

    def stream_device(self, sid: str) -> DeviceInfo:
        info = self.streams[sid]
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self.entry.entry_id}_{sid}")},
            name=f"Face Engine {info.label}",
            manufacturer="Face Engine",
            model="Камера",
        )

    def stream_online(self, sid: str) -> bool:
        return bool(self.stream_status.get(sid, {}).get("connected"))

    def cleanup_registry(self) -> None:
        """Удалить сущности и устройства потоков, которые больше не нужны ни одному правилу."""
        entry_id = self.entry.entry_id
        keep_entities = {f"{entry_id}_{sid}_{kind}" for sid in self.streams for kind in ("camera", "people")}
        keep_entities.add(f"{entry_id}_remember_unknowns")
        keep_entities |= {f"{entry_id}_persons", f"{entry_id}_motion_only", f"{entry_id}_delete_unknowns",
                         f"{entry_id}_merge_unknowns"}
        keep_entities |= {f"{entry_id}_seen_{pid}" for pid, p in self.persons.items() if not p.get("is_unknown")}
        keep_entities |= {f"{entry_id}_person_{pid}" for pid in self.persons}
        keep_entities |= {sub_id for sub_id, sub in self.entry.subentries.items() if sub.subentry_type == SUBENTRY_RULE}
        ent_reg = er.async_get(self.hass)
        for ent in er.async_entries_for_config_entry(ent_reg, entry_id):
            if ent.unique_id not in keep_entities:
                ent_reg.async_remove(ent.entity_id)
        keep_devices = {entry_id} | {f"{entry_id}_{sid}" for sid in self.streams}
        keep_devices |= {f"rule_{sub_id}" for sub_id in self.entry.subentries}
        dev_reg = dr.async_get(self.hass)
        for dev in dr.async_entries_for_config_entry(dev_reg, entry_id):
            ids = {i[1] for i in dev.identifiers if i[0] == DOMAIN}
            if ids and not ids & keep_devices:
                dev_reg.async_update_device(dev.id, remove_config_entry_id=entry_id)
