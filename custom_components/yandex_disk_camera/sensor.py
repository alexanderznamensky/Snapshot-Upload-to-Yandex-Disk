from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import YandexDiskCameraManager
from .const import CONF_CAMERA_ENTITY, DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    manager: YandexDiskCameraManager = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([YandexDiskCameraStatusSensor(entry, manager)])


class YandexDiskCameraStatusSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Upload status"

    def __init__(self, entry: ConfigEntry, manager: YandexDiskCameraManager) -> None:
        self.entry = entry
        self.manager = manager
        camera_entity = manager.config(CONF_CAMERA_ENTITY)
        self._attr_unique_id = f"{entry.entry_id}_upload_status"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": f"Yandex Disk {camera_entity}",
            "manufacturer": "Yandex Disk",
        }
        self._remove_listener = None

    async def async_added_to_hass(self) -> None:
        self._remove_listener = self.manager.async_add_listener(self._handle_update)

    async def async_will_remove_from_hass(self) -> None:
        if self._remove_listener:
            self._remove_listener()
            self._remove_listener = None

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self):
        return self.manager.state

    @property
    def extra_state_attributes(self):
        return self.manager.status_attributes
