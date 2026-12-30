"""Pure decision logic, no Home Assistant imports."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass
class Slot:
    start: datetime
    end: datetime
    price: float  # all-in import price per kWh


def make_slots(raw: list[tuple[datetime, float]], costs: float, vat: float) -> list[Slot]:
    """(start, price) pairs to slots, adding costs and VAT."""
    items = sorted(dict(raw).items())
    slots = []
    for i, (start, price) in enumerate(items):
        if i + 1 < len(items):
            gap = items[i + 1][0] - start
        else:
            gap = start - items[i - 1][0] if i else timedelta(hours=1)
        slots.append(Slot(start, start + min(gap, timedelta(hours=1)), (price + costs) * (1 + vat / 100)))
    return slots


def plan_charging(slots: list[Slot], now: datetime, soc: float, *, capacity: float,
                  charge_kw: float, efficiency: float, min_soc: float,
                  min_profit: float) -> list[Slot]:
    """Slots in which charging the battery from the grid pays off (self-consumption)."""
    eff = min(max(efficiency, 50), 100) / 100
    one = eff ** 0.5
    up = [s for s in slots if s.end > now]
    hours = [(s.end - max(s.start, now)).total_seconds() / 3600 for s in up]
    in_cap = [charge_kw * h for h in hours]
    out_cap = in_cap.copy()
    charged = [0.0] * len(up)
    discharged = [0.0] * len(up)
    room = capacity * max(0, 100 - soc) / 100
    stored = capacity * max(0, soc - min_soc) / 100 * one
    # Energy already stored claims the most valuable moments first
    for i in sorted(range(len(up)), key=lambda i: -up[i].price):
        if stored <= 0 or up[i].price <= 0:
            break
        x = min(stored, out_cap[i])
        out_cap[i] -= x
        stored -= x
    # A negative price always pays
    for i in sorted((i for i in range(len(up)) if up[i].price < 0), key=lambda i: up[i].price):
        x = min(in_cap[i], room / one)
        if x > 0.01:
            charged[i] += x
            in_cap[i] -= x
            room -= x * one
    pairs = [(up[b].price * eff - up[a].price, a, b)
             for a in range(len(up)) for b in range(a + 1, len(up))]
    for margin, a, b in sorted(pairs, key=lambda p: (-p[0], up[p[1]].price)):
        if room <= 0.01 or margin < min_profit or margin <= 0:
            break
        if discharged[a] or charged[b]:
            continue
        x = min(in_cap[a], room / one, out_cap[b] / eff)
        if x <= 0.01:
            continue
        charged[a] += x
        in_cap[a] -= x
        room -= x * one
        out_cap[b] -= x * eff
        discharged[b] += x * eff
    return [s for i, s in enumerate(up) if charged[i] > 0]


def current(slots: list[Slot], now: datetime) -> Slot | None:
    return next((s for s in slots if s.start <= now < s.end), None)


def energy_state(*, grid: float | None, battery: float, soc: float | None, price_cheap: bool,
                 charge_threshold: float, discharge_threshold: float,
                 surplus_threshold: float, full_soc: float, running_solar: float = 0) -> str:
    """grid: positive is import. battery: positive is charging."""
    if grid is None:
        return "unknown"
    if battery < -discharge_threshold:
        return "discharging"
    if battery > charge_threshold and grid > surplus_threshold:
        return "cheap"
    if soc is not None and soc >= full_soc and price_cheap:
        return "cheap"
    if running_solar - grid > surplus_threshold:
        return "solar"
    return "normal"


def guarantee_due(slots: list[Slot], now: datetime, deadline: datetime, needed: timedelta,
                  margin: timedelta = timedelta(minutes=10)) -> bool:
    """Run now to be ready at the deadline? Picks the cheapest remaining slots."""
    if needed <= timedelta(0) or now >= deadline:
        return False
    if now >= deadline - needed - margin:
        return True
    window = [s for s in slots if s.end > now and s.start < deadline]
    # Only choose by price when prices cover the whole window
    if not window or max(s.end for s in window) < deadline or current(window, now) is None:
        return False
    total = timedelta(0)
    for s in sorted(window, key=lambda s: (s.price, s.start)):
        if s.start <= now < s.end:
            return True
        total += min(s.end, deadline) - max(s.start, now)
        if total >= needed + margin:
            break
    return False


def next_deadline(now: datetime, times: str, weekdays: list[str]) -> datetime | None:
    """times: '06:00, 20:00'. weekdays: mon..sun."""
    names = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    found = []
    for part in filter(None, (p.strip() for p in (times or "").split(","))):
        hour, minute = (int(x) for x in part.split(":"))
        for offset in range(8):
            moment = (now + timedelta(days=offset)).replace(hour=hour, minute=minute, second=0, microsecond=0)
            if moment > now and names[moment.weekday()] in weekdays:
                found.append(moment)
                break
    return min(found, default=None)


def fits_grid(power: float, phase: str, *, phases: int, fuse: float, grid: float | None,
              currents: list[float | None], voltage: float = 230) -> bool:
    """Would this load still fit within the main fuse? phase: all, l1, l2, l3."""
    if phases == 3 and len(currents) == 3 and all(c is not None for c in currents):
        used = [0, 1, 2] if phase == "all" else [int(phase[1]) - 1]
        amps = power / voltage / len(used)
        return all(abs(currents[i]) + amps <= fuse for i in used)
    if phases == 1 and currents and currents[0] is not None:
        return abs(currents[0]) + power / voltage <= fuse
    return grid is None or grid + power <= phases * fuse * voltage
