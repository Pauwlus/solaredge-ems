# SolarEdge EMS for Home Assistant (0.1.0, MVP)

**English** | [Nederlands](README.nl.md)

Lets the home battery lead: other consumers run when the battery charges from the grid or there is solar surplus, and stop while the battery discharges. It works with entities that already exist in Home Assistant, on single-phase and three-phase connections.

## Install
1. Copy `custom_components/solaredge_ems` to your `config` folder (or add the repository in HACS as *Integration*) and restart Home Assistant (2025.4 or newer).
2. *Settings → Devices & services → Add integration → SolarEdge EMS*. Pick your sensors and check what a positive value means.
3. On the integration page choose **Add consumer**, once per device.
4. Add the card **SolarEdge EMS** to a dashboard (refresh the browser first).

The EMS starts in **test mode**: it switches nothing and only logs what it would do. Disable your old automations before you turn test mode off.

## Consumer types
| Type | Controls | Settings |
|---|---|---|
| On/off | switch, input_boolean, light, fan | entity |
| Mode | select, input_select | run option, stop option |
| Setpoint | climate, number, input_number | value while running, normal value |

## Rules per consumer
- Priority, expected power, phase, run on cheap power and/or solar surplus, minimum on/off time.
- **Available only when**: for example a plug sensor.
- **Ready by**: times and days. The cheapest hours before that time are used when prices are known, otherwise the latest possible start.
- **Run time / target**: a maximum run time, or a target sensor (with a capacity if it is in percent).
- **Full check**: if the power sensor shows less than the limit after the given time, the consumer counts as full. Set the time longer than the device needs to start drawing power.
- **Extra actions** on start and stop, for devices that need a separate wake-up command.

## Energy states
- **Cheap**: battery charges while the grid delivers, or the battery is full and the price is one at which an empty battery would be charged.
- **Solar surplus**: export above the threshold, handed out by priority.
- **Battery discharging**: consumers stop, except for a guaranteed run.

**Battery protection** (optional) sets the discharge limit to 0 during a guaranteed run and restores it afterwards. Test whether your inverter honours this limit in its current control mode. Frequent writes to inverter settings can wear its memory.

## Prices
Any sensor with a list in `prices`, `raw_today`/`raw_tomorrow` or `data`, or the EnergyZero integration. The all-in price is (price + costs) x (1 + VAT). Without prices everything else still works.

## Limits of this version
- One set of ready times per consumer (same on all chosen days).
- The full check runs when the consumer starts; there is no separate periodic poll.
- The planner covers self-consumption; export tariffs and the price chart of SolarEdge Forecast are not included yet.
- It is not a safety device: the main fuse check is a start condition only and never sheds running loads.
- Turn **Smart control** off before you remove a consumer that is running.
