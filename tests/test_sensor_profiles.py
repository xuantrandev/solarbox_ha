"""Run with Home Assistant installed, using the documented isolated Docker command."""
import asyncio
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from custom_components.solarproject import sensor, binary_sensor, config_flow, settings, switch, number, select
from custom_components.solarproject.const import (
    BMS_SLOTS, CONF_SENSOR_PROFILE, DEFAULT_SENSOR_PROFILE,
    INVERTER_FIELDS, MQ_FIELDS, MQ_TEXT_FIELDS, MQ_DONGLE_FIELDS, PROFILE_MQ, PROFILE_MQ_ONLY,
    PROFILE_INVERTER, PROFILE_PIP, PROFILE_LUX, PIP_FIELDS, home_native_keys, is_mq_profile,
)
from custom_components.solarproject.coordinator import SolarProjectCoordinator
from custom_components.solarproject.entity import (
    async_apply_sensor_profile,
)


class SensorProfiles(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.hass = HomeAssistant(self.tmp.name)
        self.entry = SimpleNamespace(data={"device_id": "dg-aabbcc", "server": "http://dongle:8001"}, entry_id="test")
        self.coordinator = SolarProjectCoordinator(self.hass, self.entry.data)

    async def entities(self, profile=None):
        if profile:
            self.entry.data[CONF_SENSOR_PROFILE] = profile
        else:
            self.entry.data.pop(CONF_SENSOR_PROFILE, None)
        entities = []
        with patch.object(sensor, "get_coordinator", return_value=self.coordinator):
            await sensor.async_setup_entry(self.hass, self.entry, entities.extend)
        binary = []
        with patch.object(binary_sensor, "get_coordinator", return_value=self.coordinator):
            await binary_sensor.async_setup_entry(self.hass, self.entry, binary.extend)
        return {e._key: e for e in entities}, {e._key: e for e in binary}

    async def test_jk_two_probe_mapping_and_slot_isolation(self):
        self.entry.data["bms1_temperature_layout"] = "jk_two_probe"
        self.coordinator._process_message({"type": "bmsData", "bmsType": "bms1", "data": {
            "t0": 382, "t1": 255, "t2": -35, "t3": 999, "t4": 888, "t5": 777,
        }})
        entities, _ = await self.entities()
        for field, expected in {"t0": 25.5, "t1": -3.5, "t4": 38.2}.items():
            self.assertEqual(entities[f"bms1_{field}"].native_value, expected)
        for field in ("t2", "t3", "t5"):
            self.assertNotIn(f"bms1_{field}", entities)
            self.assertIn(f"bms2_{field}", entities)
        for value, expected in ((0, 0), (None, None), (True, None)):
            self.coordinator.data["bms1_t1"] = value
            self.assertEqual(entities["bms1_t0"].native_value, expected)
        del self.coordinator.data["bms1_t1"]
        self.assertIsNone(entities["bms1_t0"].native_value)
        restored, _ = await self.entities()
        self.assertEqual(restored["bms1_t0"].unique_id, entities["bms1_t0"].unique_id)
        self.entry.data.pop("bms1_temperature_layout")
        legacy, _ = await self.entities()
        self.assertEqual(legacy["bms1_t0"].native_value, 38.2)
        self.assertIn("bms1_t5", legacy)
        self.entry.data["bms1_temperature_layout"] = "jk_two_probe"
        mq, _ = await self.entities(PROFILE_MQ)
        self.coordinator.data["bms1_native_temperature_sensor_1"] = 27.2
        self.assertEqual(mq["bms1_t0"].native_value, 27.2)
        self.assertIn("bms1_t2", mq)
        self.assertNotIn("bms1_t5", mq)

    async def test_temperature_layout_options_defaults_persistence_and_reload(self):
        options = config_flow.SolarProjectOptionsFlow()
        options.hass = MagicMock()
        options.hass.config_entries.async_reload = AsyncMock()
        with patch.object(config_flow.SolarProjectOptionsFlow, "config_entry", new_callable=PropertyMock, return_value=self.entry):
            form = await options.async_step_init()
            values = form["data_schema"]({"server": "http://dongle:8001"})
            for slot in BMS_SLOTS:
                self.assertEqual(values[f"bms{slot}_temperature_layout"], "existing")
            values["bms1_temperature_layout"] = "jk_two_probe"
            await options.async_step_init(values)
            saved = options.hass.config_entries.async_update_entry.call_args.kwargs["data"]
            self.assertEqual(saved["bms1_temperature_layout"], "jk_two_probe")
            self.assertEqual(saved["bms2_temperature_layout"], "existing")
            self.entry.data = saved
            form = await options.async_step_init()
            self.assertEqual(form["data_schema"]({"server": "http://dongle:8001"})["bms1_temperature_layout"], "jk_two_probe")
            await options.async_step_init({"server": "http://dongle:8001", CONF_SENSOR_PROFILE: PROFILE_MQ})
            self.assertEqual(options.hass.config_entries.async_update_entry.call_args.kwargs["data"]["bms1_temperature_layout"], "jk_two_probe")
            import voluptuous as vol
            with self.assertRaises(vol.Invalid):
                form["data_schema"]({"server": "http://dongle:8001", "bms1_temperature_layout": "invalid"})
        self.assertEqual(options.hass.config_entries.async_reload.await_count, 2)

    async def test_existing_entry_defaults_and_profile_entity_sets(self):
        entities, binary = await self.entities()
        self.assertFalse(is_mq_profile(self.entry))
        self.assertTrue(set(INVERTER_FIELDS) <= entities.keys())
        self.assertFalse(set(MQ_FIELDS) & entities.keys())
        self.assertIn("lux_server_state", binary)
        mq, mq_binary = await self.entities(PROFILE_MQ)
        self.assertTrue(set(MQ_FIELDS) <= mq.keys())
        self.assertFalse(set(INVERTER_FIELDS) & mq.keys())
        self.assertNotIn("lux_server_state", mq_binary)
        self.assertIn("bms3_native_balancing", mq_binary)
        self.assertEqual(mq["wifi_signal"].name, "Dongle WiFi Signal Strength")
        self.assertEqual(entities["bms1_soc"].unique_id, mq["bms1_soc"].unique_id)
        self.assertNotEqual(entities["pdc1"].unique_id, mq["mq_pdc1"].unique_id)
        with patch.object(settings, "get_coordinator") as get:
            settings.setup_controls(self.hass, self.entry, lambda entities: self.fail("MQ controls"), "number", object)
            get.assert_not_called()

    async def test_mq_only_entities_values_and_no_dynamic_bms(self):
        # Replay before platform setup must not discover cells for MQ only.
        self.coordinator._process_message({"type": "bmsData", "bmsType": "bms1", "data": {"vcells": [3300]}})
        entities, binary = await self.entities(PROFILE_MQ_ONLY)
        self.assertTrue(is_mq_profile(self.entry))
        expected = set(MQ_FIELDS) | set(MQ_TEXT_FIELDS) | set(MQ_DONGLE_FIELDS) | {"wifi_signal"}
        expected.update(key for key in sensor.TEXT_FIELDS if key.startswith("device_info_"))
        self.assertEqual(set(entities), expected)
        self.assertEqual(set(binary), {"online"})
        self.assertIsNone(self.coordinator._cell_adder)
        self.coordinator._process_message({"type": "ivtdata", "data": {
            "pdc1": 800, "pbat": -750, "bcur": -15, "pvtd": 1234, "pvall": 98.765,
            "status_text": "Charging", "vbat": 50,
        }})
        for key, value in {"mq_pdc1": 800, "mq_pbat": 750, "mq_bcur": 15,
                           "mq_pvtd": 1.234, "mq_pvall": 98.765, "mq_vbat": 50}.items():
            self.assertEqual(entities[key].native_value, value)
        self.assertEqual(entities["mq_status_text"].native_value, "Charging")
        self.assertEqual(entities["mq_pvtd"].native_unit_of_measurement, "kWh")
        self.coordinator._process_message({"type": "homeSensorData", "deviceId": "dg-aabbcc", "data": {
            "mq_native_pv_power": 800.24, "mq_native_battery_power": 750.8,
            "dongle_temperature": 38.5, "dongle_uptime": 900,
            "bms1_native_cell_voltage_1": 3.28,
        }})
        self.coordinator._process_message({"type": "bmsData", "data": {"vcells": [3300, 3310]}})
        await asyncio.sleep(0)
        self.assertIsNone(self.coordinator._cell_adder)
        for key, value in {"mq_pdc1": 800.24, "mq_pbat": 750.8,
                           "dongle_temperature": 38.5, "dongle_uptime": 900}.items():
            self.assertEqual(entities[key].native_value, value)
        self.assertEqual(entities["wifi_signal"].name, "Dongle WiFi Signal Strength")
        with patch.object(settings, "get_coordinator") as get:
            for platform in ("number", "select", "switch"):
                settings.setup_controls(self.hass, self.entry, self.fail, platform, object)
            get.assert_not_called()
        for module in (switch, number, select):
            with patch.object(module, "get_coordinator", return_value=self.coordinator, create=True):
                await module.async_setup_entry(self.hass, self.entry, lambda values: self.assertEqual(list(values), []))
        mq, _ = await self.entities(PROFILE_MQ)
        for key in expected:
            self.assertEqual(entities[key].unique_id, mq[key].unique_id)

    async def test_inverter_temperatures_match_webapp_and_preserve_identities(self):
        entities, _ = await self.entities(PROFILE_INVERTER)
        for slot in BMS_SLOTS:
            self.assertNotIn(f"bms{slot}_t5", entities)
            self.assertIsNone(entities[f"bms{slot}_t4"].native_value)
        # Captured BMS 2 payload: raw t3 repeats MOS; absent extra probes are zero.
        self.coordinator._process_message({"type": "bmsData", "bmsType": "bms2", "data": {
            "t0": 427, "t1": 366, "t2": 353, "t3": 427, "t4": 0, "t5": 0,
        }})
        for key, name, expected in (
            ("t0", "temperature sensor 1", 36.6),
            ("t1", "temperature sensor 2", 35.3),
            ("t2", "temperature sensor 3", 0),
            ("t3", "temperature sensor 4", 0),
            ("t4", "power tube temperature", 42.7),
        ):
            entity = entities[f"bms2_{key}"]
            self.assertEqual(entity.native_value, expected)
            self.assertEqual(entity.name, f"bms2 {name}")
            self.assertEqual(entity.unique_id, f"solarproject_dg-aabbcc_bms2_{key}")
        self.assertIsNone(entities["bms1_t4"].native_value)
        # All four probes remain distinct; legitimate zero/negative readings survive.
        self.coordinator._process_message({"type": "bmsData", "bmsType": "bms1", "data": {
            "t0": 386, "t1": -50, "t2": 0, "t3": 999, "t4": 356, "t5": 378,
        }})
        self.assertEqual([entities[f"bms1_t{i}"].native_value for i in range(5)],
                         [-5, 0, 35.6, 37.8, 38.6])
        self.coordinator._process_message({"type": "bmsData", "bmsType": "bms3", "data": {"t0": True}})
        self.assertIsNone(entities["bms3_t4"].native_value)

    async def test_retired_temperature_registry_preserves_user_choices(self):
        for profile in (PROFILE_INVERTER, PROFILE_MQ, PROFILE_MQ_ONLY, PROFILE_PIP):
            self.entry.data[CONF_SENSOR_PROFILE] = profile
            entries = [SimpleNamespace(
                platform="solarproject", domain="sensor", unique_id=f"solarproject_dg-aabbcc_bms{slot}_t5",
                original_name=f"bms{slot} temperature sensor 5", entity_id=f"sensor.old_probe_{slot}",
                disabled_by=disabled,
            ) for slot, disabled in (
                (1, None), (2, er.RegistryEntryDisabler.USER), (3, er.RegistryEntryDisabler.INTEGRATION),
            )]
            registry = MagicMock()
            with patch("custom_components.solarproject.entity.entity_registry.async_get", return_value=registry), \
                 patch("custom_components.solarproject.entity.entity_registry.async_entries_for_config_entry", return_value=entries):
                async_apply_sensor_profile(self.hass, self.entry, self.coordinator)
            registry.async_update_entity.assert_called_once_with(
                "sensor.old_probe_1", disabled_by=er.RegistryEntryDisabler.INTEGRATION,
            )
            registry.async_remove.assert_not_called()

    async def test_mq_only_registry_transitions(self):
        for source in (PROFILE_MQ, PROFILE_INVERTER):
            for target in (PROFILE_MQ_ONLY, source):
                self.entry.data[CONF_SENSOR_PROFILE] = target
                bms_disabled = None if target == PROFILE_MQ_ONLY else er.RegistryEntryDisabler.INTEGRATION
                entries = [SimpleNamespace(
                    platform="solarproject", domain=domain, unique_id=f"solarproject_dg-aabbcc_{key}",
                    original_name=name, entity_id=f"{domain}.test_{key}", disabled_by=bms_disabled,
                ) for domain, key, name in (
                    ("sensor", "bms1_soc", "bms1 state of charge"),
                    ("sensor", "bms1_vcells_1", "bms1 cell voltage 1"),
                    ("binary_sensor", "bms1_connected", "bms1 online status"),
                    ("switch", "bms1_chg", "bms1 charging"),
                )]
                entries.append(SimpleNamespace(
                    platform="solarproject", domain="sensor", unique_id="solarproject_dg-aabbcc_bms2_soc",
                    original_name="bms2 state of charge", entity_id="sensor.user_disabled", disabled_by=er.RegistryEntryDisabler.USER,
                ))
                registry = MagicMock()
                with patch("custom_components.solarproject.entity.entity_registry.async_get", return_value=registry), patch(
                    "custom_components.solarproject.entity.entity_registry.async_entries_for_config_entry", return_value=entries
                ):
                    async_apply_sensor_profile(self.hass, self.entry, self.coordinator)
                self.assertEqual(registry.async_update_entity.call_count, 4)
                disabled = er.RegistryEntryDisabler.INTEGRATION if target == PROFILE_MQ_ONLY else None
                for entry in entries[:4]:
                    registry.async_update_entity.assert_any_call(entry.entity_id, disabled_by=disabled)

    async def test_mq_only_setup_and_options(self):
        self.assertEqual(config_flow._profile_selector().config["options"], [PROFILE_INVERTER, PROFILE_MQ, PROFILE_MQ_ONLY, PROFILE_PIP, PROFILE_LUX])
        flow = config_flow.SolarProjectConfigFlow()
        flow.hass = self.hass
        with patch.object(flow, "async_set_unique_id", new_callable=AsyncMock), patch.object(flow, "_abort_if_unique_id_configured"), patch.object(
            config_flow, "_validate_connection", new_callable=AsyncMock
        ):
            result = await flow.async_step_user({"server": "http://dongle:8001", "device_id": "dg-aabbcc", CONF_SENSOR_PROFILE: PROFILE_MQ_ONLY})
        self.assertEqual(result["data"][CONF_SENSOR_PROFILE], PROFILE_MQ_ONLY)
        self.entry.data[CONF_SENSOR_PROFILE] = PROFILE_MQ_ONLY
        options = config_flow.SolarProjectOptionsFlow()
        options.hass = MagicMock()
        options.hass.config_entries.async_reload = AsyncMock()
        with patch.object(config_flow.SolarProjectOptionsFlow, "config_entry", new_callable=PropertyMock, return_value=self.entry):
            form = await options.async_step_init()
            self.assertEqual(form["data_schema"]({"server": "http://dongle:8001"})[CONF_SENSOR_PROFILE], PROFILE_MQ_ONLY)
            await options.async_step_init({"server": "http://dongle:8001", CONF_SENSOR_PROFILE: PROFILE_MQ_ONLY})
        self.assertEqual(options.hass.config_entries.async_update_entry.call_args.kwargs["data"][CONF_SENSOR_PROFILE], PROFILE_MQ_ONLY)
        options.hass.config_entries.async_reload.assert_awaited_once_with("test")

    async def test_pip_profile(self):
        entities, binary = await self.entities(PROFILE_PIP)
        self.assertEqual(set(binary), {"online"})
        self.assertTrue(set(PIP_FIELDS) <= set(entities))
        self.assertFalse(any(key.startswith("bms") for key in entities))
        self.assertIsNone(self.coordinator._cell_adder)
        self.coordinator._process_message({"type": "ivtdata", "data": {
            "mxchg": 600, "mxdchg": 1000, "pbat": -750, "bcur": -15,
            "pvtd": 1234, "pgr": 900, "pgr_valid": 1, "pdc1": 800,
        }})
        for key, expected in {"pip_mxchg": 60, "pip_mxdchg": 100, "pbat": 750,
                              "bcur": 15, "pvtd": 1.234, "pgr": 900, "pv_power": 800}.items():
            self.assertAlmostEqual(entities[key].native_value, expected)
        self.assertEqual(entities["pip_mxchg"].native_unit_of_measurement, "A")
        self.coordinator._process_message({"type": "ivtdata", "data": {"pgr_valid": 0}})
        self.assertIsNone(entities["pgr"].native_value)
        with patch.object(settings, "get_coordinator") as get:
            settings.setup_controls(self.hass, self.entry, lambda entities: self.fail("PIP controls"), "number", object)
            get.assert_not_called()

    async def test_pip_registry_profile_switch(self):
        entries = [SimpleNamespace(
            platform="solarproject", domain="sensor", unique_id=f"solarproject_dg-aabbcc_{key}",
            original_name=name, entity_id=f"sensor.test_{key}", disabled_by=disabled,
        ) for key, name, disabled in (
            ("pip_mxchg", "Ivt Max Charge Current", er.RegistryEntryDisabler.INTEGRATION),
            ("mxchg", "Ivt Max Charge Power", None),
            ("bms1_soc", "bms1 state of charge", None),
            ("pdc1", "Ivt PV1 Power", None),
            ("pip_mxdchg", "Ivt Max Discharge Current", er.RegistryEntryDisabler.USER),
        )]
        self.entry.data[CONF_SENSOR_PROFILE] = PROFILE_PIP
        registry = MagicMock()
        with patch("custom_components.solarproject.entity.entity_registry.async_get", return_value=registry), patch(
            "custom_components.solarproject.entity.entity_registry.async_entries_for_config_entry", return_value=entries
        ):
            async_apply_sensor_profile(self.hass, self.entry, self.coordinator)
        self.assertEqual(registry.async_update_entity.call_count, 3)
        registry.async_update_entity.assert_any_call("sensor.test_pip_mxchg", disabled_by=None)
        registry.async_update_entity.assert_any_call("sensor.test_mxchg", disabled_by=er.RegistryEntryDisabler.INTEGRATION)
        registry.async_update_entity.assert_any_call("sensor.test_bms1_soc", disabled_by=er.RegistryEntryDisabler.INTEGRATION)

    async def test_mq_units_signs_text_and_unknown_values(self):
        entities, _ = await self.entities(PROFILE_MQ)
        self.coordinator._process_message({"type": "deviceStatus", "status": "online"})
        self.assertIsNone(entities["mq_bcur"].native_value)
        self.coordinator._process_message({"type": "ivtdata", "datatype": "invtlive", "data": {
            "vdc1": 80, "idc1": 10, "pdc1": 800, "vbat": 50, "bcur": -15,
            "pbat": -750, "pvtd": 1234, "status_text": "Đang Sạc", "efficiency": 93.75,
        }})
        self.coordinator._process_message({"type": "ivtdata", "datatype": "invtstatis", "data": {"pvall": 98.765, "dctemp": 32}})
        for key, expected in {"mq_idc1": 10, "mq_bcur": 15, "mq_pbat": 750, "mq_pvtd": 1.234, "mq_pvall": 98.765, "mq_dctemp": 32}.items():
            self.assertAlmostEqual(entities[key].native_value, expected)
        self.assertEqual(entities["mq_status_text"].native_value, "Đang Sạc")
        self.assertEqual(entities["mq_pvtd"].native_unit_of_measurement, "kWh")
        self.assertEqual(entities["mq_pvtd"].state_class, "total_increasing")
        self.assertIsNone(entities["bms1_native_design_capacity"].native_value)
        self.coordinator._process_message({"type": "homeSensorData", "deviceId": "dg-aabbcc", "data": {
            "mq_native_pv_power": 800.24, "mq_native_battery_power": 750.8,
        }})
        self.assertEqual(entities["mq_pdc1"].native_value, 800.24)
        self.assertEqual(entities["mq_pbat"].native_value, 750.8)

    async def test_mq_cloud_capacity_matches_webapp(self):
        entities, _ = await self.entities(PROFILE_MQ)
        self.coordinator._set_online(True)
        total = entities["bms1_native_design_capacity"]
        remaining = entities["bms1_cap"]
        self.assertIsNone(total.native_value)
        self.assertIsNone(remaining.native_value)
        self.coordinator._process_message({"type": "bmsData", "bmsType": "bms1", "data": {
            "cap": 280500, "soc": 75, "soh": 90,
        }})
        self.assertEqual(total.native_value, 280.5)
        self.assertEqual(remaining.native_value, 210.375)
        # Slots remain independent, and remaining capacity does not apply SOH.
        self.assertIsNone(entities["bms2_cap"].native_value)
        for soc, expected in ((0, 0), (100, 280.5), (-1, 0), (101, 280.5)):
            self.coordinator.data["bms1_soc"] = soc
            self.assertEqual(remaining.native_value, expected)
        for invalid in (None, True, "75", float("nan"), float("inf")):
            self.coordinator.data["bms1_soc"] = invalid
            self.assertIsNone(remaining.native_value)
        self.coordinator.data["bms1_soc"] = 75
        for invalid in (None, True, "280500", -1, float("nan"), float("inf")):
            self.coordinator.data["bms1_cap"] = invalid
            self.assertIsNone(total.native_value)
            self.assertIsNone(remaining.native_value)
        self.coordinator.data["bms1_cap"] = 0
        self.assertEqual(total.native_value, 0)
        self.assertEqual(remaining.native_value, 0)
        self.coordinator.data["bms1_cap"] = 280500
        self.coordinator._process_message({"type": "homeSensorData", "deviceId": "dg-aabbcc", "data": {
            "bms1_native_design_capacity": 300, "bms1_native_capacity_remaining": 200,
        }})
        self.assertEqual(total.native_value, 300)
        self.assertEqual(remaining.native_value, 200)
        # Explicit native unknowns must not be replaced by cached cloud values.
        self.coordinator._process_message({"type": "homeSensorData", "deviceId": "dg-aabbcc", "data": {
            "bms1_native_design_capacity": None, "bms1_native_capacity_remaining": None,
        }})
        self.assertIsNone(total.native_value)
        self.assertIsNone(remaining.native_value)
        self.coordinator._set_online(False)
        self.assertEqual(total.native_value, 0)
        self.assertEqual(remaining.native_value, 0)

    async def test_native_values_cells_and_foreign_device_rejection(self):
        entities, binary = await self.entities(PROFILE_MQ)
        self.coordinator._process_message({"type": "deviceStatus", "status": "online"})
        payload = {"type": "homeSensorData", "deviceId": "dg-other", "data": {
            "bms1_native_design_capacity": 280.5, "bms1_native_cell_resistance_1": 0.003,
            "bms1_native_software_version": "v1", "bms1_native_balancing": True,
            "bms1_native_average_cell_voltage": 3.2876,
            "dongle_uptime": 900, "pdc1": 123456,
            "bms1_native_total_voltage": 52.55, "bms1_native_capacity_remaining": 160.5,
            "bms1_native_temperature_sensor_1": 25.5, "bms1_native_mosfet_temperature": 38.2,
            "bms1_native_cell_voltage_1": 3.279, "bms1_native_cell_voltage_2": 3.3,
            "bms1_native_charging": True, "bms1_native_discharging": False,
            "bms1_native_mac": "11:22:33:44:55:66",
        }}
        self.coordinator._process_message(payload)
        self.assertIsNone(entities["bms1_native_design_capacity"].native_value)
        payload["deviceId"] = "dg-aabbcc"
        self.coordinator._process_message(payload)
        self.assertEqual(entities["bms1_native_design_capacity"].native_value, 280.5)
        self.assertEqual(entities["bms1_native_cell_resistance_1"].native_value, 0.003)
        self.assertEqual(entities["bms1_native_software_version"].native_value, "v1")
        self.assertTrue(binary["bms1_native_balancing"].is_on)
        self.assertEqual(entities["bms1_native_average_cell_voltage"].native_value, 3.2876)
        self.assertNotIn("pdc1", self.coordinator.data)
        # Exercise the actual dynamic-cell callback and scaling.
        self.coordinator._process_message({"type": "bmsData", "bmsType": "bms1", "data": {"vbat": 525, "vcells": [3279, 3300]}})
        await asyncio.sleep(0)
        self.assertEqual(entities["bms1_vbat"].native_value, 52.55)
        self.assertEqual(entities["bms1_cap"].native_value, 160.5)
        self.assertEqual(entities["bms1_t0"].native_value, 25.5)
        self.assertEqual(entities["bms1_t4"].native_value, 38.2)
        self.assertEqual(entities["bms1_mac"].native_value, "11:22:33:44:55:66")
        self.assertTrue(binary["bms1_chg"].is_on)
        self.assertFalse(binary["bms1_dischg"].is_on)
        cell = sensor.BmsCellSensor(self.coordinator, "bms1", 1, self.entry)
        self.assertEqual(cell.native_value, 3.279)
        payload["data"] = {"bms1_native_total_voltage": None}
        self.coordinator._process_message(payload)
        self.assertIsNone(entities["bms1_vbat"].native_value)

    async def test_mq_offline_zero_and_recovery(self):
        for profile in (PROFILE_MQ_ONLY, PROFILE_MQ):
            with self.subTest(profile=profile):
                self.coordinator.data.clear()
                self.coordinator._set_online(False)
                entities, binary = await self.entities(profile)
                if profile == PROFILE_MQ:
                    # Both native cells and the raw fallback above cell 16.
                    for index in (1, 17):
                        cell = sensor.BmsCellSensor(self.coordinator, "bms1", index, self.entry)
                        entities[cell._key] = cell
                numeric = {key: entity for key, entity in entities.items()
                           if not isinstance(entity, (sensor.SolarTextSensor, sensor.BmsMacSensor))}
                texts = {key: entity for key, entity in entities.items() if key not in numeric}
                for entity in numeric.values():
                    self.assertTrue(entity.available)
                    self.assertEqual(entity.native_value, 0)
                for entity in texts.values():
                    self.assertFalse(entity.available)
                    self.assertIsNone(entity.native_value)
                self.assertTrue(binary["online"].available)
                self.assertFalse(binary["online"].is_on)

                self.coordinator._process_message({"type": "deviceStatus", "status": "online"})
                for entity in numeric.values():
                    self.assertTrue(entity.available)
                    self.assertIsNone(entity.native_value)
                # Populate every field, including raw, native, derived and text paths.
                self.coordinator.data.update({key: 12.3456 for key in entities})
                self.coordinator.data.update({key: 12.3456 for key in home_native_keys()})
                self.coordinator.data.update({
                    "pdc1": 123, "pbat": -45, "bcur": -2, "pvtd": 1234,
                    "pvall": 98.765, "status_text": "Charging",
                    "bms1_native_power": -56.789, "wifi_signal": -65,
                })
                online_values = {key: entity.native_value for key, entity in entities.items()}
                cached = dict(self.coordinator.data)
                self.assertEqual(online_values["mq_pvtd"], 1.234)
                self.assertEqual(online_values["mq_pdc1"], 12.346)
                self.assertEqual(online_values["mq_bcur"], 2)
                if profile == PROFILE_MQ:
                    self.assertEqual(online_values["bms1_discharging_power"], 56.789)
                    self.assertEqual(online_values["bms1_vcells_1"], 12.346)
                    self.assertEqual(online_values["bms1_vcells_17"], 0.012)

                # Explicit device offline and transport disconnect use the same state helper.
                for disconnect in (
                    lambda: self.coordinator._process_message({"type": "deviceStatus", "status": "offline"}),
                    lambda: self.coordinator._set_online(False),
                ):
                    disconnect()
                    for key, entity in numeric.items():
                        self.assertTrue(entity.available, key)
                        self.assertEqual(entity.native_value, 0, key)
                    for key, entity in texts.items():
                        self.assertFalse(entity.available, key)
                        self.assertEqual(entity.native_value, online_values[key], key)
                    for key, entity in binary.items():
                        self.assertEqual(entity.available, key == "online", key)
                    self.assertFalse(binary["online"].is_on)
                    self.assertEqual(self.coordinator.data, cached)
                    self.coordinator._process_message({"type": "deviceStatus", "status": "online"})
                    for key, entity in entities.items():
                        self.assertTrue(entity.available, key)
                        self.assertEqual(entity.native_value, online_values[key], key)

    async def test_inverter_offline_availability_unchanged(self):
        entities, _ = await self.entities(PROFILE_INVERTER)
        cell = sensor.BmsCellSensor(self.coordinator, "bms1", 1, self.entry)
        entities[cell._key] = cell
        self.coordinator.data.update({"pdc1": 123, "bms1_p": -45, "bms1_vcells_1": 3300})
        self.coordinator._set_online(True)
        values = {key: entity.native_value for key, entity in entities.items()}
        self.coordinator._set_online(False)
        for key, entity in entities.items():
            self.assertFalse(entity.available, key)
            self.assertEqual(entity.native_value, values[key], key)

    async def test_reference_sensor_name_parity(self):
        reference = Path("/firmware/release_mqjkha.yaml")
        if not reference.exists():
            self.skipTest("Mount solardongle at /firmware for reference parity")
        # Sensor and text_sensor sections end at binary_sensor/switch controls.
        text = reference.read_text()
        text = text[text.index("mq_uart:"):text.index("switch:")]
        expected = set(re.findall(r'name: "([^"\n]+)"', text))
        # MAC address template definitions are in this span; include them too.
        expected = {name.replace("${bms1name}", "bms1").replace("${bms2name}", "bms2") for name in expected}
        # MPPT ID is commented out in the reference.
        expected.discard("MPPT ID")
        entities, binary = await self.entities(PROFILE_MQ)
        names = {entity.name for entity in [*entities.values(), *binary.values()]}
        names.update(f"bms{slot} cell voltage {i}" for slot in BMS_SLOTS for i in range(1, 17))
        self.assertEqual(expected - names, set())

    async def test_native_schema_alignment_and_early_cell_replay(self):
        import yaml
        source = Path("/firmware/platform/mq_home_sensors.yaml")
        if not source.exists():
            self.skipTest("Mount solardongle at /firmware")
        package = yaml.safe_load(source.read_text())
        bindings = package["local_ws"]["home_sensors"]
        self.assertEqual({binding["key"] for binding in bindings}, home_native_keys())
        self.assertEqual(len(bindings), len(home_native_keys()))
        # Native replay may arrive before HA has registered the sensor platform.
        self.coordinator._process_message({"type": "homeSensorData", "deviceId": "dg-aabbcc", "data": {
            "bms1_native_cell_voltage_1": 3.28, "bms1_native_cell_voltage_2": 3.29,
        }})
        created = []
        async def add(slot, indices):
            created.append((slot, indices))
        self.coordinator.register_cell_adder(add)
        await asyncio.sleep(0)
        self.assertEqual(created, [("bms1", [1, 2])])

    async def test_profile_registry_switch_and_user_disabled_preservation(self):
        def registered(key, name, disabled=None):
            return SimpleNamespace(platform="solarproject", domain="sensor", unique_id=f"solarproject_dg-aabbcc_{key}", original_name=name,
                                   entity_id=f"sensor.test_{key}", disabled_by=disabled)
        inv = registered("pdc1", "Ivt PV1 Power")
        mq = registered("mq_pdc1", "MQ PV Power", er.RegistryEntryDisabler.INTEGRATION)
        user = registered("mq_vdc1", "MQ PV Voltage", er.RegistryEntryDisabler.USER)
        common = registered("bms1_soc", "bms1 state of charge")
        registry = MagicMock()
        self.entry.data[CONF_SENSOR_PROFILE] = PROFILE_MQ
        with patch("custom_components.solarproject.entity.entity_registry.async_get", return_value=registry), patch(
            "custom_components.solarproject.entity.entity_registry.async_entries_for_config_entry", return_value=[inv, mq, user, common]
        ):
            async_apply_sensor_profile(self.hass, self.entry, self.coordinator)
        calls = registry.async_update_entity.call_args_list
        self.assertEqual(len(calls), 2)
        registry.async_update_entity.assert_any_call(inv.entity_id, disabled_by=er.RegistryEntryDisabler.INTEGRATION)
        registry.async_update_entity.assert_any_call(mq.entity_id, disabled_by=None)
        inv.disabled_by = er.RegistryEntryDisabler.INTEGRATION
        mq.disabled_by = None
        self.entry.data[CONF_SENSOR_PROFILE] = PROFILE_INVERTER
        registry.reset_mock()
        with patch("custom_components.solarproject.entity.entity_registry.async_get", return_value=registry), patch(
            "custom_components.solarproject.entity.entity_registry.async_entries_for_config_entry", return_value=[inv, mq, user, common]
        ):
            async_apply_sensor_profile(self.hass, self.entry, self.coordinator)
        registry.async_update_entity.assert_any_call(inv.entity_id, disabled_by=None)
        registry.async_update_entity.assert_any_call(mq.entity_id, disabled_by=er.RegistryEntryDisabler.INTEGRATION)
        self.assertEqual(registry.async_update_entity.call_count, 2)

    async def test_setup_and_options_profile_persistence(self):
        flow = config_flow.SolarProjectConfigFlow()
        flow.hass = self.hass
        with patch.object(flow, "async_set_unique_id", new_callable=AsyncMock), patch.object(flow, "_abort_if_unique_id_configured"), patch.object(
            config_flow, "_validate_connection", new_callable=AsyncMock
        ):
            result = await flow.async_step_user({"server": "http://dongle:8001", "device_id": "dg-aabbcc", CONF_SENSOR_PROFILE: PROFILE_MQ})
        self.assertEqual(result["data"][CONF_SENSOR_PROFILE], PROFILE_MQ)
        options = config_flow.SolarProjectOptionsFlow()
        options.hass = MagicMock()
        options.hass.config_entries.async_reload = AsyncMock()
        with patch.object(config_flow.SolarProjectOptionsFlow, "config_entry", new_callable=PropertyMock, return_value=self.entry):
            form = await options.async_step_init()
            validated = form["data_schema"]({"server": "http://dongle:8001"})
            self.assertEqual(validated[CONF_SENSOR_PROFILE], DEFAULT_SENSOR_PROFILE)
            await options.async_step_init({"server": "http://dongle:8001", CONF_SENSOR_PROFILE: PROFILE_MQ})
        data = options.hass.config_entries.async_update_entry.call_args.kwargs["data"]
        self.assertEqual(data[CONF_SENSOR_PROFILE], PROFILE_MQ)
        options.hass.config_entries.async_reload.assert_awaited_once_with("test")


if __name__ == "__main__":
    unittest.main()
