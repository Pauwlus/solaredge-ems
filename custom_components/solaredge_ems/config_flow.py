"""System settings (flow + options) and consumers (subentries)."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector as sel

from .const import CONSUMER_DEFAULTS, DEFAULTS, DOMAIN, SUBENTRY, WEEKDAYS


def entity(*domains):
    return sel.EntitySelector(sel.EntitySelectorConfig(domain=list(domains)) if domains else sel.EntitySelectorConfig())


def number(low, high, step=1, unit=None):
    conf = {"min": low, "max": high, "step": step, "mode": "box"}
    if unit:
        conf["unit_of_measurement"] = unit
    return sel.NumberSelector(sel.NumberSelectorConfig(**conf))


def choice(key, options, multiple=False):
    return sel.SelectSelector(sel.SelectSelectorConfig(options=options, translation_key=key, multiple=multiple))


BOOL = sel.BooleanSelector()
TEXT = sel.TextSelector()


def req(key, defaults=DEFAULTS):
    return vol.Required(key, default=defaults[key]) if key in defaults else vol.Required(key)


SYSTEM = {
    "user": lambda: {
        req("grid_entity"): entity("sensor"), req("grid_positive"): choice("grid_positive", ["export", "import"]),
        req("battery_entity"): entity("sensor"),
        req("battery_positive"): choice("battery_positive", ["charging", "discharging"]),
        vol.Optional("soc_entity"): entity("sensor"), vol.Optional("solar_entity"): entity("sensor"),
        req("phases"): choice("phases", ["1", "3"]), req("main_fuse"): number(6, 125, 1, "A"),
        vol.Optional("current_l1"): entity("sensor"), vol.Optional("current_l2"): entity("sensor"),
        vol.Optional("current_l3"): entity("sensor"),
    },
    "prices": lambda: {
        vol.Optional("price_entity"): entity("sensor"),
        vol.Optional("energyzero_entry"): sel.ConfigEntrySelector({"integration": "energyzero"}),
        req("price_incl_vat"): BOOL, req("price_costs"): number(-1, 1, 0.001), req("price_vat"): number(0, 30, 0.1, "%"),
        req("battery_capacity"): number(1, 200, 0.01, "kWh"), req("charge_kw"): number(0.5, 50, 0.1, "kW"),
        req("efficiency"): number(50, 100, 1, "%"), req("min_soc"): number(0, 100, 1, "%"),
        req("min_profit"): number(0, 1, 0.005),
    },
    "behaviour": lambda: {
        req("charge_threshold"): number(0, 20000, 50, "W"), req("discharge_threshold"): number(0, 20000, 50, "W"),
        req("surplus_threshold"): number(0, 20000, 50, "W"), req("full_soc"): number(50, 100, 1, "%"),
        req("stable_minutes"): number(0, 60, 1, "min"), req("protect_battery"): BOOL,
        vol.Optional("discharge_limit_entity"): entity("number", "input_number"),
    },
}
NEXT = {"user": "prices", "prices": "behaviour", "behaviour": None}


class SystemSteps:
    """The three system steps, shared by setup and options."""

    async def _step(self, step, user_input):
        if user_input is not None:
            self._data.update(user_input)
            if NEXT[step]:
                return await self._step(NEXT[step], None)
            return self._finish()
        schema = self.add_suggested_values_to_schema(vol.Schema(SYSTEM[step]()), self._current)
        return self.async_show_form(step_id=step, data_schema=schema)

    async def async_step_prices(self, user_input=None):
        return await self._step("prices", user_input)

    async def async_step_behaviour(self, user_input=None):
        return await self._step("behaviour", user_input)


class EmsConfigFlow(SystemSteps, config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self):
        self._data, self._current = {}, {}

    async def async_step_user(self, user_input=None):
        return await self._step("user", user_input)

    def _finish(self):
        return self.async_create_entry(title="SolarEdge EMS", data=self._data)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return EmsOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry):
        return {SUBENTRY: ConsumerFlow}


class EmsOptionsFlow(SystemSteps, config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        self._data = {}
        self._current = {**self.config_entry.data, **self.config_entry.options}
        return await self._step("user", None)

    async def async_step_user(self, user_input=None):
        return await self._step("user", user_input)

    def _finish(self):
        # Store everything in data, so that cleared fields stay cleared
        self.hass.config_entries.async_update_entry(self.config_entry, data=self._data, options={})
        return self.async_create_entry(data={})


class ConsumerFlow(config_entries.ConfigSubentryFlow):
    """Add or change a consumer: basics, control, rules."""

    def __init__(self):
        self._data, self._old = {}, {}

    async def async_step_reconfigure(self, user_input=None):
        sub = self._get_reconfigure_subentry()
        self._old = {**sub.data, "name": sub.title}
        return await self.async_step_user(user_input)

    def _form(self, step, fields, errors=None):
        schema = self.add_suggested_values_to_schema(vol.Schema(fields), {**self._old, **self._data})
        return self.async_show_form(step_id=step, data_schema=schema, errors=errors)

    async def async_step_user(self, user_input=None):
        d = CONSUMER_DEFAULTS
        if user_input is not None:
            self._data.update(user_input)
            return await getattr(self, f"async_step_{self._data['type']}")()
        return self._form("user", {
            vol.Required("name"): TEXT,
            vol.Required("type"): choice("type", ["on_off", "mode", "setpoint"]),
            req("priority", d): number(1, 99), req("power", d): number(0, 100000, 10, "W"),
            req("phase", d): choice("phase", ["all", "l1", "l2", "l3"]), req("self_limiting", d): BOOL,
        })

    async def _control_step(self, step, fields, user_input):
        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_rules()
        return self._form(step, fields)

    async def async_step_on_off(self, user_input=None):
        return await self._control_step("on_off", {
            vol.Required("entity"): entity("switch", "input_boolean", "light", "fan")}, user_input)

    async def async_step_mode(self, user_input=None):
        return await self._control_step("mode", {
            vol.Required("entity"): entity("select", "input_select"),
            vol.Required("run_option"): TEXT, vol.Required("stop_option"): TEXT}, user_input)

    async def async_step_setpoint(self, user_input=None):
        return await self._control_step("setpoint", {
            vol.Required("entity"): entity("climate", "number", "input_number"),
            vol.Required("boost_value"): number(-100000, 100000, 0.5),
            vol.Required("normal_value"): number(-100000, 100000, 0.5),
            vol.Optional("hvac_mode"): choice("hvac_mode", ["heat", "cool", "heat_cool", "auto", "dry"]),
            vol.Optional("off_on_stop", default=False): BOOL}, user_input)

    async def async_step_rules(self, user_input=None):
        d, errors = CONSUMER_DEFAULTS, {}
        if user_input is not None:
            for part in filter(None, (p.strip() for p in user_input.get("ready_times", "").split(","))):
                pieces = part.split(":")
                if not (len(pieces) == 2 and all(p.isdigit() for p in pieces)
                        and int(pieces[0]) < 24 and int(pieces[1]) < 60):
                    errors["ready_times"] = "invalid_time"
            if not errors:
                data = {**self._data, **user_input}
                title = data.pop("name")
                if self.source == config_entries.SOURCE_RECONFIGURE:
                    return self.async_update_and_abort(
                        self._get_entry(), self._get_reconfigure_subentry(), title=title, data=data)
                return self.async_create_entry(title=title, data=data)
        return self._form("rules", {
            req("run_cheap", d): BOOL, req("run_solar", d): BOOL,
            req("min_on", d): number(0, 720, 1, "min"), req("min_off", d): number(0, 720, 1, "min"),
            req("stop_manual", d): BOOL,
            vol.Optional("available_entity"): entity(), vol.Optional("available_state", default="on"): TEXT,
            vol.Optional("ready_times", default=""): TEXT,
            req("weekdays", d): choice("weekdays", WEEKDAYS, True),
            req("max_runtime", d): number(1, 1440, 1, "min"),
            vol.Optional("target_entity"): entity("sensor", "input_number", "number"),
            vol.Optional("target_value"): number(-100000, 100000, 0.5),
            vol.Optional("capacity_kwh"): number(0, 500, 0.1, "kWh"),
            vol.Optional("power_entity"): entity("sensor"),
            req("probe_seconds", d): number(0, 3600, 1, "s"), req("probe_power", d): number(0, 10000, 1, "W"),
            req("probe_hours", d): number(0.25, 48, 0.25, "h"),
            vol.Optional("start_action"): sel.ActionSelector(), req("action_delay", d): number(0, 600, 1, "s"),
            vol.Optional("stop_action"): sel.ActionSelector(),
        }, errors)
