"""Картинки для окон настройки: фото людей (переименование, удаление) и кадр с сеткой (выбор зоны).

Браузер не может передать токен в <img>, поэтому ссылки подписываются (authSig) и живут несколько минут.
"""

from __future__ import annotations

import re
import time
from datetime import timedelta

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant

from .api import BridgeError
from .const import DOMAIN

LINK_LIFETIME = timedelta(minutes=15)


def _hub(hass: HomeAssistant, entry_id: str):
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN or not hasattr(entry, "runtime_data"):
        raise web.HTTPNotFound
    return entry.runtime_data


def _jpeg(body: bytes) -> web.Response:
    return web.Response(body=body, content_type="image/jpeg", headers={"Cache-Control": "no-store"})


class PersonPhotoView(HomeAssistantView):
    url = "/api/face_engine/{entry_id}/photo/{pid}"
    name = "api:face_engine:photo"
    requires_auth = True

    async def get(self, request: web.Request, entry_id: str, pid: str) -> web.Response:
        hub = _hub(request.app["hass"], entry_id)
        try:
            return _jpeg(await hub.api.person_photo(int(pid)))
        except (BridgeError, ValueError):
            raise web.HTTPNotFound from None


class AnglePhotoView(HomeAssistantView):
    url = "/api/face_engine/{entry_id}/angle/{aid}"
    name = "api:face_engine:angle"
    requires_auth = True

    async def get(self, request: web.Request, entry_id: str, aid: str) -> web.Response:
        hub = _hub(request.app["hass"], entry_id)
        try:
            return _jpeg(await hub.api.angle_photo(int(aid)))
        except (BridgeError, ValueError):
            raise web.HTTPNotFound from None


class VisitPhotoView(HomeAssistantView):
    url = "/api/face_engine/{entry_id}/visit/{uid}"
    name = "api:face_engine:visit"
    requires_auth = True

    async def get(self, request: web.Request, entry_id: str, uid: str) -> web.Response:
        hub = _hub(request.app["hass"], entry_id)
        if not re.fullmatch(r"[0-9a-f]{16}", uid):
            raise web.HTTPNotFound
        try:
            return _jpeg(await hub.api.visit_photo(uid))
        except BridgeError:
            raise web.HTTPNotFound from None


class PersonsSheetView(HomeAssistantView):
    url = "/api/face_engine/{entry_id}/people"
    name = "api:face_engine:people"
    requires_auth = True

    async def get(self, request: web.Request, entry_id: str) -> web.Response:
        hub = _hub(request.app["hass"], entry_id)
        try:
            return _jpeg(await hub.api.persons_sheet())
        except BridgeError:
            raise web.HTTPNotFound from None


class ZonePreviewView(HomeAssistantView):
    url = "/api/face_engine/{entry_id}/zone/{stream_id}"
    name = "api:face_engine:zone"
    requires_auth = True

    async def get(self, request: web.Request, entry_id: str, stream_id: str) -> web.Response:
        hub = _hub(request.app["hass"], entry_id)
        try:
            return _jpeg(await hub.api.zone_preview(stream_id, request.query.get("zone")))
        except BridgeError:
            raise web.HTTPNotFound from None


def register_views(hass: HomeAssistant) -> None:
    hass.http.register_view(PersonPhotoView)
    hass.http.register_view(AnglePhotoView)
    hass.http.register_view(VisitPhotoView)
    hass.http.register_view(PersonsSheetView)
    hass.http.register_view(ZonePreviewView)


def photo_link(hass: HomeAssistant, entry_id: str, pid: int) -> str:
    return async_sign_path(hass, f"/api/face_engine/{entry_id}/photo/{pid}?t={int(time.time())}", LINK_LIFETIME)


def sheet_link(hass: HomeAssistant, entry_id: str) -> str:
    return async_sign_path(hass, f"/api/face_engine/{entry_id}/people?t={int(time.time())}", LINK_LIFETIME)


def zone_link(hass: HomeAssistant, entry_id: str, stream_id: str, zone: list[float] | None) -> str:
    query = f"t={int(time.time())}"
    if zone:
        query += "&zone=" + ",".join(f"{v:g}" for v in zone)
    return async_sign_path(hass, f"/api/face_engine/{entry_id}/zone/{stream_id}?{query}", LINK_LIFETIME)
