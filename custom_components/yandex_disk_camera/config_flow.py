from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_AUTO_UPLOAD_INTERVAL,
    CONF_CAMERA_ENTITY,
    CONF_DISK_PATH,
    CONF_FILENAME,
    CONF_TOKEN,
    DEFAULT_AUTO_UPLOAD_INTERVAL,
    DEFAULT_DISK_PATH,
    DEFAULT_FILENAME,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


async def _validate_token(hass: HomeAssistant, token: str) -> bool:
    session = async_get_clientsession(hass)
    headers = {"Authorization": f"OAuth {token}", "Accept": "application/json"}
    async with session.get("https://cloud-api.yandex.net/v1/disk", headers=headers) as resp:
        if resp.status < 400:
            return True
        _LOGGER.warning("Yandex Disk token validation failed: HTTP %s", resp.status)
        return False


def _data_schema(user_input: dict[str, Any] | None = None) -> vol.Schema:
    user_input = user_input or {}
    return vol.Schema(
        {
            vol.Required(CONF_TOKEN, default=user_input.get(CONF_TOKEN, "")): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
            vol.Required(CONF_CAMERA_ENTITY, default=user_input.get(CONF_CAMERA_ENTITY, "")): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="camera")
            ),
            vol.Required(CONF_DISK_PATH, default=user_input.get(CONF_DISK_PATH, DEFAULT_DISK_PATH)): str,
            vol.Required(CONF_FILENAME, default=user_input.get(CONF_FILENAME, DEFAULT_FILENAME)): str,
            vol.Optional(
                CONF_AUTO_UPLOAD_INTERVAL,
                default=user_input.get(CONF_AUTO_UPLOAD_INTERVAL, DEFAULT_AUTO_UPLOAD_INTERVAL),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=3600, step=1, mode=selector.NumberSelectorMode.BOX)
            ),
        }
    )


class YandexDiskCameraConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Config flow for Yandex Disk Camera Upload."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}

        if user_input is not None:
            token_ok = await _validate_token(self.hass, user_input[CONF_TOKEN])
            if not token_ok:
                errors[CONF_TOKEN] = "invalid_token"
            else:
                await self.async_set_unique_id(f"{user_input[CONF_CAMERA_ENTITY]}_{user_input[CONF_DISK_PATH]}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Yandex Disk {user_input[CONF_CAMERA_ENTITY]}",
                    data=user_input,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_data_schema(user_input),
            errors=errors,
        )

    @staticmethod
    def async_get_options_flow(config_entry):
        return YandexDiskCameraOptionsFlow(config_entry)


class YandexDiskCameraOptionsFlow(config_entries.OptionsFlow):
    """Options flow for Yandex Disk Camera Upload."""

    def __init__(self, config_entry) -> None:
        # In newer Home Assistant versions `config_entry` is a read-only property
        # on OptionsFlow. Keep our own reference instead of assigning to it.
        self._entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        current = {**self._entry.data, **self._entry.options}

        if user_input is not None:
            token_ok = await _validate_token(self.hass, user_input[CONF_TOKEN])
            if not token_ok:
                errors[CONF_TOKEN] = "invalid_token"
            else:
                return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=_data_schema(current),
            errors=errors,
        )
