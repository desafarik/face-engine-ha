"""Настройка: подключение к дополнению, правила «камера + люди → бинарный сенсор», управление людьми."""

from __future__ import annotations

import re
from typing import Any

try:  # Home Assistant 2026+ использует probatio, более ранние — voluptuous (API совпадает)
    import probatio as vol
except ImportError:  # pragma: no cover
    import voluptuous as vol

from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.helpers.service_info.hassio import HassioServiceInfo
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT, CONF_TOKEN
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    FileSelector,
    FileSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import BridgeAuthError, BridgeError, FaceBridgeApi
from .const import (
    ANY_KNOWN,
    ANY_UNKNOWN,
    CONF_CAMERA,
    CONF_DELAY_OFF,
    CONF_PERSONS,
    CONF_VIDEO_MODE,
    DEFAULT_DELAY_OFF,
    DEFAULT_PORT,
    DOMAIN,
    SERVER_CAMERA_PREFIX,
    SUBENTRY_RULE,
    URL_SCHEMES,
    VIDEO_AUTO,
    VIDEO_SNAPSHOTS,
    VIDEO_STREAM,
)
from .hub import capture_frames, mask_url
from .views import photo_link, sheet_link, zone_link


def _natural_key(name: str) -> list:
    """unknown_2 раньше unknown_10: числа в имени сравниваются как числа."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


def _person_order(p: dict) -> tuple:
    """Тот же порядок, что на общей картинке с фото: знакомые по алфавиту, потом незнакомцы по номеру."""
    return bool(p["is_unknown"]), _natural_key(p["name"])


def _percent() -> NumberSelector:
    return NumberSelector(NumberSelectorConfig(
        min=0, max=100, step=5, mode=NumberSelectorMode.SLIDER, unit_of_measurement="%",
    ))

_TEXTS = {
    "ru": {
        ANY_KNOWN: "★ Любой известный человек",
        ANY_UNKNOWN: "★ Любой незнакомец",
        "unknown": "незнакомец",
        "server": "камера дополнения",
    },
    "en": {
        ANY_KNOWN: "★ Any known person",
        ANY_UNKNOWN: "★ Any stranger",
        "unknown": "stranger",
        "server": "add-on camera",
    },
}

CONNECTION_SCHEMA = vol.Schema({
    vol.Required(CONF_HOST): TextSelector(),
    vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(
        NumberSelector(NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)), vol.Coerce(int)
    ),
    vol.Required(CONF_TOKEN): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
})


async def _check_connection(hass, data: dict) -> tuple[dict, dict | None]:
    api = FaceBridgeApi(async_get_clientsession(hass), data[CONF_HOST], data[CONF_PORT], data[CONF_TOKEN])
    try:
        return {}, await api.info()
    except BridgeAuthError:
        return {"base": "invalid_auth"}, None
    except BridgeError:
        return {"base": "cannot_connect"}, None


class FaceEngineConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    _discovered: dict[str, Any] | None = None

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_RULE: RuleSubentryFlow}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PeopleOptionsFlow()

    async def async_step_hassio(self, discovery_info: HassioServiceInfo) -> ConfigFlowResult:
        """Дополнение Face Engine запустилось и сообщило свой адрес и токен."""
        cfg = discovery_info.config
        data = {CONF_HOST: cfg["host"], CONF_PORT: int(cfg.get("port", DEFAULT_PORT)), CONF_TOKEN: cfg["token"]}
        await self.async_set_unique_id(discovery_info.uuid)
        self._abort_if_unique_id_configured(updates=data)
        self._discovered = data
        self.context["title_placeholders"] = {"name": discovery_info.name}
        return await self.async_step_hassio_confirm()

    async def async_step_hassio_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._discovered is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            errors, _info = await _check_connection(self.hass, self._discovered)
            if not errors:
                return self.async_create_entry(title="Face Engine", data=self._discovered)
        return self.async_show_form(step_id="hassio_confirm", errors=errors)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_HOST] = user_input[CONF_HOST].strip()
            self._async_abort_entries_match({CONF_HOST: user_input[CONF_HOST], CONF_PORT: user_input[CONF_PORT]})
            errors, _info = await _check_connection(self.hass, user_input)
            if not errors:
                return self.async_create_entry(title=f"Face Engine ({user_input[CONF_HOST]})", data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(CONNECTION_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_HOST] = user_input[CONF_HOST].strip()
            errors, _info = await _check_connection(self.hass, user_input)
            if not errors:
                return self.async_update_and_abort(
                    entry, title=f"Face Engine ({user_input[CONF_HOST]})", data_updates=user_input
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(CONNECTION_SCHEMA, user_input or dict(entry.data)),
            errors=errors,
        )


class RuleSubentryFlow(ConfigSubentryFlow):
    """Правило: на какой камере и каких людей ждать. Результат — бинарный сенсор."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._rule_form("user", user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._rule_form("reconfigure", user_input)

    def _t(self, key: str) -> str:
        lang = "ru" if self.hass.config.language.startswith("ru") else "en"
        return _TEXTS[lang][key]

    def _camera_options(self, server_cameras: list[dict], current: str | None) -> list[SelectOptionDict]:
        options = [
            SelectOptionDict(value=f"{SERVER_CAMERA_PREFIX}{c['name']}", label=f"{c['name']} — {self._t('server')}")
            for c in server_cameras
        ]
        ent_reg = er.async_get(self.hass)
        ha_cams = []
        for state in self.hass.states.async_all("camera"):
            ent = ent_reg.async_get(state.entity_id)
            if ent is not None and ent.platform == DOMAIN:  # собственные камеры с разметкой не предлагаем
                continue
            name = state.attributes.get("friendly_name") or state.entity_id
            ha_cams.append(SelectOptionDict(value=state.entity_id, label=f"{name} ({state.entity_id})"))
        options += sorted(ha_cams, key=lambda o: o["label"].lower())
        if current and all(o["value"] != current for o in options):
            options.append(SelectOptionDict(value=current, label=mask_url(current)))
        return options

    def _person_options(self, persons: list[dict]) -> list[SelectOptionDict]:
        options = [
            SelectOptionDict(value=ANY_KNOWN, label=self._t(ANY_KNOWN)),
            SelectOptionDict(value=ANY_UNKNOWN, label=self._t(ANY_UNKNOWN)),
        ]
        for p in sorted(persons, key=lambda p: (p["is_unknown"], p["name"].lower())):
            label = f"{p['name']} ({self._t('unknown')})" if p["is_unknown"] else p["name"]
            options.append(SelectOptionDict(value=str(p["id"]), label=label))
        return options

    async def _rule_form(self, step_id: str, user_input: dict[str, Any] | None) -> SubentryFlowResult:
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")
        hub = entry.runtime_data
        try:
            server_cameras = await hub.api.cameras()
            persons = await hub.api.persons()
        except BridgeError:
            return self.async_abort(reason="cannot_connect")

        subentry = self._get_reconfigure_subentry() if step_id == "reconfigure" else None
        current = dict(subentry.data) if subentry else {}
        camera_options = self._camera_options(server_cameras, (user_input or current).get(CONF_CAMERA))
        person_options = self._person_options(persons)

        errors: dict[str, str] = {}
        if user_input is not None:
            camera = str(user_input.get(CONF_CAMERA, "")).strip()
            if camera not in {o["value"] for o in camera_options} and not camera.lower().startswith(URL_SCHEMES):
                errors[CONF_CAMERA] = "invalid_camera"
            if not user_input.get(CONF_PERSONS):
                errors[CONF_PERSONS] = "no_persons"
            if not errors:
                data = {
                    CONF_CAMERA: camera,
                    CONF_PERSONS: list(user_input[CONF_PERSONS]),
                    CONF_DELAY_OFF: int(user_input.get(CONF_DELAY_OFF, DEFAULT_DELAY_OFF)),
                    CONF_VIDEO_MODE: user_input.get(CONF_VIDEO_MODE, VIDEO_AUTO),
                }
                title = str(user_input.get(CONF_NAME) or "").strip() or self._auto_title(
                    data, camera_options, person_options
                )
                if subentry is None:
                    return self.async_create_entry(title=title, data=data)
                return self.async_update_and_abort(entry, subentry, title=title, data=data)

        schema = vol.Schema({
            vol.Optional(CONF_NAME): TextSelector(),
            vol.Required(CONF_CAMERA): SelectSelector(SelectSelectorConfig(
                options=camera_options, custom_value=True, mode=SelectSelectorMode.DROPDOWN,
            )),
            vol.Required(CONF_PERSONS): SelectSelector(SelectSelectorConfig(
                options=person_options, multiple=True, mode=SelectSelectorMode.DROPDOWN,
            )),
            vol.Required(CONF_DELAY_OFF, default=DEFAULT_DELAY_OFF): NumberSelector(NumberSelectorConfig(
                min=0, max=3600, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="s",
            )),
            vol.Required(CONF_VIDEO_MODE, default=VIDEO_AUTO): SelectSelector(SelectSelectorConfig(
                options=[VIDEO_AUTO, VIDEO_STREAM, VIDEO_SNAPSHOTS], translation_key="video_mode",
                mode=SelectSelectorMode.LIST,
            )),
        })
        suggested = user_input or ({**current, CONF_NAME: subentry.title} if subentry else {})
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
            description_placeholders={"device": hub.device or "?", "persons": str(len(persons))},
        )

    @staticmethod
    def _auto_title(data: dict, camera_options: list, person_options: list) -> str:
        labels = {o["value"]: o["label"] for o in person_options}
        who = ", ".join(labels.get(p, p).lstrip("★ ") for p in data[CONF_PERSONS])
        cam = next((o["label"] for o in camera_options if o["value"] == data[CONF_CAMERA]), mask_url(data[CONF_CAMERA]))
        return f"{who} — {cam.split(' (')[0].split(' — ')[0]}"


