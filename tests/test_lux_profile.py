"""Lux profile and actual HA services against a simulated local dongle.
Run in the documented isolated HA container with /work and /firmware mounts.
"""
import asyncio
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace, MappingProxyType
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aiohttp import web
from homeassistant import loader
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry, ConfigEntries
from homeassistant.components.network import async_get_network
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry, device_registry, entity_registry, issue_registry
from custom_components.solarproject import sensor
from custom_components.solarproject.const import PROFILE_LUX, PROFILE_INVERTER, PROFILE_MQ, PROFILE_PIP, home_native_keys
from custom_components.solarproject.coordinator import SolarProjectCoordinator
from custom_components.solarproject.entity import async_apply_sensor_profile
from custom_components.solarproject.lux import LUX_FIELDS, lux_bms_fields
from custom_components.solarproject.settings_protocol import parse_catalog, valid_value

ID='dg-aabbcc'
CATALOG={"type":"inverterSettingsCatalog", "deviceId":ID,"version":1,"settings":[
    {"key":"ctl_lux_charge_current","name":"Ivt Charge Current","platform":"number","unit":"A","min":0,"max":250,"step":1},
    {"key":"ctl_lux_standby","name":"Chế độ chờ | bật máy","platform":"switch"},
    {"key":"ctl_lux_restart","name":"Khởi động lại Inverter (SNA)","platform":"button"}]}
def state():
    return {"type":"inverterSettingsState","deviceId":ID,"version":1,"available":True,"values":{"ctl_lux_charge_current":50,"ctl_lux_standby":False}}

