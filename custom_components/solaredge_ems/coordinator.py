"""Reads the source entities, decides and controls the consumers."""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.script import Script
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import engine
from .const import CONSUMER_DEFAULTS, DEFAULTS, DOMAIN, INTERVAL, SUBENTRY, VOLTAGE

_LOGGER = logging.getLogger(__name__)
UNAVAILABLE = ("unknown", "unavailable", "", None)


class EmsCoordinator(DataUpdateCoordinator):
    def __init__(self, hass: HomeAssistant, entry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(seconds=INTERVAL))
        self.cfg = {**DEFAULTS, **entry.data, **entry.options}
        self.consumers = {
            sid: {**CONSUMER_DEFAULTS, **sub.data, "name": sub.title}
            for sid, sub in entry.subentries.items() if sub.subentry_type == SUBENTRY
        }
        self.store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.saved: dict = {}
        self.slots: list[engine.Slot] = []
        self._price_fetched = None
        self._state = "starting"
        self._candidate = None
        self._since = None
        self._snapshot = None
        self._saved_at = dt_util.now()

    async def async_load(self) -> None:
        self.saved = await self.store.async_load() or {}
        self.saved.setdefault("consumers", {})
        self.saved.setdefault("test_mode", True)

    def memo(self, sid: str) -> dict:
        return self.saved["consumers"].setdefault(sid, {"enabled": True, "owned": False})

    @property
    def test_mode(self) -> bool:
        return self.saved["test_mode"]

    async def async_set_test_mode(self, value: bool) -> None:
        # Release everything first, so virtual and real control never mix
        for sid, conf in self.consumers.items():
            if self.memo(sid)["owned"]:
                await self._control(sid, conf, False)
        await self._restore_discharge()
        self.saved["test_mode"] = value
        for memo in self.saved["consumers"].values():  # no minimum-off wait after switching
            memo.pop("changed", None)
            memo.pop("hold_until", None)
        await self.async_refresh()

    async def async_set_enabled(self, sid: str, value: bool) -> None:
        memo = self.memo(sid)
        memo["enabled"] = value
        if not value and memo["owned"]:
            await self._control(sid, self.consumers[sid], False)
        await self.async_refresh()

    # ----- reading -----
    def _number(self, entity_id: str | None, attribute: str | None = None) -> float | None:
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None:
            return None
        value = state.attributes.get(attribute) if attribute else state.state
        try:
            value = float(value)
        except (TypeError, ValueError):
            return None
        if not attribute and state.attributes.get("unit_of_measurement") == "kW":
            value *= 1000
        return value

    async def _update_prices(self, now) -> None:
        if self._price_fetched and now - self._price_fetched < timedelta(minutes=15):
            return
        raw = []
        try:
            if entry_id := self.cfg.get("energyzero_entry"):
                start = dt_util.start_of_local_day()
                response = await self.hass.services.async_call(
                    "energyzero", "get_energy_prices",
                    {"config_entry": entry_id, "incl_vat": False, "start": start.isoformat(),
                     "end": (start + timedelta(days=2)).isoformat()},
                    blocking=True, return_response=True)
                raw = response["prices"]
                incl_vat = False
            elif state := self.hass.states.get(self.cfg.get("price_entity") or ""):
                attrs = state.attributes
                raw = (attrs.get("prices")
                       or [*(attrs.get("raw_today") or []), *(attrs.get("raw_tomorrow") or [])]
                       or attrs.get("data") or [])
                incl_vat = self.cfg["price_incl_vat"]
            pairs = []
            for item in raw:
                start = next((item[k] for k in ("timestamp", "time", "start", "start_time", "from") if k in item), None)
                price = next((item[k] for k in ("price", "value", "price_per_kwh") if k in item), None)
                if isinstance(start, str):
                    start = dt_util.parse_datetime(start)
                if start is None or price is None:
                    continue
                pairs.append((dt_util.as_local(start), float(price)))
            if pairs:
                if incl_vat:  # source is already all-in
                    self.slots = engine.make_slots(pairs, 0, 0)
                else:
                    self.slots = engine.make_slots(pairs, self.cfg["price_costs"], self.cfg["price_vat"])
                self._price_fetched = now
        except Exception:  # noqa: BLE001 - prices are optional
            _LOGGER.warning("Could not read prices", exc_info=True)

    def _plan(self, now, soc):
        c = self.cfg
        return engine.plan_charging(
            self.slots, now, soc, capacity=c["battery_capacity"], charge_kw=c["charge_kw"],
            efficiency=c["efficiency"], min_soc=c["min_soc"], min_profit=c["min_profit"])

    def _is_running(self, sid: str, conf: dict) -> bool:
        if self.test_mode:
            return self.memo(sid)["owned"]
        state = self.hass.states.get(conf["entity"])
        if state is None or state.state in UNAVAILABLE:
            return False
        if conf["type"] == "on_off":
            return state.state == "on"
        if conf["type"] == "mode":
            return state.state == conf["run_option"]
        if state.domain == "climate":
            return state.state != "off" and self._number(conf["entity"], "temperature") == conf["boost_value"]
        return self._number(conf["entity"]) == conf["boost_value"]

    def _available(self, conf: dict) -> bool:
        if not conf.get("available_entity"):
            return True
        state = self.hass.states.get(conf["available_entity"])
        return state is not None and state.state == conf.get("available_state", "on")

    def _needed(self, conf: dict, memo: dict, now) -> timedelta:
        """Run time still needed before the next deadline."""
        target = conf.get("target_value")
        value = self._number(conf.get("target_entity"))
        if target is not None and value is not None:
            if value >= target:
                return timedelta(0)
            if conf.get("capacity_kwh") and conf["power"] > 0:
                # target sensor in percent of the capacity
                return timedelta(hours=conf["capacity_kwh"] * (target - value) / 100 / (conf["power"] / 1000))
        if (full := memo.get("full_until")) and now < dt_util.parse_datetime(full):
            return timedelta(0)
        return timedelta(minutes=max(0, conf["max_runtime"] - memo.get("runtime", 0)))

    # ----- control -----
    async def _action(self, conf: dict, key: str, context: Context) -> None:
        if not conf.get(key):
            return
        try:
            sequence = cv.SCRIPT_SCHEMA(conf[key])
            if key == "start_action" and conf["action_delay"]:
                sequence = [*cv.SCRIPT_SCHEMA([{"delay": {"seconds": conf["action_delay"]}}]), *sequence]
            script = Script(self.hass, sequence, f"{conf['name']} {key}", DOMAIN)
            self.config_entry.async_create_background_task(
                self.hass, script.async_run(context=context), f"{DOMAIN}_{key}")
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Extra action of %s failed", conf["name"])

    async def _control(self, sid: str, conf: dict, run: bool) -> bool:
        memo, now = self.memo(sid), dt_util.now()
        if not self.test_mode:
            entity, domain = conf["entity"], conf["entity"].split(".")[0]
            calls = []
            if conf["type"] == "on_off":
                calls.append(("homeassistant", "turn_on" if run else "turn_off", {}))
            elif conf["type"] == "mode":
                calls.append((domain, "select_option", {"option": conf["run_option" if run else "stop_option"]}))
            else:
                value = conf["boost_value" if run else "normal_value"]
                if domain == "climate":
                    if run and conf.get("hvac_mode"):
                        calls.append(("climate", "set_hvac_mode", {"hvac_mode": conf["hvac_mode"]}))
                    calls.append(("climate", "set_temperature", {"temperature": value}))
                    if not run and conf.get("off_on_stop"):
                        calls.append(("climate", "turn_off", {}))
                else:
                    calls.append((domain, "set_value", {"value": value}))
            context = Context()
            try:
                for service_domain, service, data in calls:
                    await self.hass.services.async_call(
                        service_domain, service, {"entity_id": entity, **data},
                        blocking=True, context=context)
            except Exception:  # noqa: BLE001 - retried at the next cycle
                _LOGGER.exception("Could not control %s", conf["name"])
                return False
            await self._action(conf, "start_action" if run else "stop_action", context)
        memo.update(owned=run, changed=now.isoformat())
        _LOGGER.info("%s%s: %s", "[test] " if self.test_mode else "", conf["name"], "start" if run else "stop")
        return True

    async def _restore_discharge(self) -> None:
        original = self.saved.get("discharge_original")
        entity = self.cfg.get("discharge_limit_entity")
        if original is None or not entity:
            return
        if (state := self.hass.states.get(entity)) is None or state.state in UNAVAILABLE:
            return
        await self.hass.services.async_call(
            entity.split(".")[0], "set_value", {"entity_id": entity, "value": original}, blocking=True)
        self.saved["discharge_original"] = None

    async def _protect(self, needed: bool) -> None:
        entity = self.cfg.get("discharge_limit_entity")
        if not needed or not self.cfg["protect_battery"] or self.test_mode or not entity:
            await self._restore_discharge()
            return
        state = self.hass.states.get(entity)
        if self.saved.get("discharge_original") is None and state and state.state not in UNAVAILABLE:
            self.saved["discharge_original"] = float(state.state)
            await self.store.async_save(self.saved)
            await self.hass.services.async_call(
                entity.split(".")[0], "set_value", {"entity_id": entity, "value": 0}, blocking=True)

    # ----- cycle -----
    async def _async_update_data(self) -> dict:
        c, now = self.cfg, dt_util.now()
        await self._update_prices(now)

        grid = self._number(c["grid_entity"])
        if grid is not None and c["grid_positive"] == "export":
            grid = -grid
        battery = self._number(c["battery_entity"])
        if battery is not None and c["battery_positive"] == "discharging":
            battery = -battery
        soc = self._number(c.get("soc_entity"))

        # Price is "cheap" if an empty battery would be charged now
        cheap_plan = self._plan(now, c["min_soc"])
        price_cheap = engine.current(cheap_plan, now) is not None

        running_solar = sum(
            conf["power"] for sid, conf in self.consumers.items()
            if self.memo(sid)["owned"] and self.memo(sid).get("reason") == "solar" and not self.test_mode)
        raw = engine.energy_state(
            grid=None if battery is None else grid, battery=battery or 0, soc=soc,
            price_cheap=price_cheap, running_solar=running_solar,
            charge_threshold=c["charge_threshold"], discharge_threshold=c["discharge_threshold"],
            surplus_threshold=c["surplus_threshold"], full_soc=c["full_soc"])
        if raw != self._candidate:
            self._candidate, self._since = raw, now
        if now - self._since >= timedelta(minutes=c["stable_minutes"]):
            self._state = raw

        currents = [self._number(c.get(f"current_l{i}")) for i in range(1, int(c["phases"]) + 1)]
        budget = running_solar - (grid or 0)  # surplus available to solar consumers
        added = 0.0  # load started in this cycle, not yet visible in the meter
        results, protect = [], False

        for sid, conf in sorted(self.consumers.items(), key=lambda i: i[1]["priority"]):
            memo = self.memo(sid)
            running = self._is_running(sid, conf)
            changed = dt_util.parse_datetime(memo["changed"]) if memo.get("changed") else None
            age = now - changed if changed else timedelta(days=1)

            # Count run time; reset when a deadline has passed
            deadline = engine.next_deadline(now, conf.get("ready_times", ""), conf["weekdays"])
            marker = deadline.isoformat() if deadline else now.date().isoformat()
            if memo.get("period") != marker:
                memo.update(period=marker, runtime=0)
            if running and memo["owned"]:
                memo["runtime"] = memo.get("runtime", 0) + min(
                    (now - dt_util.parse_datetime(memo.get("seen", now.isoformat()))).total_seconds(), 120) / 60
            memo["seen"] = now.isoformat()

            # Stopped by someone else: keep hands off for an hour
            if memo["owned"] and not running and age > timedelta(minutes=2):
                memo.update(owned=False, hold_until=(now + timedelta(hours=1)).isoformat())

            # No power drawn after the probe time means: full
            power = self._number(conf.get("power_entity"))
            if (memo["owned"] and not self.test_mode and conf["probe_seconds"] and power is not None
                    and age >= timedelta(seconds=conf["probe_seconds"]) and power < conf["probe_power"]):
                memo["full_until"] = (now + timedelta(hours=conf["probe_hours"])).isoformat()

            needed = self._needed(conf, memo, now)
            target_done = (conf.get("target_value") is not None and needed <= timedelta(0)
                           and self._number(conf.get("target_entity")) is not None)
            full = bool(memo.get("full_until")) and now < dt_util.parse_datetime(memo["full_until"])
            held = bool(memo.get("hold_until")) and now < dt_util.parse_datetime(memo["hold_until"])
            forced = deadline is not None and engine.guarantee_due(self.slots, now, deadline, needed)

            want, reason = False, "waiting"
            if not memo["enabled"]:
                reason = "disabled"
            elif not self._available(conf):
                reason = "unavailable"
            elif target_done or full:
                reason = "ready"
            elif held:
                reason = "manual"
            elif forced:
                want, reason = True, "guarantee"
            elif self._state == "cheap" and conf["run_cheap"]:
                want, reason = True, "cheap"
            elif self._state == "solar" and conf["run_solar"]:
                if budget >= conf["power"]:
                    want, reason = True, "solar"
                    budget -= conf["power"]
            elif self._state == "discharging":
                reason = "battery"
            elif self._state == "starting":
                reason = "starting"

            urgent = reason in ("disabled", "unavailable", "ready")
            if want and not running:
                if age < timedelta(minutes=conf["min_off"]):
                    want, reason = False, "waiting"
                elif not conf["self_limiting"] and not engine.fits_grid(
                        conf["power"] + added, conf["phase"], phases=int(c["phases"]), fuse=c["main_fuse"],
                        grid=grid, currents=currents, voltage=VOLTAGE):
                    want, reason = False, "grid_limit"
                elif await self._control(sid, conf, True):
                    running, added = True, added + conf["power"]
            elif not want and running and self._state != "starting":
                mine = memo["owned"] or conf["stop_manual"]
                if mine and (urgent or age >= timedelta(minutes=conf["min_on"])):
                    if await self._control(sid, conf, False):
                        running = False
                elif mine:
                    reason = "min_on"
                elif reason != "disabled":
                    reason = "manual"
            if running and memo["owned"]:
                memo["reason"] = reason
                protect = protect or reason == "guarantee" and self._state != "cheap"

            results.append({
                "id": sid, "name": conf["name"], "running": running, "reason": reason,
                "power": power if power is not None else (conf["power"] if running else 0),
                "deadline": deadline.isoformat() if deadline else None,
                "priority": conf["priority"],
            })

        await self._protect(protect)
        # Save at once when something was switched, otherwise every 5 minutes (spares SD cards)
        snapshot = [(k, v.get("owned"), v.get("enabled"), v.get("full_until"), v.get("hold_until"))
                    for k, v in self.saved["consumers"].items()] + [self.saved["test_mode"]]
        if snapshot != self._snapshot or now - self._saved_at >= timedelta(minutes=5):
            self._snapshot, self._saved_at = snapshot, now
            await self.store.async_save(self.saved)
        price = engine.current(self.slots, now)
        charge = self._plan(now, soc) if soc is not None else []
        return {
            "state": self._state, "test_mode": self.test_mode,
            "grid": grid, "battery": battery, "soc": soc,
            "solar": self._number(c.get("solar_entity")),
            "price": round(price.price, 4) if price else None,
            "charge_slots": [{"start": s.start.isoformat(), "price": round(s.price, 4)} for s in charge],
            "consumers": results,
        }
