from homeassistant.components.sensor import SensorDeviceClass, SensorEntity

from .entity import EmsEntity

STATES = ["starting", "cheap", "solar", "discharging", "normal", "unknown"]
REASONS = ["cheap", "solar", "guarantee", "waiting", "battery", "ready", "unavailable",
           "disabled", "manual", "grid_limit", "min_on", "starting"]


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    async_add_entities([EnergyState(coordinator)])
    for sid in coordinator.consumers:
        async_add_entities([ConsumerStatus(coordinator, sid)], config_subentry_id=sid)


class EnergyState(EmsEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATES
    _unrecorded_attributes = frozenset({"consumers", "charge_slots"})

    def __init__(self, coordinator):
        super().__init__(coordinator, "energy_state")

    @property
    def native_value(self):
        return self.coordinator.data["state"]

    @property
    def extra_state_attributes(self):
        return {"ems_overview": True, **{k: v for k, v in self.coordinator.data.items() if k != "state"}}


class ConsumerStatus(EmsEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = REASONS

    def __init__(self, coordinator, sid):
        super().__init__(coordinator, "status", sid)

    @property
    def _data(self):
        return next(c for c in self.coordinator.data["consumers"] if c["id"] == self.sid)

    @property
    def native_value(self):
        return self._data["reason"]

    @property
    def extra_state_attributes(self):
        return {k: self._data[k] for k in ("running", "power", "deadline", "priority")}
