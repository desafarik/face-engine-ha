"""Кнопка «Удалить всех незнакомцев» — очистить базу от unknown_N разом (знакомые люди не затрагиваются)."""

from __future__ import annotations

import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FaceEngineConfigEntry
from .api import BridgeError
from .const import DOMAIN
from .hub import FaceEngineHub

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: FaceEngineConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([DeleteUnknownsButton(entry.runtime_data)])


class DeleteUnknownsButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "delete_unknowns"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:account-multiple-remove"

    def __init__(self, hub: FaceEngineHub) -> None:
        self.hub = hub
        self._attr_unique_id = f"{hub.entry.entry_id}_delete_unknowns"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, hub.entry.entry_id)})

    @property
    def available(self) -> bool:
        return self.hub.connected

    async def async_press(self) -> None:
        try:
            count = await self.hub.api.delete_unknowns()
        except BridgeError as err:
            raise HomeAssistantError(f"Дополнение Face Engine не ответило: {err}") from err
        _LOGGER.info("Удалено незнакомцев: %d", count)
