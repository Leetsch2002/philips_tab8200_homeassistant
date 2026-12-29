"""Philips TAB8200 soundbar over Bluetooth LE."""

from __future__ import annotations

from homeassistant.components import bluetooth
from homeassistant.components.bluetooth.match import ADDRESS, BluetoothCallbackMatcher
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import HomeAssistant, callback

from .client import SoundbarClient

PLATFORMS = [Platform.BUTTON, Platform.MEDIA_PLAYER, Platform.SWITCH]

type SoundbarConfigEntry = ConfigEntry[SoundbarClient]


async def async_setup_entry(hass: HomeAssistant, entry: SoundbarConfigEntry) -> bool:
    """Set up from a config entry. The soundbar may be off."""
    client = SoundbarClient(hass, entry.data[CONF_ADDRESS], entry.title)
    entry.runtime_data = client
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    @callback
    def _seen(
        info: bluetooth.BluetoothServiceInfoBleak, _change: bluetooth.BluetoothChange
    ) -> None:
        client.advertised(info.rssi)

    entry.async_on_unload(
        bluetooth.async_register_callback(
            hass,
            _seen,
            BluetoothCallbackMatcher({ADDRESS: client.address, "connectable": True}),
            bluetooth.BluetoothScanningMode.PASSIVE,
        )
    )

    async def _stop(_event: object) -> None:
        await client.stop()

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _stop))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SoundbarConfigEntry) -> bool:
    """Unload."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.stop()
    return unloaded
