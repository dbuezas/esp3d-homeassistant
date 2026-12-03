from homeassistant.helpers.restore_state import RestoreEntity

from homeassistant.components.switch import SwitchEntity

from .esp3d import Esp3d
from .entity import Esp3dEntity
from .const import DOMAIN
import logging
from .event_emitter import Event

from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add sensors for passed config_entry in HA."""
    esp3d: Esp3d = hass.data[DOMAIN][config_entry.entry_id]
    new_devices = [
        FetchTempsSwitch(esp3d, config_entry),
        FetchPosSwitch(esp3d, config_entry),
        FetchPrintStatus(esp3d, config_entry),
    ]
    async_add_entities(new_devices)


class Base(Esp3dEntity, SwitchEntity, RestoreEntity):
    """A printer auto-report setting.

    `_attr_is_on` is the wanted state, and the only truth: turning on/off sets it
    and then applies it, and every reconnect applies it again (the printer
    forgets the setting when it restarts).
    """

    GCODE_ON: str
    GCODE_OFF: str

    def __init__(self, esp3d: Esp3d, config_entry: ConfigEntry):
        super().__init__(esp3d)
        self.config_entry = config_entry
        self._attr_is_on = False
        self._attr_available = False

        self.subscribe(Event.CONNECTION_STATUS, self.set_attr_available)

    async def async_added_to_hass(self):
        """Run when this Entity has been added to Home Assistant."""
        # Restore the previous state before subscribing (in super), so a
        # reconnect event never sees the default is_on.
        if state := await self.async_get_last_state():
            self._attr_is_on = state.state == "on"

        await super().async_added_to_hass()

    async def async_turn_on(self) -> None:
        self._attr_is_on = True
        self.async_write_ha_state()
        await self._async_apply()

    async def async_turn_off(self) -> None:
        self._attr_is_on = False
        self.async_write_ha_state()
        await self._async_apply()

    async def _async_apply(self) -> None:
        await self.esp3d.async_send(self.GCODE_ON if self._attr_is_on else self.GCODE_OFF)

    async def _async_apply_on_reconnect(self) -> None:
        try:
            await self._async_apply()
        except Exception as err:
            _LOGGER.warning("[%s] Could not apply %s: %r", self.esp3d.name, self.name, err)

    def set_attr_available(self, is_connected: bool):
        if self._attr_available != is_connected:
            self._attr_available = is_connected
            self.schedule_update_ha_state()
            if is_connected:
                self.config_entry.async_create_task(
                    self.hass,
                    self._async_apply_on_reconnect(),
                    f"reset {self.name} on reconnect",
                )

    @property
    def unique_id(self) -> str:
        assert self.name
        return self.esp3d._host + "_" + self.name

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self.esp3d._host)},
        )


class FetchTempsSwitch(Base):
    # requires AUTO_REPORT_TEMPERATURES
    GCODE_ON = "M155 S2"
    GCODE_OFF = "M155 S0"

    def __init__(self, esp3d: Esp3d, config_entry: ConfigEntry):
        super().__init__(esp3d, config_entry)
        self._attr_name = "Fetch temperatures"
        self._attr_icon = "mdi:thermometer-check"


class FetchPosSwitch(Base):
    # requires AUTO_REPORT_POSITION
    GCODE_ON = "M154 S2"
    GCODE_OFF = "M154 S0"

    def __init__(self, esp3d: Esp3d, config_entry: ConfigEntry):
        super().__init__(esp3d, config_entry)
        self._attr_name = "Fetch positions"
        self._attr_icon = "mdi:axis-arrow"


class FetchPrintStatus(Base):
    # requires AUTO_REPORT_SD_STATUS
    GCODE_ON = "M27 S2"
    GCODE_OFF = "M27 S0"

    def __init__(self, esp3d: Esp3d, config_entry: ConfigEntry):
        super().__init__(esp3d, config_entry)
        self._attr_name = "Fetch print status"
        self._attr_icon = "mdi:printer-3d"
