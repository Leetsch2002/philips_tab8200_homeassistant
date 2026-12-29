"""Switches: sound features, and releasing the connection for the phone app."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import SoundbarConfigEntry
from .client import SoundbarClient
from .entity import SoundbarEntity
from .protocol import FEATURES

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SoundbarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switch."""
    client = entry.runtime_data
    async_add_entities(
        [
            ConnectionSwitch(client, "connection"),
            *(FeatureSwitch(client, key) for key in FEATURES),
        ]
    )


class FeatureSwitch(SoundbarEntity, SwitchEntity):
    """A sound feature."""

    def __init__(self, client: SoundbarClient, key: str) -> None:
        super().__init__(client, key)
        self._key = key
        self._attr_translation_key = key

    @property
    def available(self) -> bool:
        """Only while connected."""
        return self._client.connected

    @property
    def is_on(self) -> bool | None:
        """Return the reported state."""
        return self._client.state.feature(self._key)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on."""
        await self._client.set_feature(self._key, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off."""
        await self._client.set_feature(self._key, False)


class ConnectionSwitch(SoundbarEntity, SwitchEntity, RestoreEntity):
    """On: Home Assistant holds the connection."""

    _attr_translation_key = "connection"
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool:
        """Return whether the connection may be held."""
        return self._client.enabled

    async def async_added_to_hass(self) -> None:
        """Restore the last choice."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) and last.state == STATE_OFF:
            await self._client.set_enabled(False)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Hold the connection."""
        await self._client.set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Release the connection."""
        await self._client.set_enabled(False)
