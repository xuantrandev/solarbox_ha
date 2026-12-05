"""Sensor platform for the SolarProject integration.

Creates one entity per known field of the solardongleweb payload: inverter
live data, lifetime statistics, BMS scalars per slot, dynamic BMS cell
voltages, and read-only text fields. Online entities stay "unknown" until their
field first arrives over the WebSocket. Offline MQ numeric sensors report zero.
"""

from __future__ import annotations

import logging
import math
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import get_coordinator
from .const import (
    JK_TWO_PROBE_SOURCES,
    is_jk_two_probe,
    bms_temperature_enabled,
    BMS_CELL_DEF,
    BMS_NATIVE_KEYS,
    BMS_FIELDS,
    BMS_TEMPERATURE_SOURCES,
    BMS_MAC_TEXT_DEF,
    BMS_MAX_CELLS,
    BMS_SLOTS,
    CONF_DEVICE_ID,
    DOMAIN,
    INVERTER_FIELDS,
    STATISTIC_FIELDS,
    TEXT_FIELDS,
    WIFI_SIGNAL_DEF,
    SensorDef,
    MQ_FIELDS,
    MQ_NATIVE_POWER_KEYS,
    MQ_TEXT_FIELDS,
    is_mq_profile,
    has_bms,
    is_lux_profile,
    is_pip_profile,
    PIP_FIELDS,
    MQ_DONGLE_FIELDS,
    mq_native_fields,
)
from .coordinator import SolarProjectCoordinator
from .entity import SolarEntityNaming, entity_unique_id

_LOGGER = logging.getLogger(__name__)


def _cloud_capacity(data: dict[str, Any], slot: str, *, remaining: bool = False) -> float | None:
    """Decode webapp capacity (mAh), optionally applying its clamped SOC."""
    capacity = data.get(f"{slot}_cap")
    if isinstance(capacity, bool) or not isinstance(capacity, (int, float)) or not math.isfinite(capacity) or capacity < 0:
        return None
    capacity /= 1000
    if remaining:
        soc = data.get(f"{slot}_soc")
        if isinstance(soc, bool) or not isinstance(soc, (int, float)) or not math.isfinite(soc):
            return None
        capacity *= max(0, min(100, soc)) / 100
    return round(capacity, 3)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors for one dongle config entry."""
    coordinator = get_coordinator(hass, entry)
    entities: list[SensorEntity] = []

    if is_mq_profile(entry):
        numeric = {**MQ_FIELDS, **(mq_native_fields() if has_bms(entry) else MQ_DONGLE_FIELDS)}
        texts = {
            **{key: spec for key, spec in TEXT_FIELDS.items() if key.startswith("device_info_")},
            **MQ_TEXT_FIELDS,
            **(mq_native_fields(text=True) if has_bms(entry) else {}),
        }
        wifi_spec = WIFI_SIGNAL_DEF._replace(name="Dongle WiFi Signal Strength")
    elif is_pip_profile(entry):
        numeric = PIP_FIELDS
        texts = {key: spec for key, spec in TEXT_FIELDS.items() if key.startswith("device_info_")}
        wifi_spec = WIFI_SIGNAL_DEF
    elif is_lux_profile(entry):
        from .lux import LUX_FIELDS, lux_bms_fields, lux_bms_text_fields
        numeric = {**LUX_FIELDS, **lux_bms_fields()}
        texts = {key: spec for key, spec in TEXT_FIELDS.items() if key.startswith("device_info_")}
        texts.update(lux_bms_text_fields())
        texts.update({"lux_serial": SensorDef("Ivt Serial Number"), "lux_dongle_sn": SensorDef("Dongle SN")})
        wifi_spec = WIFI_SIGNAL_DEF
    else:
        numeric = {**INVERTER_FIELDS, **STATISTIC_FIELDS}
        texts = TEXT_FIELDS
        wifi_spec = WIFI_SIGNAL_DEF
    for key, spec in numeric.items():
        entities.append(SolarSensorEntity(coordinator, key, entry, spec=spec))
    for key, spec in texts.items():
        entities.append(SolarTextSensor(coordinator, key, entry, spec=spec))
    entities.append(SolarSensorEntity(coordinator, "wifi_signal", entry, spec=wifi_spec))
    for slot in (BMS_SLOTS if has_bms(entry) else ()):
        for key in BMS_FIELDS:
            if key == "t5":
                continue  # The reference has four probes plus MOSFET temperature.
            entities.append(BmsScalarSensor(coordinator, slot, key, entry))
        entities.append(BmsMacSensor(coordinator, slot, entry))

    async_add_entities(entities)

    async def add_cells(slot: str, indices: list[int]) -> None:
        async_add_entities(
            [BmsCellSensor(coordinator, slot, i, entry) for i in indices]
        )

    if has_bms(entry):
        coordinator.register_cell_adder(add_cells)


def _device_info(coordinator: SolarProjectCoordinator, entry: ConfigEntry) -> DeviceInfo:
    """Device registry info for the dongle."""
    return DeviceInfo(
        identifiers={(DOMAIN, coordinator.device_id)},
        name=entry.data.get(CONF_NAME) or coordinator.device_id,
        manufacturer="solarbox.uk",
        model=f"Solar Dongle ({coordinator.device_id})",
        sw_version=coordinator.data.get("device_info_version"),
        configuration_url=f"{coordinator.server}/{coordinator.device_id}",
    )


class _SolarSensorBase(SolarEntityNaming, SensorEntity):
    """Base entity bound to the coordinator's latest-state map."""

    _attr_should_poll = False
    _is_numeric = True

    def __init__(
        self,
        coordinator: SolarProjectCoordinator,
        key: str,
        entry: ConfigEntry,
        *,
        name: str,
        unit: str | None = None,
        device_class: str | None = None,
        state_class: str | None = None,
        icon: str | None = None,
        scale: float = 1.0,
        precision: int = 3,
    ) -> None:
        self._coordinator = coordinator
        self._key = key
        self._entry = entry
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = state_class
        self._attr_icon = icon
        self._scale = scale
        self._precision = precision
        self._attr_unique_id = entity_unique_id(coordinator, "sensor", key)
        self.entity_id = f"sensor.{self.suggested_object_id}"
        self._attr_device_info = _device_info(coordinator, entry)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._coordinator.async_add_listener(self._handle_update)
        self._handle_update()

    async def async_will_remove_from_hass(self) -> None:
        self._coordinator.async_remove_listener(self._handle_update)
        await super().async_will_remove_from_hass()

    @property
    def available(self):
        return self._coordinator.online or (self._is_numeric and is_mq_profile(self._entry))

    @property
    def _offline_zero(self) -> bool:
        return self._is_numeric and is_mq_profile(self._entry) and not self._coordinator.online

    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> float | None:
        if self._offline_zero:
            return 0
        native_key = MQ_NATIVE_POWER_KEYS.get(self._key)
        if native_key and native_key in self._coordinator.data:
            value = self._coordinator.data[native_key]
            return round(float(value), 3) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        key = self._key[3:] if self._key.startswith("mq_") else self._key
        if is_pip_profile(self._entry):
            key = key.removeprefix("pip_")
        value = self._coordinator.data.get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return None
        return round(float(value) * self._scale, self._precision)


