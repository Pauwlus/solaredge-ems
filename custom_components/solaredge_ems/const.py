DOMAIN = "solaredge_ems"
VERSION = "0.1.0"
STATIC_URL = "/solaredge_ems_static"
SUBENTRY = "consumer"
INTERVAL = 30  # seconds between evaluations
VOLTAGE = 230
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

# Defaults for the system settings
DEFAULTS = {
    "grid_positive": "export", "battery_positive": "charging",
    "phases": "3", "main_fuse": 25,
    "price_incl_vat": False, "price_costs": 0.0, "price_vat": 21,
    "battery_capacity": 10.0, "charge_kw": 5.0, "efficiency": 88, "min_soc": 10,
    "min_profit": 0.03, "full_soc": 97,
    "charge_threshold": 500, "discharge_threshold": 300, "surplus_threshold": 500,
    "stable_minutes": 5, "protect_battery": False,
}
CONSUMER_DEFAULTS = {
    "priority": 5, "power": 1000, "phase": "all", "self_limiting": False,
    "run_cheap": True, "run_solar": True, "min_on": 10, "min_off": 10,
    "stop_manual": False, "max_runtime": 180, "weekdays": WEEKDAYS,
    "probe_seconds": 0, "probe_power": 50, "probe_hours": 4, "action_delay": 5,
}