class LuxProfile(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.hass=HomeAssistant(self.tmp.name)
        self.entry=SimpleNamespace(data={"device_id":ID,"server":"http://dongle:8001","sensor_profile":PROFILE_LUX},entry_id="test")
        self.coordinator=SolarProjectCoordinator(self.hass,self.entry.data)

    async def test_reference_names_and_native_units(self):
        import yaml
        package=yaml.safe_load(Path('/firmware/platform/lux_home.yaml').read_text())
        self.assertTrue(package['local_ws']['raw_telemetry'])
        self.assertNotIn('home_sensors', package['local_ws'])
        self.assertNotIn('lux_sens', package)
        self.assertNotIn('sensor', package)
        reference=Path('/firmware/platform/base_luxha.yaml')
        self.assertTrue(reference.exists(), 'Mount the firmware at /firmware')
        names=re.findall(r'^    name: "([^"]+)"',reference.read_text().split('lux_sens:\n')[1].split('lux_ctl:\n')[0],re.M)
        self.assertEqual({s.name for s in LUX_FIELDS.values()},{n.replace('${prefix}','Ivt') for n in names} | {'uptime'})
        entities=[]
        with patch.object(sensor,'get_coordinator',return_value=self.coordinator):
            await sensor.async_setup_entry(self.hass,self.entry,entities.extend)
        entities={e._key:e for e in entities}
        self.assertNotIn('pvtd',entities)
        self.coordinator._process_message({"type":"homeSensorData","deviceId":ID,"data":{
            "lux_epv_day":3.4,"lux_pbat":-120.5,"lux_ibat":-2.3,"lux_inv_power":0,
            "bms1_native_capacity_remaining":76.2,"bms1_native_temperature_sensor_1":25.3,
            "bms1_native_mosfet_temperature":32.1,"bms1_native_power":123.4,"bms1_native_charging_power":123.4,
            "bms1_lux_min_cell_voltage":4,"lux_unknown":999}})
        for key,expected in {'lux_epv_day':3.4,'lux_pbat':-120.5,'lux_ibat':-2.3,'lux_inv_power':0,
                             'bms1_cap':76.2,'bms1_t0':25.3,'bms1_t4':32.1,'bms1_charging_power':123.4,
                             'bms1_lux_min_cell_voltage':4}.items():
            self.assertEqual(entities[key].native_value,expected,key)
        self.assertEqual(entities['lux_inv_power'].native_unit_of_measurement,'W')
        self.assertIsNone(entities['bms1_lux_min_cell_voltage'].native_unit_of_measurement)
        self.assertIsNone(entities['bms2_cap'].native_value)
        self.assertNotIn('lux_unknown',self.coordinator.data)
        self.coordinator._process_message({"type":"homeSensorData","deviceId":"dg-ffffff","data":{"lux_epv_day":99}})
        self.assertEqual(entities['lux_epv_day'].native_value,3.4)
        self.coordinator._process_message({"type":"homeSensorData","deviceId":ID,"data":{"lux_epv_day":None}})
        self.assertIsNone(entities['lux_epv_day'].native_value)
        self.assertTrue(set(LUX_FIELDS)|set(lux_bms_fields()) <= home_native_keys(PROFILE_LUX))

    async def test_raw_bms_fallback_for_web_firmware(self):
        from custom_components.solarproject.binary_sensor import SolarBinarySensor
        from custom_components.solarproject.switch import SolarBmsStateSwitch
        for slot in (1, 2, 3):
            raw = {"vbat":526,"cur":-32,"p":-168,"soc":72,"cap":100000,"cycle":170,
                   "t0":361,"t1":344,"t2":347,"t3":361,"t4":334,"t5":339,
                   "vcells":[3287,3288],"chg":1,"dischg":0}
            self.coordinator._process_message({"type":"bmsData","deviceId":ID,
                                               "bmsType":f"bms{slot}","data":raw})
            expected = {"vbat":52.6,"cur":-3.2,"p":-168,"soc":72,"cap":72,"cycle":170,
                        "t0":34.4,"t1":34.7,"t2":33.4,"t3":33.9,"t4":36.1,
                        "charging_power":0,"discharging_power":168}
            for field,value in expected.items():
                entity=sensor.BmsScalarSensor(self.coordinator,slot,field,self.entry)
                self.assertEqual(entity.native_value,value,(slot,field))
            cell=sensor.BmsCellSensor(self.coordinator,f"bms{slot}",1,self.entry)
            self.assertEqual(cell.native_value,3.287)
            charging=SolarBinarySensor(self.coordinator,self.entry,f"bms{slot}_chg","Charging")
            discharging=SolarBinarySensor(self.coordinator,self.entry,f"bms{slot}_dischg","Discharging")
            self.assertTrue(charging.is_on)
            self.assertFalse(discharging.is_on)
            switch=SolarBmsStateSwitch(self.coordinator,self.entry,f"bms{slot}_chg","Charging","mdi:battery")
            self.assertTrue(switch.is_on)
            with self.assertRaises(HomeAssistantError):
                await switch.async_turn_off()
            # Native zero is authoritative; explicit null clears rather than
            # reviving an older raw value. Absent keys alone use the fallback.
            self.coordinator._process_message({"type":"homeSensorData","deviceId":ID,"data":{
                f"bms{slot}_native_total_voltage":0,f"bms{slot}_native_current":None,
                f"bms{slot}_native_capacity_remaining":76.2,
                f"bms{slot}_native_cell_voltage_1":0,f"bms{slot}_native_charging":False}})
            self.assertEqual(sensor.BmsScalarSensor(self.coordinator,slot,"vbat",self.entry).native_value,0)
            self.assertIsNone(sensor.BmsScalarSensor(self.coordinator,slot,"cur",self.entry).native_value)
            self.assertEqual(sensor.BmsScalarSensor(self.coordinator,slot,"cap",self.entry).native_value,76.2)
            self.assertEqual(cell.native_value,0)
            self.assertFalse(charging.is_on)
            self.assertFalse(switch.is_on)
            self.coordinator.data[f"bms{slot}_native_power"] = 0
            self.assertEqual(sensor.BmsScalarSensor(self.coordinator,slot,"discharging_power",self.entry).native_value,0)
            self.coordinator.data[f"bms{slot}_native_cell_voltage_1"] = None
            self.assertIsNone(cell.native_value)
        self.coordinator.data.clear()
        self.assertIsNone(sensor.BmsScalarSensor(self.coordinator,1,"vbat",self.entry).native_value)
        self.assertIsNone(sensor.BmsScalarSensor(self.coordinator,1,"cap",self.entry).native_value)
        self.assertIsNone(sensor.BmsCellSensor(self.coordinator,"bms1",1,self.entry).native_value)

    async def test_profile_registry_preserves_customizations(self):
        self.entry.pref_disable_new_entities=False
        self.hass.config_entries=SimpleNamespace(async_get_entry=lambda _: self.entry)
        if hasattr(device_registry, "async_setup"):
            device_registry.async_setup(self.hass)
        await device_registry.async_load(self.hass)
        registry=entity_registry.async_get(self.hass)
        await registry.async_load()
        lux=registry.async_get_or_create('sensor','solarproject',f'solarproject_{ID}_lux_epv_day',suggested_object_id='my_lux',config_entry=self.entry)
        sve=registry.async_get_or_create('sensor','solarproject',f'solarproject_{ID}_pvtd',suggested_object_id='my_sve',config_entry=self.entry)
        action=registry.async_get_or_create('button','solarproject',f'solarproject_{ID}_ctl_lux_restart',original_name='Restart',config_entry=self.entry)
        registry.async_update_entity(lux.entity_id,name='Custom Lux')
        async_apply_sensor_profile(self.hass,self.entry,self.coordinator)
        self.assertIsNone(registry.async_get(lux.entity_id).disabled_by)
        self.assertEqual(registry.async_get(sve.entity_id).disabled_by,entity_registry.RegistryEntryDisabler.INTEGRATION)
        for profile in (PROFILE_INVERTER,PROFILE_MQ,PROFILE_PIP):
            self.entry.data['sensor_profile']=profile
            async_apply_sensor_profile(self.hass,self.entry,self.coordinator)
            self.assertEqual(registry.async_get(lux.entity_id).disabled_by,entity_registry.RegistryEntryDisabler.INTEGRATION)
            self.assertEqual(registry.async_get(action.entity_id).disabled_by,entity_registry.RegistryEntryDisabler.INTEGRATION)
        self.entry.data['sensor_profile']=PROFILE_LUX
        async_apply_sensor_profile(self.hass,self.entry,self.coordinator)
        self.assertIsNone(registry.async_get(lux.entity_id).disabled_by)
        self.assertEqual(registry.async_get(lux.entity_id).name,'Custom Lux')
        registry.async_update_entity(lux.entity_id,disabled_by=entity_registry.RegistryEntryDisabler.USER)
        async_apply_sensor_profile(self.hass,self.entry,self.coordinator)
        self.assertEqual(registry.async_get(lux.entity_id).disabled_by,entity_registry.RegistryEntryDisabler.USER)

    async def test_button_validation(self):
        spec=parse_catalog(CATALOG['settings'])['ctl_lux_restart']
        self.assertTrue(valid_value(spec,True))
        for value in (False,1,None,'true'):self.assertFalse(valid_value(spec,value))

    async def test_real_services_and_readback(self):
        commands=[];clients=[]
        async def stream(request):
            ws=web.WebSocketResponse();await ws.prepare(request);clients.append(ws)
            await ws.send_json({"type":"deviceStatus","deviceId":ID,"status":"online"})
            await ws.send_json(CATALOG);await ws.send_json(state())
            async for frame in ws:
                if frame.type != web.WSMsgType.TEXT:continue
                command=json.loads(frame.data)
                if command.get('type')!='writeInverterSetting':continue
                commands.append(command)
                await ws.send_json({"type":"inverterSettingResult","deviceId":ID,"requestId":command['requestId'],"accepted":True})
            return ws
        app=web.Application();app.router.add_get('/ws/'+ID,stream)
        runner=web.AppRunner(app);await runner.setup()
        site=web.TCPSite(runner,'127.0.0.1',0);await site.start();port=site._server.sockets[0].getsockname()[1]
        root=Path(self.tmp.name);(root/'custom_components').mkdir()
        (root/'custom_components/solarproject').symlink_to(Path(__file__).resolve().parents[1]/'custom_components/solarproject',target_is_directory=True)
        hass=self.hass;hass.config.skip_pip=True;loader.async_setup(hass)
        hass.config_entries=ConfigEntries(hass,{});await hass.config_entries.async_initialize()
        if setup:=getattr(device_registry,'async_setup',None):setup(hass)
        await asyncio.gather(*(r.async_load(hass) for r in (area_registry,device_registry,entity_registry,issue_registry)))
        try:
            await async_get_network(hass)
            entry=ConfigEntry(version=1,minor_version=1,domain='solarproject',title='Lux',data={
                'server':f'http://127.0.0.1:{port}','device_id':ID,'sensor_profile':PROFILE_LUX,'fast_data_interval':0},
                options={},source='user',unique_id=ID,discovery_keys=MappingProxyType({}),subentries_data=[])
            await hass.config_entries.async_add(entry)
            async with asyncio.timeout(8):
                while not any(s.domain=='number' and s.state=='50' for s in hass.states.async_all()):await asyncio.sleep(.01)
            registry=entity_registry.async_get(hass)
            def entity(platform,key):return registry.async_get_entity_id(platform,'solarproject',f'solarproject_{ID}_{key}')
            number=entity('number','ctl_lux_charge_current');switch=entity('switch','ctl_lux_standby');button=entity('button','ctl_lux_restart')
            self.assertTrue(button)
            await hass.services.async_call('number','set_value',{'entity_id':number,'value':60},blocking=True)
            self.assertEqual(hass.states.get(number).state,'50')
            await hass.services.async_call('switch','turn_on',{'entity_id':switch},blocking=True)
            self.assertEqual(hass.states.get(switch).state,'off')
            await hass.services.async_call('button','press',{'entity_id':button},blocking=True)
            self.assertEqual([c['key'] for c in commands],['ctl_lux_charge_current','ctl_lux_standby','ctl_lux_restart'])
            before=len(commands)
            bms_switch=entity('switch','bms1_chg')
            with self.assertRaises(HomeAssistantError):await hass.services.async_call('switch','turn_on',{'entity_id':bms_switch},blocking=True)
            self.assertEqual(len(commands),before)
            update=state();update['values']['ctl_lux_charge_current']=59
            await clients[-1].send_json(update)
            async with asyncio.timeout(3):
                while hass.states.get(number).state!='59':await asyncio.sleep(.01)
            await hass.config_entries.async_reload(entry.entry_id)
            async with asyncio.timeout(5):
                while len(clients)<2:await asyncio.sleep(.01)
            await hass.async_block_till_done()
            self.assertEqual(len(commands),before) # No replay across reload.
        finally:
            if "entry" in locals():await hass.config_entries.async_unload(entry.entry_id)
            await hass.async_stop();await runner.cleanup()

if __name__=='__main__':unittest.main()
