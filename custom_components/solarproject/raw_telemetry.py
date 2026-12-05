"""Presentation decoding of LAN/cloud JSON; no Home Assistant dependencies."""

from __future__ import annotations

import math
from typing import Any


def number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return float(value) if math.isfinite(value) else None
    except OverflowError:
        return None


def decode_lux(data: dict[str, Any]) -> dict[str, Any]:
    """Decode legacy JSON where equivalent, then precise version-1 raw inputs.

    Lux HA battery flow is positive charging (opposite to web JSON). Legacy
    load/energy formulas differ from web totals, so require register sources.
    """
    result: dict[str, Any] = {}
    aliases = {
        **{f"vdc{i}": f"vpv{i}" for i in range(1, 4)},
        **{f"pdc{i}": f"ppv{i}" for i in range(1, 4)},
        "vbat": "vbat",
        "soc": "socbat",
        "vgr": "vgrid",
        "fgr": "fgrid",
        "pgr": "pgrid",
        "ech": "echg_day",
        "edch": "edischg_day",
        "eim": "etouser_day",
        "eex": "etogrid_day",
        "dctemp": "tdc",
        "actemp": "tac",
        "chgall": "echg_all",
        "dchgall": "edischg_all",
        "imall": "etouser_all",
        "exall": "etogrid_all",
        "pvall": "epv_total",
        **{
            f"{p}{i}": f"{p}{i}"
            for p in ("vgr", "fgr", "pgr", "pl")
            for i in range(1, 4)
        },
    }
    for wire, field in aliases.items():
        if wire in data:
            result["lux_" + field] = number(data[wire])
    for wire, field, factor in [
        ("pbat", "pbat", -1),
        ("bcur", "ibat", -1),
        ("pvtd", "epv_day", 0.001),
    ]:
        if wire in data:
            value = number(data[wire])
            result["lux_" + field] = value * factor if value is not None else None
    if all(f"pdc{i}" in data for i in range(1, 4)):
        values = [number(data[f"pdc{i}"]) for i in range(1, 4)]
        result["lux_ppv"] = sum(values) if all(v is not None for v in values) else None

    source = data.get("source")
    if not isinstance(source, dict) or source.get("v1") is not True:
        return result
    for wire, key in [
        ("uptime_s", "uptime"),
        ("connected", "inverter_connected"),
        ("cloud_connected", "cloud_connected"),
        ("serial", "serial"),
        ("dongle_sn", "dongle_sn"),
    ]:
        if wire in source:
            value = source[wire]
            if wire == "uptime_s":
                value = number(value)
            elif wire.endswith("connected"):
                value = value if isinstance(value, bool) else None
            else:
                value = value if isinstance(value, str) else None
            result["lux_" + key] = value
    registers = source.get("registers")
    if not isinstance(registers, dict):
        return result

    def r(address):
        value = number(registers.get(str(address)))
        return (
            value
            if value is not None and 0 <= value <= 65535 and value.is_integer()
            else None
        )

    def put(key, addresses, calculate):
        values = [r(a) for a in addresses]
        result["lux_" + key] = (
            calculate(*values) if all(v is not None for v in values) else None
        )

    for i in range(1, 4):
        put(f"vpv{i}", [i], lambda v: v // 10)  # Reference uses integer division.
        put(f"ipv{i}", [i, i + 6], lambda v, p: p * 10 / v if v else 0)
        put(f"ppv{i}", [i + 6], lambda p: p)
        put(f"epv{i}_day", [i + 27], lambda v: v / 10)
        put(
            f"epv{i}_total",
            [38 + 2 * i, 39 + 2 * i],
            lambda lo, hi: (lo + hi * 65536) / 10,
        )
    put("ppv", [7, 8, 9], lambda *v: sum(v))
    put("epv_day", [28, 29, 30], lambda *v: sum(v) / 10)
    put(
        "epv_total",
        [40, 41, 42, 43, 44, 45],
        lambda a, b, c, d, e, f: (a + b * 65536 + c + d * 65536 + e + f * 65536) / 10,
    )
    for key, address, scale in [
        ("vgrid", 12, 10),
        ("fgrid", 15, 100),
        ("vbat", 4, 10),
        ("etouser_day", 37, 10),
        ("etogrid_day", 36, 10),
        ("echg_day", 33, 10),
        ("edischg_day", 34, 10),
        ("tac", 65, 1),
        ("tdc", 66, 1),
        ("tbat", 67, 1),
        ("iinv_rms", 18, 100),
        ("state", 0, 1),
    ]:
        put(key, [address], lambda v, scale=scale: v / scale)
    put("socbat", [5], lambda v: int(v) & 255)
    put("pgrid", [27, 26], lambda imp, exp: imp - exp)
    put("pbat", [10, 11], lambda chg, dis: chg - dis)
    put("ibat", [10, 11, 4], lambda chg, dis, v: (chg - dis) * 10 / v if v else None)
    put(
        "pload",
        [16, 27, 17, 24, 26],
        lambda inv, imp, rec, eps, exp: inv + imp - rec + eps - exp,
    )
    put(
        "eload_day",
        [31, 32, 35, 37, 36],
        lambda inv, rec, eps, imp, exp: (inv - rec + eps + imp - exp) / 10,
    )
    put(
        "eloss_day",
        [28, 29, 37, 34, 33, 31, 32, 35, 36],
        lambda p1, p2, imp, dis, chg, inv, rec, eps, exp: (
            (p1 + p2 + imp + dis - chg - (inv - rec + eps + imp) - exp) / 10
        ),
    )
    put(
        "edirectuse_day",
        [34, 37, 36, 31, 32, 35],
        lambda dis, imp, exp, inv, rec, eps: max(
            0, (-dis - imp + exp + inv - rec + eps + imp) / 10
        ),
    )
    put("inv_power", [16, 24], lambda inv, eps: inv + eps)
    for key, address in [
        ("echg_all", 50),
        ("edischg_all", 52),
        ("etouser_all", 58),
        ("etogrid_all", 56),
    ]:
        put(key, [address, address + 1], lambda lo, hi: (lo + hi * 65536) / 10)
    put(
        "eload_all",
        [58, 59, 48, 49, 54, 55, 46, 47, 56, 57],
        lambda a, b, c, d, e, f, g, h, i, j: (
            (
                a
                + b * 65536
                - c
                - d * 65536
                + e
                + f * 65536
                + g
                + h * 65536
                - i
                - j * 65536
            )
            / 10
        ),
    )
    three_phase = r(13) is not None and r(13) > 0 and r(180) is not None
    for i in range(1, 4):
        put(f"vgr{i}", [11 + i], lambda v: v / 10 if three_phase else None)
        put(f"fgr{i}", [15], lambda v: v / 100 if three_phase else None)
    for i, addresses in enumerate(([27, 26], [186, 184], [187, 185]), 1):
        put(f"pgr{i}", addresses, lambda imp, exp: imp - exp if three_phase else None)
    for i, addresses in enumerate(
        (
            [16, 27, 26, 17, 24, 153],
            [180, 186, 184, 182, 129],
            [181, 187, 185, 183, 130],
        ),
        1,
    ):
        put(
            f"pl{i}",
            addresses,
            lambda inv, imp, exp, rec, eps, ac=0: (
                inv + imp - exp - rec + eps + ac if three_phase else None
            ),
        )
    return result


def decode_lux_bms(slot: str, data: dict[str, Any]) -> dict[str, Any]:
    """Map raw BMS inputs into stable HA keys, with no second scaling pass."""
    result: dict[str, Any] = {}
    native = slot + "_native_"
    mapping = {
        "soc": ("state_of_charge", 1),
        "vbat": ("total_voltage", 0.1),
        "cur": ("current", 0.1),
        "p": ("power", 1),
        "cycle": ("charging_cycles", 1),
        "t0": ("mosfet_temperature", 0.1),
        "t1": ("temperature_sensor_1", 0.1),
        "t2": ("temperature_sensor_2", 0.1),
        "t4": ("temperature_sensor_3", 0.1),
        "t5": ("temperature_sensor_4", 0.1),
    }
    for wire, (field, scale) in mapping.items():
        if wire in data:
            value = number(data[wire])
            result[native + field] = value * scale if value is not None else None
    for wire, field in [("chg", "charging"), ("dischg", "discharging")]:
        if wire in data:
            value = data[wire]
            result[native + field] = (
                value in (True, 1, "ON")
                if value in (True, False, 0, 1, "ON", "OFF")
                else None
            )
    cells = data.get("vcells")
    if isinstance(cells, list):
        for i in range(1, 17):
            value = number(cells[i - 1]) if i <= len(cells) else None
            result[native + f"cell_voltage_{i}"] = (
                value / 1000 if value is not None else None
            )
    source = data.get("source")
    if isinstance(source, dict) and source.get("v1") is True:
        fields = {
            "v": "total_voltage",
            "i": "current",
            "p": "power",
            "soc": "state_of_charge",
            "rem": "capacity_remaining",
            "cycles": "charging_cycles",
            "mos": "mosfet_temperature",
            **{f"t{i}": f"temperature_sensor_{i}" for i in range(1, 5)},
            **{f"c{i}": f"cell_voltage_{i}" for i in range(1, 17)},
        }
        for wire, field in fields.items():
            result[native + field] = number(source.get(wire))
        for wire, field in [
            ("min", "min_cell_voltage"),
            ("max", "max_cell_voltage"),
            ("delta", "delta_cell_voltage"),
            ("avg", "average_cell_voltage"),
            ("cap", "total_battery_capacity_setting"),
            ("cycle_ah", "total_charging_cycle_capacity"),
        ]:
            result[slot + "_lux_" + field] = number(source.get(wire))
        for wire, field in [
            ("chg", "charging"),
            ("dischg", "discharging"),
            ("bal", "balancer"),
        ]:
            value = number(source.get(wire))
            result[(slot + "_lux_" if wire == "bal" else native) + field] = (
                bool(value) if value in (0, 1) else None
            )
        for wire, field in [("sw", "software_version"), ("hw", "hardware_version")]:
            value = source.get(wire)
            result[slot + "_lux_" + field] = value if isinstance(value, str) else None
    if isinstance(cells, list):
        for i in range(len(cells) + 1, 17):
            result[native + f"cell_voltage_{i}"] = None
    if native + "power" in result:
        power = result[native + "power"]
        result[native + "charging_power"] = max(0, power) if power is not None else None
        result[native + "discharging_power"] = (
            max(0, -power) if power is not None else None
        )
    return result
