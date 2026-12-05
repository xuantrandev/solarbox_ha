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
