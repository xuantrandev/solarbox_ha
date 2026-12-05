"""Native Lux metadata matching the Lux HA firmware reference."""
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from .const import SensorDef

LUX_FIELDS = {
    "lux_uptime": SensorDef("uptime", "s", SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT),
    'lux_vpv1': SensorDef('Ivt PV1 Voltage', 'V', SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT),
    'lux_vpv2': SensorDef('Ivt PV2 Voltage', 'V', SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT),
    'lux_vpv3': SensorDef('Ivt PV3 Voltage', 'V', SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT),
    'lux_ipv1': SensorDef('Ivt PV1 Current', 'A', SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT),
    'lux_ipv2': SensorDef('Ivt PV2 Current', 'A', SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT),
    'lux_ipv3': SensorDef('Ivt PV3 Current', 'A', SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT),
    'lux_ppv1': SensorDef('Ivt PV1 Power', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    'lux_ppv2': SensorDef('Ivt PV2 Power', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    'lux_ppv3': SensorDef('Ivt PV3 Power', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    'lux_ppv': SensorDef('Ivt PV Power', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    'lux_epv1_day': SensorDef('Ivt PV1 Today', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_epv2_day': SensorDef('Ivt PV2 Today', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_epv3_day': SensorDef('Ivt PV3 Today', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_epv_day': SensorDef('Ivt PV Today', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_epv1_total': SensorDef('Ivt PV1 Total', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_epv2_total': SensorDef('Ivt PV2 Total', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_epv3_total': SensorDef('Ivt PV3 Total', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_epv_total': SensorDef('Ivt PV Total', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_vgrid': SensorDef('Ivt Grid Voltage', 'V', SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT),
    'lux_fgrid': SensorDef('Ivt Grid Frequency', 'Hz', SensorDeviceClass.FREQUENCY, SensorStateClass.MEASUREMENT),
    'lux_pgrid': SensorDef('Ivt Grid Power', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    'lux_etouser_day': SensorDef('Ivt Grid Import Today', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_etogrid_day': SensorDef('Ivt Grid Export Today', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_vbat': SensorDef('Ivt Battery Voltage', 'V', SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT),
    'lux_ibat': SensorDef('Ivt Battery Current', 'A', SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT),
    'lux_pbat': SensorDef('Ivt Battery Power', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    'lux_socbat': SensorDef('Ivt Battery SOC', '%', SensorDeviceClass.BATTERY, SensorStateClass.MEASUREMENT),
    'lux_echg_day': SensorDef('Ivt Battery Charge Today', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_edischg_day': SensorDef('Ivt Battery Discharge Today', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_pload': SensorDef('Ivt Load Power', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    'lux_eload_day': SensorDef('Ivt Load Today', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_tac': SensorDef('Ivt AC Temp', '°C', SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT),
    'lux_tdc': SensorDef('Ivt DC Temp', '°C', SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT),
    'lux_tbat': SensorDef('Ivt Battery Temp', '°C', SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT),
    'lux_iinv_rms': SensorDef('Ivt Inverter RMS Current', 'A', SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT),
    'lux_inv_power': SensorDef('Ivt Inverter Power', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    'lux_echg_all': SensorDef('Ivt Battery Charge Total', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_edischg_all': SensorDef('Ivt Battery Discharge Total', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_etouser_all': SensorDef('Ivt Grid Import Total', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_etogrid_all': SensorDef('Ivt Grid Export Total', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_eload_all': SensorDef('Ivt Load Total', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_eloss_day': SensorDef('Ivt Loss Today', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_edirectuse_day': SensorDef('Ivt Direct Use Today', 'kWh', SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    'lux_state': SensorDef('Ivt State'),
    'lux_vgr1': SensorDef('Ivt Vgrid1 (3 pha)', 'V', SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT),
    'lux_vgr2': SensorDef('Ivt Vgrid2 (3 pha)', 'V', SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT),
    'lux_vgr3': SensorDef('Ivt Vgrid3 (3 pha)', 'V', SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT),
    'lux_fgr1': SensorDef('Ivt Fgrid1 (3 pha)', 'Hz', SensorDeviceClass.FREQUENCY, SensorStateClass.MEASUREMENT),
    'lux_fgr2': SensorDef('Ivt Fgrid2 (3 pha)', 'Hz', SensorDeviceClass.FREQUENCY, SensorStateClass.MEASUREMENT),
    'lux_fgr3': SensorDef('Ivt Fgrid3 (3 pha)', 'Hz', SensorDeviceClass.FREQUENCY, SensorStateClass.MEASUREMENT),
    'lux_pgr1': SensorDef('Ivt Pgrid1 (3 pha)', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    'lux_pgr2': SensorDef('Ivt Pgrid2 (3 pha)', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    'lux_pgr3': SensorDef('Ivt Pgrid3 (3 pha)', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    'lux_pl1': SensorDef('Ivt Pload1 (3 pha)', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    'lux_pl2': SensorDef('Ivt Pload2 (3 pha)', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    'lux_pl3': SensorDef('Ivt Pload3 (3 pha)', 'W', SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
}

LUX_BMS_FIELDS = {
    'min_cell_voltage': SensorDef('bms{n} min voltage cell', None, None, SensorStateClass.MEASUREMENT),
    'max_cell_voltage': SensorDef('bms{n} max voltage cell', None, None, SensorStateClass.MEASUREMENT),
    'delta_cell_voltage': SensorDef('bms{n} delta cell voltage', 'V', SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT),
    'average_cell_voltage': SensorDef('bms{n} average cell voltage', 'V', SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT),
    'total_battery_capacity_setting': SensorDef('bms{n} total battery capacity setting', 'Ah', None, SensorStateClass.MEASUREMENT),
    'total_charging_cycle_capacity': SensorDef('bms{n} total charging cycle capacity', 'Ah', None, SensorStateClass.MEASUREMENT),
}

def lux_bms_fields():
    return {f"bms{slot}_lux_{key}": spec._replace(name=spec.name.format(n=slot))
            for slot in (1, 2, 3) for key, spec in LUX_BMS_FIELDS.items()}

def lux_bms_text_fields():
    return {f"bms{slot}_lux_{field}": SensorDef(f"bms{slot} {field.replace('_', ' ')}")
            for slot in (1, 2, 3) for field in ("software_version", "hardware_version")}

def lux_native_keys():
    from .const import BMS_NATIVE_KEYS
    keys = set(LUX_FIELDS) | set(lux_bms_fields()) | set(lux_bms_text_fields())
    keys.update({"lux_inverter_connected", "lux_cloud_connected", "lux_serial", "lux_dongle_sn"})
    for slot in (1, 2, 3):
        fields = set(BMS_NATIVE_KEYS.values()) | {"charging_power", "discharging_power", "charging", "discharging"}
        fields.update(f"cell_voltage_{i}" for i in range(1, 17))
        keys.update(f"bms{slot}_native_{field}" for field in fields)
        keys.add(f"bms{slot}_lux_balancer")
    return keys
