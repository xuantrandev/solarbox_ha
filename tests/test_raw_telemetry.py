"""Raw-only telemetry through production HA entities; run in an isolated HA image."""

import asyncio
import copy
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from custom_components.solarproject import binary_sensor, sensor
from custom_components.solarproject.const import PROFILE_INVERTER, PROFILE_LUX
from custom_components.solarproject.coordinator import SolarProjectCoordinator
from custom_components.solarproject.lux import LUX_FIELDS
from homeassistant.core import HomeAssistant

ID = "dg-aabbcc"


def raw_registers():
    # Inputs deliberately distinguish native HA formulas from web JSON totals.
    return {
        str(i): v
        for i, v in {
            0: 16,
            1: 3857,
            2: 4000,
            3: 0,
            4: 512,
            5: 73,
            7: 1000,
            8: 2000,
            9: 0,
            10: 0,
            11: 512,
            12: 2305,
            13: 0,
            14: 0,
            15: 5001,
            16: 3000,
            17: 100,
            18: 1234,
            24: 250,
            26: 10,
            27: 500,
            28: 100,
            29: 200,
            30: 30,
            31: 250,
            32: 10,
            33: 50,
            34: 20,
            35: 40,
            36: 10,
            37: 30,
            40: 100,
            41: 1,
            42: 200,
            43: 0,
            44: 300,
            45: 0,
            46: 400,
            47: 0,
            48: 50,
            49: 0,
            50: 100,
            51: 0,
            52: 200,
            53: 0,
            54: 300,
            55: 0,
            56: 100,
            57: 0,
            58: 200,
            59: 0,
            65: 31,
            66: 32,
            67: 33,
            129: 0,
            130: 0,
            153: 99,
            180: 0,
            181: 0,
            182: 0,
            183: 0,
            184: 0,
            185: 0,
            186: 0,
            187: 0,
        }.items()
    }


