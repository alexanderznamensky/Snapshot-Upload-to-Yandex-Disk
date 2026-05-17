from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import YandexDiskCameraManager
from .const import CONF_CAMERA_ENTITY, DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    manager: YandexDiskCameraManager = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([YandexDiskCameraUploadButton(entry, manager)])


class YandexDiskCameraUploadButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_name = "Upload snapshot"

    def __init__(self, entry: ConfigEntry, manager: YandexDiskCameraManager) -> None:
        self.entry = entry
        self.manager = manager
        camera_entity = manager.config(CONF_CAMERA_ENTITY)
        self._attr_unique_id = f"{entry.entry_id}_upload_snapshot"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": f"Yandex Disk {camera_entity}",
            "manufacturer": "Yandex Disk",
        }

    async def async_press(self) -> None:
        await self.manager.async_upload()
