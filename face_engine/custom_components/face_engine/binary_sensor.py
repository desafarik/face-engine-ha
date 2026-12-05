"""Бинарный сенсор правила: включён, пока на выбранной камере виден кто-то из выбранных людей."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from . import FaceEngineConfigEntry
from .const import ANY_KNOWN, ANY_UNKNOWN, CONF_CAMERA, CONF_DELAY_OFF, CONF_PERSONS, DEFAULT_DELAY_OFF, DOMAIN, SUBENTRY_RULE, signal_update
from .hub import FaceEngineHub, stream_id_for


async def async_setup_entry(
    hass: HomeAssistant, entry: FaceEngineConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    hub = entry.runtime_data
    for sub_id, sub in entry.subentries.items():
        if sub.subentry_type == SUBENTRY_RULE:
            async_add_entities([RuleBinarySensor(hub, sub)], config_subentry_id=sub_id)


class RuleBinarySensor(BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False
    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY

    def __init__(self, hub: FaceEngineHub, subentry: ConfigSubentry) -> None:
        self.hub = hub
        self._stream = stream_id_for(subentry.data[CONF_CAMERA])
        self._selected: list[str] = list(subentry.data[CONF_PERSONS])
        self._delay_off = int(subentry.data.get(CONF_DELAY_OFF, DEFAULT_DELAY_OFF))
        self._attr_unique_id = subentry.subentry_id
        self._attr_is_on = False
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"rule_{subentry.subentry_id}")},
            name=subentry.title,
            manufacturer="Face Engine",
            model="Правило распознавания",
        )
        self._matched: list[dict] = []
        self._last_seen: datetime | None = None
        self._cancel_off = None

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, signal_update(self.hub.entry.entry_id), self._update)
        )
        self.async_on_remove(self._cancel_timer)
        self._update()

    @property
    def available(self) -> bool:
        return self.hub.connected

    def _matches(self, person: dict) -> bool:
        for sel in self._selected:
            if sel == ANY_KNOWN and not person["is_unknown"]:
                return True
            if sel == ANY_UNKNOWN and person["is_unknown"]:
                return True
            if sel.isdigit() and int(sel) == person["person_id"]:
                return True
        return False

    @callback
    def _cancel_timer(self) -> None:
        if self._cancel_off is not None:
            self._cancel_off()
            self._cancel_off = None

    @callback
    def _update(self) -> None:
        matched = [p for p in self.hub.presence.get(self._stream, []) if self._matches(p)]
        if matched:
            self._cancel_timer()
            self._matched = matched
            self._last_seen = dt_util.utcnow()
            self._attr_is_on = True
        elif self._attr_is_on and self._cancel_off is None:
            self._matched = []
            if self._delay_off <= 0 or not self.hub.connected:
                self._attr_is_on = False
            else:
                self._cancel_off = async_call_later(self.hass, self._delay_off, self._turn_off)
        self.async_write_ha_state()

    @callback
    def _turn_off(self, _now) -> None:
        self._cancel_off = None
        self._attr_is_on = False
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        info = self.hub.streams.get(self._stream)
        names, missing = [], []
        for sel in self._selected:
            if sel in (ANY_KNOWN, ANY_UNKNOWN):
                names.append(sel)
            elif sel.isdigit() and int(sel) in self.hub.persons:
                names.append(self.hub.persons[int(sel)]["name"])
            else:
                missing.append(sel)
        attrs: dict[str, Any] = {
            "camera": info.label if info else self._stream,
            "camera_online": self.hub.stream_online(self._stream),
            "persons": names,
            "detected": [p["name"] for p in self._matched],
            "similarity": max((p["similarity"] for p in self._matched), default=None),
            "last_seen": self._last_seen.isoformat() if self._last_seen else None,
            "delay_off": self._delay_off,
        }
        if missing:
            attrs["missing_persons"] = missing  # человек удалён из базы или объединён с другим
        return attrs
