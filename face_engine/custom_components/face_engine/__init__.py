"""Face Engine — распознавание лиц через дополнение Face Engine.

Запись интеграции = подключение к дополнению. Правила (подзаписи) = «камера + люди» → бинарный сенсор.
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_TOKEN, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady, HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import BridgeAuthError, BridgeError, FaceBridgeApi
from .const import DOMAIN
from .panel import async_register_panel
from .views import register_views
from .hub import FaceEngineHub, stream_id_for

try:  # Home Assistant 2026.x: схемы на probatio
    import probatio as vol
except ImportError:  # pragma: no cover
    import voluptuous as vol

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.CAMERA, Platform.IMAGE, Platform.SENSOR, Platform.SWITCH]

type FaceEngineConfigEntry = ConfigEntry[FaceEngineHub]


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
SERVICE_ANALYZE = "analyze"
ANALYZE_SCHEMA = vol.Schema({
    vol.Required("camera"): cv.string,
    vol.Optional("duration", default=30): vol.All(vol.Coerce(float), vol.Range(min=1, max=600)),
})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def analyze(call: ServiceCall) -> None:
        """Анализировать каждый кадр камеры duration секунд, даже без движения (например, по звонку)."""
        sid = stream_id_for(call.data["camera"])
        hubs = [e.runtime_data for e in hass.config_entries.async_loaded_entries(DOMAIN)]
        targets = [hub for hub in hubs if sid in hub.streams]
        if not targets:
            raise ServiceValidationError(
                f"Камера {call.data['camera']} не используется ни в одном правиле Face Engine"
            )
        for hub in targets:
            try:
                await hub.api.wake(sid, call.data["duration"])
            except BridgeError as err:
                raise HomeAssistantError(f"Дополнение Face Engine не ответило: {err}") from err

    hass.services.async_register(DOMAIN, SERVICE_ANALYZE, analyze, schema=ANALYZE_SCHEMA)
    register_views(hass)
    integration = await async_get_integration(hass, DOMAIN)
    await async_register_panel(hass, str(integration.version))
    return True


def _api(hass: HomeAssistant, entry: ConfigEntry) -> FaceBridgeApi:
    return FaceBridgeApi(async_get_clientsession(hass), entry.data[CONF_HOST], entry.data[CONF_PORT], entry.data[CONF_TOKEN])


async def async_setup_entry(hass: HomeAssistant, entry: FaceEngineConfigEntry) -> bool:
    hub = FaceEngineHub(hass, entry, _api(hass, entry))
    try:
        await hub.async_start()
    except BridgeAuthError as err:
        raise ConfigEntryError("Дополнение отклонило токен — исправьте его в настройках интеграции") from err
    except BridgeError as err:
        raise ConfigEntryNotReady(f"Дополнение Face Engine ({hub.api.base}) недоступно: {err}") from err
    entry.runtime_data = hub
    hub.cleanup_registry()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Добавление, изменение и удаление правил меняет запись — перезагружаемся.
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: FaceEngineConfigEntry) -> None:
    hub = getattr(entry, "runtime_data", None)
    if hub is not None and hub.skip_reload:  # поменялась только зона — хаб уже отправил её в дополнение
        hub.skip_reload = False
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: FaceEngineConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: FaceEngineConfigEntry) -> None:
    """Интеграцию удалили — попросить дополнение остановить камеры."""
    try:
        await _api(hass, entry).set_streams([])
    except BridgeError:
        _LOGGER.debug("Дополнение недоступно — потоки остановятся при его перезапуске")