class RawTelemetry(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.hass = HomeAssistant(self.tmp.name)
        self.entry = SimpleNamespace(
            data={
                "device_id": ID,
                "server": "http://dongle:8001",
                "sensor_profile": PROFILE_LUX,
            },
            entry_id="raw",
        )
        self.coordinator = SolarProjectCoordinator(self.hass, self.entry.data)
        self.entities = []
        with patch.object(sensor, "get_coordinator", return_value=self.coordinator):
            await sensor.async_setup_entry(self.hass, self.entry, self.entities.extend)
        with patch.object(
            binary_sensor, "get_coordinator", return_value=self.coordinator
        ):
            await binary_sensor.async_setup_entry(
                self.hass, self.entry, self.entities.extend
            )

    def live(self, data, device=ID):
        self.coordinator._process_message(
            {
                "type": "ivtdata",
                "deviceId": device,
                "datatype": "invtlive",
                "data": data,
            }
        )

    def bms(self, slot, data):
        self.coordinator._process_message(
            {"type": "bmsData", "deviceId": ID, "bmsType": slot, "data": data}
        )

    def value(self, key):
        entity = next(e for e in self.entities if e._key == key)
        return (
            entity.native_value
            if isinstance(entity, sensor.SensorEntity)
            else entity.is_on
        )

    async def test_precise_lux_entities_and_reference_formulas(self):
        self.live(
            {
                "source": {
                    "v1": True,
                    "registers": raw_registers(),
                    "connected": True,
                    "cloud_connected": False,
                    "serial": "1234567890",
                    "dongle_sn": "ABCDEFGHIJ",
                    "uptime_s": 120,
                }
            }
        )
        self.assertTrue(set(LUX_FIELDS) <= self.coordinator.data.keys())
        expected = {
            "lux_vpv1": 385,
            "lux_ipv1": round(10000 / 3857, 3),
            "lux_ipv3": 0,
            "lux_ppv": 3000,
            "lux_epv_day": 33,
            "lux_epv1_total": 6563.6,
            "lux_epv_total": 6613.6,
            "lux_vgrid": 230.5,
            "lux_fgrid": 50.01,
            "lux_pbat": -512,
            "lux_ibat": -10,
            "lux_socbat": 73,
            "lux_pload": 3640,
            "lux_eload_day": 30,
            "lux_eloss_day": -2,
            "lux_edirectuse_day": 27,
            "lux_inv_power": 3250,
            "lux_iinv_rms": 12.34,
            "lux_eload_all": 75,
            "lux_tbat": 33,
            "lux_state": 16,
            "lux_uptime": 120,
        }
        for key, value in expected.items():
            self.assertEqual(self.value(key), value, key)
        self.assertIsNone(self.value("lux_pl2"))
        # Rounded web packets must not replace precise local register readings.
        self.live({"fgr": 50.0, "vgr": 230, "pbat": 512, "pl": 9999})
        self.assertEqual(self.value("lux_fgrid"), 50.01)
        self.assertEqual(self.value("lux_pbat"), -512)
        self.live(
            {
                "source": {
                    "v1": True,
                    "registers": {"4": 0, "10": 0, "11": 0},
                    "connected": False,
                }
            }
        )
        self.assertIsNone(self.value("lux_ibat"))
        self.assertIsNone(self.value("lux_fgrid"))
        self.assertEqual(self.value("lux_vbat"), 0)

    async def test_three_phase_reference(self):
        registers = raw_registers()
        registers.update(
            {
                "13": 2310,
                "14": 2320,
                "180": 200,
                "181": 300,
                "182": 20,
                "183": 30,
                "184": 10,
                "185": 20,
                "186": 100,
                "187": 150,
                "129": 25,
                "130": 35,
            }
        )
        self.live({"source": {"v1": True, "registers": registers}})
        for key, expected in {
            "lux_vgr2": 231,
            "lux_fgr3": 50.01,
            "lux_pgr2": 90,
            "lux_pgr3": 130,
            "lux_pl1": 3739,
            "lux_pl2": 295,
            "lux_pl3": 435,
        }.items():
            self.assertEqual(self.value(key), expected, key)

    async def test_firmware_jk_raw_only_cells(self):
        # Synthetic frames emitted by the production JK decoder/raw helpers:
        # firmware/tests/test_jk_raw_sources_host.py --fixture-output <fixture>
        frames = json.loads((Path(__file__).parent / "fixtures/jk_raw_bms.json").read_text())
        for frame in frames:
            count = len(frame["vcells"])
            for slot in ("bms1", "bms2", "bms3"):
                self.bms(slot, frame)
            await asyncio.sleep(0)
            for slot in ("bms1", "bms2", "bms3"):
                self.assertEqual(self.coordinator.data[f"{slot}_cell_count"], count)
                self.assertEqual(self.value(f"{slot}_vbat"), 53.201)
                self.assertEqual(self.value(f"{slot}_cur"), -2.345)
                for i in range(1, 17):
                    expected = round((3300 + i) / 1000, 3) if i <= count else None
                    self.assertEqual(self.value(f"{slot}_vcells_{i}"), expected)
        # Explicit missing precise observations must not silently use vcells.
        missing = copy.deepcopy(frames[-1])
        missing["source"]["c1"] = None
        self.bms("bms1", missing)
        self.assertIsNone(self.value("bms1_vcells_1"))
        self.bms("bms1", frames[-1])
        self.assertEqual(self.value("bms1_vcells_1"), 3.301)

    async def test_three_bms_sources_precision_and_cells(self):
        for n in (1, 2, 3):
            self.bms(
                f"pack{n}",
                {
                    "vbat": 512,
                    "cur": -23,
                    "p": -120,
                    "soc": 70,
                    "cap": 100000,
                    "vcells": [3301, 3302, 3303],
                    "source": {
                        "v1": True,
                        "v": 51.234,
                        "i": -2.345,
                        "p": -120.142,
                        "soc": 70,
                        "rem": 76.234,
                        "cycles": 12,
                        "mos": 35.2,
                        "t1": 25.1,
                        "t2": 26.2,
                        "t3": 27.3,
                        "t4": 28.4,
                        "c1": 3.301,
                        "c2": 3.302,
                        "c3": 3.303,
                        "min": 1,
                        "max": 3,
                        "delta": 0.002,
                        "avg": 3.302,
                        "cap": 100,
                        "cycle_ah": 2345.678,
                        "chg": 1,
                        "dischg": 0,
                        "bal": 1,
                        "sw": "v1.2",
                        "hw": "v3",
                    },
                },
            )
        await asyncio.sleep(0)
        for n in (1, 2, 3):
            for field, expected in {
                "vbat": 51.234,
                "cur": -2.345,
                "p": -120.142,
                "cap": 76.234,
                "charging_power": 0,
                "discharging_power": 120.142,
                "t0": 25.1,
                "t1": 26.2,
                "t2": 27.3,
                "t3": 28.4,
                "t4": 35.2,
                "vcells_1": 3.301,
                "lux_min_cell_voltage": 1,
                "lux_total_battery_capacity_setting": 100,
                "lux_software_version": "v1.2",
            }.items():
                self.assertEqual(
                    self.value(f"bms{n}_{field}"), expected, f"{n}/{field}"
                )
        self.bms(
            "bms1",
            {
                "vcells": [3301],
                "source": {"v1": True, "c1": 3.301, "c2": 3.302, "c3": 3.303},
            },
        )
        self.assertIsNone(self.value("bms1_vcells_2"))
        self.assertIsNone(self.value("bms1_cap"))
        self.assertEqual(self.coordinator.data["bms1_cell_count"], 1)
        self.bms("pack4", {"soc": 99})
        self.assertNotIn("pack4_soc", self.coordinator.data)

    async def test_native_precedence_null_and_session_reset(self):
        self.live({"vbat": 51.2, "pvtd": 3400, "pbat": 123, "bcur": 2.4})
        self.assertEqual(self.value("lux_epv_day"), 3.4)
        self.assertEqual(self.value("lux_pbat"), -123)
        self.coordinator._process_message(
            {"type": "homeSensorData", "deviceId": ID, "data": {"lux_vbat": None}}
        )
        self.live({"vbat": 52.1})
        self.assertIsNone(self.value("lux_vbat"))
        self.coordinator._reset_telemetry_sources()
        self.live({"vbat": 52.1})
        self.assertEqual(self.value("lux_vbat"), 52.1)
        self.live({"vbat": 99}, "dg-ffffff")
        self.assertEqual(self.value("lux_vbat"), 52.1)
        for invalid in (None, True, "bad", math.nan, math.inf):
            self.live({"vbat": invalid})
            self.assertIsNone(self.value("lux_vbat"))
        self.coordinator._process_message({"data": {"vbat": 51.3}})
        self.assertEqual(self.value("lux_vbat"), 51.3)

    async def test_legacy_raw_bms_and_malformed_inputs(self):
        self.bms(
            "bms1",
            {
                "vbat": 512,
                "cur": -23,
                "p": -118,
                "soc": 0,
                "cap": 100000,
                "vcells": [3300, None, True],
                "t0": 350,
                "t1": -23,
            },
        )
        await asyncio.sleep(0)
        self.assertEqual(self.value("bms1_vbat"), 51.2)
        self.assertEqual(self.value("bms1_cur"), -2.3)
        self.assertEqual(self.value("bms1_discharging_power"), 118)
        self.assertEqual(self.value("bms1_soc"), 0)
        self.assertEqual(self.value("bms1_t4"), 35)
        self.assertEqual(self.value("bms1_t0"), -2.3)
        self.assertEqual(self.value("bms1_cap"), 0)
        self.assertIsNone(self.value("bms1_vcells_3"))
        self.live({"vbat": 10**400})
        self.assertIsNone(self.value("lux_vbat"))
        self.coordinator._process_message({"type": {"invalid": "type"}})
        self.bms("bms1", {"vcells": [3300] * 100})
        self.assertEqual(self.coordinator.data["bms1_cell_count"], 32)

    async def test_sve_raw_stream_retains_scaling_and_partial_packets(self):
        c = SolarProjectCoordinator(
            self.hass, dict(self.entry.data, sensor_profile=PROFILE_INVERTER)
        )
        c._process_message({"type": "ivtdata", "data": {"pdc1": 123, "vbat": 0}})
        c._process_message({"type": "ivtdata", "data": {"pvall": 34.5}})
        self.assertEqual(c.data["pdc1"], 123)
        self.assertEqual(c.data["vbat"], 0)
        self.assertEqual(c.data["pvall"], 34.5)
        c._process_message(
            {
                "type": "bmsData",
                "bmsType": "bms1",
                "data": {"vcells": [3300, 3400], "cur": 0},
            }
        )
        c._process_message(
            {"type": "bmsData", "bmsType": "bms1", "data": {"vcells": [None]}}
        )
        self.assertEqual(c.data["bms1_cur"], 0)
        self.assertIsNone(c.data["bms1_vcells_1"])
        self.assertIsNone(c.data["bms1_vcells_2"])
        self.assertFalse(any(key.startswith("lux_") for key in c.data))


if __name__ == "__main__":
    unittest.main()
