from homeassistant.components.switch import SwitchEntity

from .entity import EmsEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    async_add_entities([TestMode(coordinator)])
    for sid in coordinator.consumers:
        async_add_entities([SmartControl(coordinator, sid)], config_subentry_id=sid)


class TestMode(EmsEntity, SwitchEntity):
    def __init__(self, coordinator):
        super().__init__(coordinator, "test_mode")

    @property
    def is_on(self):
        return self.coordinator.test_mode

    async def async_turn_on(self, **kwargs):
        await self.coordinator.async_set_test_mode(True)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_set_test_mode(False)


class SmartControl(EmsEntity, SwitchEntity):
    def __init__(self, coordinator, sid):
        super().__init__(coordinator, "smart_control", sid)

    @property
    def is_on(self):
        return self.coordinator.memo(self.sid)["enabled"]

    async def async_turn_on(self, **kwargs):
        await self.coordinator.async_set_enabled(self.sid, True)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_set_enabled(self.sid, False)
