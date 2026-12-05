"""Local inverter actions advertised by firmware."""
from homeassistant.components.button import ButtonEntity
from .settings import SolarSettingEntity, setup_controls

async def async_setup_entry(hass, entry, async_add_entities):
    setup_controls(hass, entry, async_add_entities, "button", SolarInverterButton)

class SolarInverterButton(SolarSettingEntity, ButtonEntity):
    async def async_press(self):
        await self.write(True)