class SolarSensorEntity(_SolarSensorBase):
    """Entity for inverter live / statistics fields and total PV power."""

    def __init__(
        self,
        coordinator: SolarProjectCoordinator,
        key: str,
        entry: ConfigEntry,
        *,
        spec: SensorDef | None = None,
    ) -> None:
        if spec is None:
            spec = INVERTER_FIELDS.get(key) or STATISTIC_FIELDS.get(key)
        super().__init__(
            coordinator,
            key,
            entry,
            name=spec.name,
            unit=spec.unit,
            device_class=spec.device_class,
            state_class=spec.state_class,
            icon=spec.icon,
            scale=spec.scale,
            precision=spec.precision,
        )

    @property
    def native_value(self) -> float | None:
        if self._offline_zero:
            return 0
        if is_pip_profile(self._entry) and self._key == "pgr" and self._coordinator.data.get("pgr_valid") != 1:
            return None
        if self._key != "pv_power":
            if is_mq_profile(self._entry) and self._key.endswith("_native_design_capacity") and self._key not in self._coordinator.data:
                return _cloud_capacity(self._coordinator.data, self._key.split("_", 1)[0])
            return super().native_value
        powers = [
            value
            for key in ("pdc1", "pdc2", "pdc3")
            if isinstance(value := self._coordinator.data.get(key), (int, float))
            and not isinstance(value, bool)
        ]
        return round(float(sum(powers)), 3) if powers else None