PHOTO_FIELDS = [f"photo_{i}" for i in range(1, 6)]


class PeopleOptionsFlow(OptionsFlow):
    """«Настроить» на странице интеграции: добавить, переименовать или удалить человека."""

    def __init__(self) -> None:
        self._message = ""
        self._person: dict | None = None  # кого переименовываем
        self._stream: str | None = None   # камера, для которой настраивается зона
        self._zone: list[float] | None = None  # зона, показанная на предпросмотре

    def _hub(self):
        if self.config_entry.state is not ConfigEntryState.LOADED:
            return None
        return self.config_entry.runtime_data

    def _done(self, reason: str, **placeholders: str) -> ConfigFlowResult:
        return self.async_abort(reason=reason, description_placeholders=placeholders)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._hub() is None:
            return self._done("not_loaded")
        return self.async_show_menu(step_id="init", menu_options=["add_photos", "add_camera", "rename", "delete", "zone"])

    def _sheet(self) -> str:
        return f"![]({sheet_link(self.hass, self.config_entry.entry_id)})"

    def _photo(self, person: dict) -> str:
        if not person.get("photo_ts"):
            return "_(фото нет)_"
        return f"![{person['name']}]({photo_link(self.hass, self.config_entry.entry_id, person['id'])})"

    async def _persons(self) -> list[dict] | None:
        try:
            return await self._hub().api.persons()
        except BridgeError:
            return None

    def _person_selector(self, persons: list[dict]) -> SelectSelector:
        unknown = "незнакомец" if self.hass.config.language.startswith("ru") else "stranger"
        return SelectSelector(SelectSelectorConfig(
            options=[
                SelectOptionDict(value=str(p["id"]), label=f"{p['name']} ({unknown})" if p["is_unknown"] else p["name"])
                for p in sorted(persons, key=_person_order)
            ],
            mode=SelectSelectorMode.DROPDOWN,
        ))

    async def _enroll(self, name: str, images: list[bytes]) -> tuple[ConfigFlowResult | None, dict, dict]:
        try:
            result = await self._hub().api.add_person(name, images)
        except BridgeError as err:
            return None, {"base": "enroll_failed"}, {"error": str(err).split(": ", 1)[-1]}
        skipped = "; ".join(result.get("skipped", [])) or "—"
        merged = result.get("merged_from")
        return self._done(
            "person_saved", name=result["person"]["name"], added=str(result["added"]), skipped=skipped,
            merged=f" ({merged} → {result['person']['name']})" if merged else "",
        ), {}, {}

    async def async_step_add_photos(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors, placeholders = {}, {"error": ""}
        if user_input is not None:
            images = []
            for field in PHOTO_FIELDS:
                if file_id := user_input.get(field):
                    def _read(fid=file_id) -> bytes:
                        with process_uploaded_file(self.hass, fid) as path:
                            return path.read_bytes()
                    images.append(await self.hass.async_add_executor_job(_read))
            if not images:
                errors["base"] = "no_photos"
            else:
                done, errors, placeholders = await self._enroll(user_input[CONF_NAME], images)
                if done:
                    return done
        schema = {vol.Required(CONF_NAME): TextSelector()}
        for field in PHOTO_FIELDS:
            schema[vol.Optional(field)] = FileSelector(FileSelectorConfig(accept="image/*"))
        return self.async_show_form(
            step_id="add_photos",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(schema), {CONF_NAME: user_input[CONF_NAME]} if user_input else {}
            ),
            errors=errors, description_placeholders=placeholders,
        )

    async def async_step_add_camera(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors, placeholders = {}, {"error": ""}
        if user_input is not None:
            images = await capture_frames(self.hass, user_input[CONF_CAMERA], float(user_input["seconds"]))
            if not images:
                errors["base"] = "camera_failed"
            else:
                done, errors, placeholders = await self._enroll(user_input[CONF_NAME], images)
                if done:
                    return done
        schema = vol.Schema({
            vol.Required(CONF_NAME): TextSelector(),
            vol.Required(CONF_CAMERA): EntitySelector(EntitySelectorConfig(domain="camera")),
            vol.Required("seconds", default=8): NumberSelector(NumberSelectorConfig(
                min=3, max=30, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="s",
            )),
        })
        return self.async_show_form(
            step_id="add_camera",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors, description_placeholders=placeholders,
        )

    async def async_step_rename(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Шаг 1: кого переименовать. Шаг 2 (rename_name) показывает его лицо и спрашивает новое имя."""
        persons = await self._persons()
        if persons is None:
            return self._done("cannot_connect")
        if not persons:
            return self._done("no_people")
        if user_input is not None:
            pid = int(user_input["person"])
            self._person = next((p for p in persons if p["id"] == pid), {"id": pid, "name": str(pid)})
            return await self.async_step_rename_name()
        schema = vol.Schema({vol.Required("person"): self._person_selector(persons)})
        return self.async_show_form(step_id="rename", data_schema=schema,
                                    description_placeholders={"sheet": self._sheet()})

    async def async_step_rename_name(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        person = self._person
        errors, error = {}, ""
        if user_input is not None:
            try:
                result = await self._hub().api.rename_person(person["id"], user_input[CONF_NAME])
                return self._done("person_renamed", name=result["name"])
            except BridgeError as err:
                errors, error = {"base": "rename_failed"}, str(err).split(": ", 1)[-1]
        photo = self._photo(person)
        return self.async_show_form(
            step_id="rename_name",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_NAME): TextSelector()}), user_input or {}
            ),
            errors=errors,
            description_placeholders={"person": person["name"], "photo": photo, "error": error},
        )

    # ---------- зона анализа ----------

    def _streams(self) -> dict[str, str]:
        hub = self._hub()
        return {sid: hub.stream_label(sid) for sid in hub.streams}

    async def async_step_zone(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Выбрать камеру (если их несколько), потом — зону на её кадре."""
        streams = self._streams()
        if not streams:
            return self._done("no_cameras")
        if user_input is not None or len(streams) == 1:
            self._stream = user_input["stream"] if user_input else next(iter(streams))
            self._zone = self._hub().zone(self._stream)
            return await self.async_step_zone_edit()
        schema = vol.Schema({vol.Required("stream"): SelectSelector(SelectSelectorConfig(
            options=[SelectOptionDict(value=sid, label=label) for sid, label in streams.items()],
            mode=SelectSelectorMode.LIST,
        ))})
        return self.async_show_form(step_id="zone", data_schema=schema)

    async def async_step_zone_edit(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        hub, sid = self._hub(), self._stream
        errors = {}
        action = "preview"
        if user_input is not None:
            action = user_input["action"]
            if action == "reset":
                return await self._save_zone(None)
            left, top, right, bottom = (float(user_input[k]) for k in ("left", "top", "right", "bottom"))
            if right - left < 5 or bottom - top < 5:
                errors["base"] = "zone_too_small"
            else:
                self._zone = [round(left / 100, 2), round(top / 100, 2), round(right / 100, 2), round(bottom / 100, 2)]
                if self._zone == [0, 0, 1, 1]:
                    self._zone = None
                if action == "save":
                    return await self._save_zone(self._zone)
            action = "save"  # после предпросмотра по умолчанию предлагаем сохранить
        zone = self._zone or [0, 0, 1, 1]
        schema = vol.Schema({
            vol.Required("left"): _percent(),
            vol.Required("top"): _percent(),
            vol.Required("right"): _percent(),
            vol.Required("bottom"): _percent(),
            vol.Required("action"): SelectSelector(SelectSelectorConfig(
                options=["preview", "save", "reset"], translation_key="zone_action", mode=SelectSelectorMode.LIST,
            )),
        })
        values = {"left": zone[0] * 100, "top": zone[1] * 100, "right": zone[2] * 100, "bottom": zone[3] * 100,
                  "action": action}
        stream = hub.stream_status.get(sid, {})
        return self.async_show_form(
            step_id="zone_edit",
            data_schema=self.add_suggested_values_to_schema(schema, values),
            errors=errors,
            description_placeholders={
                "camera": self._streams().get(sid, sid),
                "image": f"![кадр]({zone_link(self.hass, self.config_entry.entry_id, sid, self._zone)})"
                if stream.get("connected") else "_(камера сейчас не на связи — кадра нет)_",
            },
        )

    async def _save_zone(self, zone: list[float] | None) -> ConfigFlowResult:
        await self._hub().async_set_zone(self._stream, zone)
        label = self._streams().get(self._stream, self._stream)
        if not zone:
            return self._done("zone_cleared", camera=label)
        return self._done("zone_saved", camera=label, left=f"{zone[0] * 100:g}", top=f"{zone[1] * 100:g}",
                          right=f"{zone[2] * 100:g}", bottom=f"{zone[3] * 100:g}")

    async def async_step_delete(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Шаг 1: кого удалить (с общей картинкой всех лиц). Шаг 2 (delete_confirm): его фото и подтверждение."""
        persons = await self._persons()
        if persons is None:
            return self._done("cannot_connect")
        if not persons:
            return self._done("no_people")
        if user_input is not None:
            pid = int(user_input["person"])
            self._person = next((p for p in persons if p["id"] == pid), {"id": pid, "name": str(pid)})
            return await self.async_step_delete_confirm()
        schema = vol.Schema({vol.Required("person"): self._person_selector(persons)})
        return self.async_show_form(step_id="delete", data_schema=schema,
                                    description_placeholders={"sheet": self._sheet()})

    async def async_step_delete_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        person = self._person
        errors = {}
        if user_input is not None:
            if not user_input.get("confirm"):
                errors["confirm"] = "not_confirmed"
            else:
                try:
                    await self._hub().api.delete_person(person["id"])
                except BridgeError:
                    return self._done("cannot_connect")
                return self._done("person_deleted", name=person["name"])
        schema = vol.Schema({vol.Required("confirm", default=False): BooleanSelector()})
        return self.async_show_form(
            step_id="delete_confirm", data_schema=schema, errors=errors,
            description_placeholders={"person": person["name"], "photo": self._photo(person)},
        )
