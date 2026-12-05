"""Фото каждого человека из базы — сущность-картинка image.face_engine_<имя>.

Сущности появляются и исчезают сами: новый незнакомец — новая картинка, удалили человека —
картинка удаляется. Переименование меняет имя сущности (entity_id остаётся прежним).
"""

from __future__ import annotations

from datetime import UTC, datetime

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FaceEngineConfigEntry
from .api import BridgeError
from .const import DOMAIN, signal_update
from .hub import FaceEngineHub


async def async_setup_entry(
    hass: HomeAssistant, entry: FaceEngineConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    hub = entry.runtime_data
    added: set[int] = set()

    @callback
    def sync() -> None:
        current = set(hub.persons)
        new = current - added
        if new:
            added.update(new)
            async_add_entities(PersonImage(hass, hub, pid) for pid in sorted(new))
        gone = added - current if hub.connected else set()  # без связи список людей не обновляется — ничего не удалять
        if gone:
            ent_reg = er.async_get(hass)
            for pid in gone:
                added.discard(pid)
                entity_id = ent_reg.async_get_entity_id("image", DOMAIN, f"{entry.entry_id}_person_{pid}")
                if entity_id:
                    ent_reg.async_remove(entity_id)

    sync()
    entry.async_on_unload(async_dispatcher_connect(hass, signal_update(entry.entry_id), sync))


class PersonImage(ImageEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_content_type = "image/jpeg"

    def __init__(self, hass: HomeAssistant, hub: FaceEngineHub, person_id: int) -> None:
        super().__init__(hass)
        self.hub = hub
        self.person_id = person_id
        self._attr_unique_id = f"{hub.entry.entry_id}_person_{person_id}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, hub.entry.entry_id)})
        self._photo_ts: float | None = None
        self._refresh()

    @property
    def _person(self) -> dict:
        return self.hub.persons.get(self.person_id, {})

    def _refresh(self) -> None:
        person = self._person
        self._attr_name = person.get("name", str(self.person_id))
        self._attr_icon = "mdi:account-question" if person.get("is_unknown") else "mdi:account"
        ts = person.get("photo_ts")
        if ts != self._photo_ts:
            self._photo_ts = ts
            self._attr_image_last_updated = datetime.fromtimestamp(ts, UTC) if ts else None
            self._cached_image = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, signal_update(self.hub.entry.entry_id), self._update)
        )

    @callback
    def _update(self) -> None:
        if self.person_id in self.hub.persons:
            self._refresh()
            self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self.hub.connected and self.person_id in self.hub.persons and self._photo_ts is not None

    @property
    def extra_state_attributes(self) -> dict:
        person = self._person
        return {"person_id": self.person_id, "is_unknown": person.get("is_unknown", False),
                "photos": person.get("embeddings", 0)}

    async def async_image(self) -> bytes | None:
        try:
            return await self.hub.api.person_photo(self.person_id)
        except BridgeError:
            return None