class BmsScalarSensor(_SolarSensorBase):
    """Entity for one scalar field of one BMS slot (bms1/bms2/bms3)."""

    def __init__(
        self,
        coordinator: SolarProjectCoordinator,
        slot: int,
        key: str,
        entry: ConfigEntry,
    ) -> None:
        spec = BMS_FIELDS[key]
        self._slot = slot
        self._field = key
        super().__init__(
            coordinator,
            f"bms{slot}_{key}",
            entry,
            name=spec.name.format(n=slot),
            unit=spec.unit,
            device_class=spec.device_class,
            state_class=spec.state_class,
            icon=spec.icon,
            scale=spec.scale,
            precision=spec.precision,
        )

    @property
    def native_value(self) -> float | None:
        if self._offline_zero:
            return 0
        if is_jk_two_probe(self._entry, self._slot) and self._field.startswith("t"):
            source = JK_TWO_PROBE_SOURCES.get(self._field)
            value = self._coordinator.data.get(f"bms{self._slot}_{source}") if source else None
            return round(float(value) * self._scale, self._precision) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        if is_lux_profile(self._entry):
            native = BMS_NATIVE_KEYS.get(self._field, self._field)
            native_key = f"bms{self._slot}_native_{native}"
            if native_key in self._coordinator.data:
                value = self._coordinator.data[native_key]
                return round(float(value), self._precision) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None
            # Older web firmware streams raw BMS data without native states.
            # Its cap is design mAh, so estimate remaining Ah using SOC.
            if self._field == "cap":
                return _cloud_capacity(self._coordinator.data, f"bms{self._slot}", remaining=True)
        if self._field not in ("charging_power", "discharging_power"):
            if is_mq_profile(self._entry) and self._field in BMS_NATIVE_KEYS:
                native = BMS_NATIVE_KEYS[self._field]
                native_key = f"bms{self._slot}_native_{native}"
                if self._field == "cap" and native_key not in self._coordinator.data:
                    return _cloud_capacity(self._coordinator.data, f"bms{self._slot}", remaining=True)
                value = self._coordinator.data.get(native_key)
                return round(float(value), 3) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
            if self._field in BMS_TEMPERATURE_SOURCES:
                source = BMS_TEMPERATURE_SOURCES[self._field]
                value = self._coordinator.data.get(f"bms{self._slot}_{source}")
                return round(float(value) * self._scale, self._precision) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
            return super().native_value
        native_power_key = f"bms{self._slot}_native_power"
        use_native_power = is_mq_profile(self._entry) or (is_lux_profile(self._entry) and native_power_key in self._coordinator.data)
        power_key = native_power_key if use_native_power else f"bms{self._slot}_p"
        power = self._coordinator.data.get(power_key)
        if not isinstance(power, (int, float)) or isinstance(power, bool):
            return None
        if self._field == "discharging_power":
            power = -power
        return round(max(0.0, float(power)), 3)


class BmsCellSensor(_SolarSensorBase):
    """Entity for one BMS cell voltage (created dynamically on first data)."""

    def __init__(
        self,
        coordinator: SolarProjectCoordinator,
        slot: str,
        cell_index: int,
        entry: ConfigEntry,
    ) -> None:
        if cell_index > BMS_MAX_CELLS:
            raise ValueError(f"Cell index {cell_index} exceeds {BMS_MAX_CELLS}")
        if slot.startswith("bms"):
            slot_num = slot[3:]
            slot_key = slot
        else:
            slot_num = slot
            slot_key = f"bms{slot}"
        self._slot = slot_key
        self._cell_index = cell_index
        super().__init__(
            coordinator,
            f"{slot_key}_vcells_{cell_index}",
            entry,
            name=BMS_CELL_DEF.name.format(n=slot_num, i=cell_index),
            unit=BMS_CELL_DEF.unit,
            device_class=BMS_CELL_DEF.device_class,
            state_class=BMS_CELL_DEF.state_class,
            icon=BMS_CELL_DEF.icon,
            scale=BMS_CELL_DEF.scale,
        )


    @property
    def native_value(self) -> float | None:
        if self._offline_zero:
            return 0
        if (is_mq_profile(self._entry) or is_lux_profile(self._entry)) and self._cell_index <= 16:
            native_key = f"{self._slot}_native_cell_voltage_{self._cell_index}"
            if native_key in self._coordinator.data or is_mq_profile(self._entry):
                value = self._coordinator.data.get(native_key)
                return round(float(value), 3) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None
        return super().native_value


class BmsMacSensor(_SolarSensorBase):
    """Entity for one BMS slot's MAC address (text)."""

    _is_numeric = False

    def __init__(
        self,
        coordinator: SolarProjectCoordinator,
        slot: int,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(
            coordinator,
            f"bms{slot}_mac",
            entry,
            name=BMS_MAC_TEXT_DEF.name.format(n=slot),
            unit=None,
            device_class=None,
            state_class=None,
            icon=BMS_MAC_TEXT_DEF.icon,
            scale=1.0,
        )

    @property
    def native_value(self) -> str | None:
        key = self._key.replace("_mac", "_native_mac") if is_mq_profile(self._entry) else self._key
        value = self._coordinator.data.get(key)
        if value is None:
            return None
        return str(value)


class SolarTextSensor(_SolarSensorBase):
    """Read-only string field (inverter type, serial, IPs, device info)."""

    _is_numeric = False

    def __init__(
        self, coordinator: SolarProjectCoordinator, key: str, entry: ConfigEntry,
        *, spec: SensorDef | None = None,
    ) -> None:
        spec = spec or TEXT_FIELDS[key]
        super().__init__(
            coordinator,
            key,
            entry,
            name=spec.name,
            unit=None,
            device_class=None,
            state_class=None,
            icon=spec.icon,
            scale=1.0,
        )

    @property
    def native_value(self) -> str | None:
        key = self._key[3:] if self._key.startswith("mq_") else self._key
        value: Any = self._coordinator.data.get(key)
        if value is None:
            return None
        return str(value)
