"""Сущности «на каждого человека»: появляются и удаляются вместе с людьми в базе."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, signal_update
from .hub import FaceEngineHub


def track_persons(
    hass: HomeAssistant,
    entry: ConfigEntry,
    hub: FaceEngineHub,
    platform: str,
    unique_id: Callable[[int], str],
    wanted: Callable[[dict], bool],
    create: Callable[[int], Entity],
    add: Callable[[Iterable[Entity]], None],
) -> None:
    added: set[int] = set()

    @callback
    def sync() -> None:
        current = {pid for pid, p in hub.persons.items() if wanted(p)}
        new = current - added
        if new:
            added.update(new)
            add(create(pid) for pid in sorted(new))
        gone = added - current if hub.connected else set()  # без связи список людей не обновляется
        if gone:
            ent_reg = er.async_get(hass)
            for pid in gone:
                added.discard(pid)
                entity_id = ent_reg.async_get_entity_id(platform, DOMAIN, unique_id(pid))
                if entity_id:
                    ent_reg.async_remove(entity_id)

    sync()
    entry.async_on_unload(async_dispatcher_connect(hass, signal_update(entry.entry_id), sync))
