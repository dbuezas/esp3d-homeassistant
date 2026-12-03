"""Support for ESP3D."""

from __future__ import annotations
import voluptuous as vol

from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .esp3d import Esp3d

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError


from .const import (
    DOMAIN,
)

import logging

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.SENSOR,
    Platform.NUMBER,
    Platform.SWITCH,
    Platform.BINARY_SENSOR,
    Platform.SELECT,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# based on https://github.com/home-assistant/example-custom-config/tree/master/custom_components/detailed_hello_world_push


def _esp3d_for_device(hass: HomeAssistant, device_id: str) -> Esp3d:
    """Find the connection of a device through its (DOMAIN, host) identifier."""
    device = dr.async_get(hass).async_get(device_id)
    if device is not None:
        hosts = {value for domain, value in device.identifiers if domain == DOMAIN}
        for esp3d in hass.data.get(DOMAIN, {}).values():
            if esp3d._host in hosts:
                return esp3d
    raise HomeAssistantError(f"Device {device_id} is not a loaded esp3d printer")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services once, for all printers."""

    async def send_gcode(call: ServiceCall):
        _LOGGER.debug(f"DATA: {call.data}")
        responses = {}
        for device_id in call.data["device_id"]:
            esp3d = _esp3d_for_device(hass, device_id)
            try:
                responses[device_id] = await esp3d.async_send(
                    call.data["gcode"], call.data["timeout"]
                )
            except TimeoutError as err:
                raise HomeAssistantError(
                    f"{esp3d.name}: no answer within {call.data['timeout']} s"
                ) from err
            except ConnectionError as err:
                raise HomeAssistantError(f"{esp3d.name}: {err}") from err
        if not call.return_response:
            return None
        if len(responses) == 1:
            return {"response": next(iter(responses.values()))}
        return {"responses": responses}

    hass.services.async_register(
        DOMAIN,
        "send_gcode",
        send_gcode,
        schema=vol.Schema(
            {
                vol.Required("device_id"): vol.All(cv.ensure_list, [cv.string]),
                vol.Required("gcode"): cv.string,
                vol.Required("timeout", default=5): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=60)
                ),
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Hello World from a config entry."""

    esp3d = Esp3d(
        name=entry.data["name"],
        host=entry.data["host"],
        port=entry.data["port"],
        hass=hass,
    )

    entry.async_create_background_task(
        hass=hass,
        target=esp3d.async_monitor_connection(),
        name="monitor esp3d connection",
    )
    entry.async_create_background_task(
        hass=hass,
        target=esp3d.async_keep_alive(),
        name="keep_alive esp3d connection",
    )

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = esp3d
    _LOGGER.debug(f"entry.unique_id: {entry.unique_id}")

    # This creates each HA object for each platform your device requires.
    # It's done by calling the `async_setup_entry` function in each platform module.
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    # This is called when an entry/configured device is to be removed. The class
    # needs to unload itself, and remove callbacks. See the classes for further
    # details
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        esp3d: Esp3d = hass.data[DOMAIN].pop(entry.entry_id)
        await esp3d.async_kill()
    return unload_ok
