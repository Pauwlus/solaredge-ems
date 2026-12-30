from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class EmsEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, key: str, sid: str | None = None):
        super().__init__(coordinator)
        self.sid = sid
        ident = sid or coordinator.config_entry.entry_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{ident}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, ident)},
            name=coordinator.consumers[sid]["name"] if sid else "SolarEdge EMS")
