"""Base entity."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity import Entity

from .client import SoundbarClient
from .const import MANUFACTURER, MODEL


class SoundbarEntity(Entity):
    """Updates when the client does."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, client: SoundbarClient, key: str) -> None:
        self._client = client
        self._attr_unique_id = f"{client.address}_{key}"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, client.address)},
            manufacturer=MANUFACTURER,
            model=MODEL,
            name=client.name,
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe."""
        self.async_on_remove(self._client.add_listener(self.async_write_ha_state))
