"""Переключатели дополнения (состояние хранится в дополнении и переживает перезапуск).

«Запоминать незнакомцев» — новые лица сохраняются как unknown_N (их можно найти и переименовать).
«Анализ только при движении» — нейросети запускаются, только когда в кадре что-то меняется, есть лицо
или камеру «разбудили» действием face_engine.analyze (например, по звонку в домофон).
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FaceEngineConfigEntry
from .api import BridgeError
from .const import DOMAIN, signal_update
from .hub import FaceEngineHub

SWITCHES = {
    "remember_unknowns": ("mdi:account-question", "mdi:account-cancel"),
    "motion_only": ("mdi:motion-sensor", "mdi:motion-sensor-off"),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: FaceEngineConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities(SettingSwitch(entry.runtime_data, key) for key in SWITCHES)


class SettingSwitch(SwitchEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, hub: FaceEngineHub, key: str) -> None:
        self.hub = hub
        self.key = key
        self._attr_translation_key = key
        self._attr_unique_id = f"{hub.entry.entry_id}_{key}"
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
        return self.hub.connected and self.key in self.hub.settings

    @property
    def is_on(self) -> bool | None:
        value = self.hub.settings.get(self.key)
        return None if value is None else bool(value)

    @property
    def icon(self) -> str:
        on, off = SWITCHES[self.key]
        return on if self.is_on else off

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.key == "remember_unknowns":
            return {"strangers_in_base": sum(1 for p in self.hub.persons.values() if p.get("is_unknown"))}
        return None

    async def _set(self, value: bool) -> None:
        try:
            self.hub.settings = await self.hub.api.set_settings(**{self.key: value})
        except BridgeError as err:
            raise HomeAssistantError(f"Дополнение Face Engine не ответило: {err}") from err
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)
