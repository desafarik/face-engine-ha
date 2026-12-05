"""Камера с разметкой: видео из дополнения с рамками и именами (по одной на каждую камеру правил)."""

from __future__ import annotations

from aiohttp import web

from homeassistant.components.camera import Camera
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_aiohttp_proxy_web
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FaceEngineConfigEntry
from .api import BridgeError
from .const import signal_update
from .hub import FaceEngineHub


async def async_setup_entry(
    hass: HomeAssistant, entry: FaceEngineConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    hub = entry.runtime_data
    async_add_entities(RecognitionCamera(hub, sid) for sid in hub.streams)


class RecognitionCamera(Camera):
    _attr_has_entity_name = True
    _attr_translation_key = "recognition"
    _attr_should_poll = False

    def __init__(self, hub: FaceEngineHub, stream_id: str) -> None:
        super().__init__()
        self.hub = hub
        self._stream = stream_id
        self._attr_unique_id = f"{hub.entry.entry_id}_{stream_id}_camera"
        self._attr_device_info = hub.stream_device(stream_id)
        self._attr_is_streaming = True

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, signal_update(self.hub.entry.entry_id), self._update)
        )

    @callback
    def _update(self) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self.hub.connected

    @property
    def extra_state_attributes(self) -> dict:
        status = self.hub.stream_status.get(self._stream, {})
        return {
            "night": bool(status.get("night")),  # картинка чёрно-белая — камера на ИК-подсветке
            "analysis_zone": self.hub.zone(self._stream),
        }

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        try:
            return await self.hub.api.snapshot(self._stream)
        except BridgeError:
            return None

    async def handle_async_mjpeg_stream(self, request: web.Request) -> web.StreamResponse | None:
        return await async_aiohttp_proxy_web(self.hass, request, self.hub.api.open_mjpeg(self._stream))
