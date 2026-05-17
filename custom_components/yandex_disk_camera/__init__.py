from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, selector

from .api import UploadAlreadyRunning, YandexDiskCameraManager
from .const import (
    CONF_CAMERA_ENTITY,
    CONF_DISK_PATH,
    CONF_FILENAME,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["button", "sensor"]
SERVICE_UPLOAD_SNAPSHOT = "upload_snapshot"

SERVICE_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_CAMERA_ENTITY): cv.entity_id,
        vol.Optional("path"): cv.string,
        vol.Optional(CONF_FILENAME): cv.string,
    }
)


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry after options update."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up integration from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    manager = YandexDiskCameraManager(hass, entry)
    hass.data[DOMAIN][entry.entry_id] = manager
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await manager.async_start_auto_upload()

    if not hass.services.has_service(DOMAIN, SERVICE_UPLOAD_SNAPSHOT):
        hass.services.async_register(
            DOMAIN,
            SERVICE_UPLOAD_SNAPSHOT,
            _handle_upload_service(hass),
            schema=SERVICE_SCHEMA,
        )

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload integration."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        manager = hass.data[DOMAIN].pop(entry.entry_id, None)
        if manager is not None:
            manager.async_stop_auto_upload()
        if not hass.data[DOMAIN]:
            hass.services.async_remove(DOMAIN, SERVICE_UPLOAD_SNAPSHOT)
            hass.data.pop(DOMAIN, None)
    return unload_ok


def _handle_upload_service(hass: HomeAssistant):
    async def _async_handle_upload(call: ServiceCall) -> None:
        managers: dict[str, YandexDiskCameraManager] = hass.data.get(DOMAIN, {})
        if not managers:
            raise HomeAssistantError("Yandex Disk Camera Upload is not configured")

        selected_manager = _select_manager(managers, call.data.get(CONF_CAMERA_ENTITY))
        if selected_manager is None:
            raise HomeAssistantError("No matching Yandex Disk Camera Upload config entry found")

        try:
            result = await selected_manager.async_upload(
                camera_entity=call.data.get(CONF_CAMERA_ENTITY),
                disk_path=call.data.get("path"),
                filename=call.data.get(CONF_FILENAME),
            )
        except UploadAlreadyRunning as err:
            _LOGGER.warning("Skipped Yandex Disk upload because a previous upload is still running")
            raise HomeAssistantError(str(err)) from err

        if not result.ok:
            raise HomeAssistantError(result.error or "Yandex Disk upload failed")

    return _async_handle_upload


def _select_manager(
    managers: dict[str, YandexDiskCameraManager], camera_entity: str | None
) -> YandexDiskCameraManager | None:
    if camera_entity:
        for manager in managers.values():
            if manager.config(CONF_CAMERA_ENTITY) == camera_entity:
                return manager
    return next(iter(managers.values()), None)
