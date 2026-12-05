"""Сенсор «Кто в кадре» для каждой камеры правил."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from homeassistant.components.sensor import RestoreSensor, SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FaceEngineConfigEntry
from .const import DOMAIN, signal_update
from .dynamic import track_persons
from .hub import FaceEngineHub


async def async_setup_entry(
    hass: HomeAssistant, entry: FaceEngineConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    hub = entry.runtime_data
    async_add_entities([*(PeopleSensor(hub, sid) for sid in hub.streams), PersonsSensor(hub)])
    track_persons(
        hass, entry, hub, "sensor",
        unique_id=lambda pid: f"{entry.entry_id}_seen_{pid}",
        wanted=lambda p: not p.get("is_unknown"),
        create=lambda pid: PersonSeenSensor(hub, pid),
        add=async_add_entities,
    )


class PeopleSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "people"
    _attr_should_poll = False
    _attr_icon = "mdi:face-recognition"

    def __init__(self, hub: FaceEngineHub, stream_id: str) -> None:
        self.hub = hub
        self._stream = stream_id
        self._attr_unique_id = f"{hub.entry.entry_id}_{stream_id}_people"
        self._attr_device_info = hub.stream_device(stream_id)

    async def async_added_to_hass(self) -> None:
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
    def _present(self) -> list[dict]:
        return sorted(self.hub.presence.get(self._stream, []), key=lambda p: p["first_seen"])

    @property
    def native_value(self) -> str:
        names = [p["name"] for p in self._present]
        nobody = "никого" if self.hass.config.language.startswith("ru") else "nobody"
        return ", ".join(names)[:255] if names else nobody

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "count": len(self._present),
            "people": [
                {"name": p["name"], "person_id": p["person_id"], "is_unknown": p["is_unknown"], "similarity": p["similarity"]}
                for p in self._present
            ],
            "camera_online": self.hub.stream_online(self._stream),
        }


MAX_LISTED = 100  # атрибуты сущности не должны быть большими — в списке не больше 100 человек


def _iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, UTC).isoformat() if ts else None


class PersonsSensor(SensorEntity):
    """Сколько знакомых людей в базе; в атрибутах — все люди и незнакомцы."""

    _attr_has_entity_name = True
    _attr_translation_key = "persons"
    _attr_should_poll = False
    _attr_icon = "mdi:account-group"
    _attr_native_unit_of_measurement = "чел."
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub: FaceEngineHub) -> None:
        self.hub = hub
        self._attr_unique_id = f"{hub.entry.entry_id}_persons"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, hub.entry.entry_id)})

    async def async_added_to_hass(self) -> None:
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
    def native_value(self) -> int:
        return sum(1 for p in self.hub.persons.values() if not p.get("is_unknown"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        people = sorted(self.hub.persons.values(), key=lambda p: (p.get("is_unknown"), -(p.get("last_seen") or 0)))
        return {
            "known": [p["name"] for p in people if not p.get("is_unknown")],
            "strangers": sum(1 for p in people if p.get("is_unknown")),
            "people": [
                {"id": p["id"], "name": p["name"], "is_unknown": p.get("is_unknown", False),
                 "photos": p.get("embeddings", 0), "last_seen": _iso(p.get("last_seen"))}
                for p in people[:MAX_LISTED]
            ],
        }


class PersonSeenSensor(RestoreSensor):
    """Когда человек последний раз появлялся в кадре. История состояний — история его появлений."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:account-clock"

    def __init__(self, hub: FaceEngineHub, person_id: int) -> None:
        self.hub = hub
        self.person_id = person_id
        self._attr_unique_id = f"{hub.entry.entry_id}_seen_{person_id}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, hub.entry.entry_id)})
        self._restored: dict[str, Any] = {}
        self._restored_value: datetime | None = None
        self._set_name()

    def _set_name(self) -> None:
        name = self.hub.persons.get(self.person_id, {}).get("name", str(self.person_id))
        ru = self.hub.hass.config.language.startswith("ru")
        self._attr_name = f"{name} — последнее появление" if ru else f"{name} — last seen"

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_sensor_data()
        state = await self.async_get_last_state()
        if last is not None and isinstance(last.native_value, datetime):
            self._restored_value = last.native_value
        if state is not None:
            self._restored = {k: state.attributes.get(k) for k in ("camera", "left")}
        self.async_on_remove(
            async_dispatcher_connect(self.hass, signal_update(self.hub.entry.entry_id), self._update)
        )

    @callback
    def _update(self) -> None:
        if self.person_id in self.hub.persons:
            self._set_name()
            self.async_write_ha_state()

    @property
    def _rec(self) -> dict | None:
        return self.hub.seen.get(self.person_id)

    @property
    def native_value(self) -> datetime | None:
        rec = self._rec
        if rec is None:
            return self._restored_value
        return datetime.fromtimestamp(rec["appeared"], UTC)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        rec = self._rec
        if rec is None:
            return {"in_view": False, **self._restored}
        return {"in_view": rec["in_view"], "camera": rec["camera"], "left": _iso(rec["left"])}
