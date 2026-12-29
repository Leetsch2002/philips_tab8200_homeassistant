"""Button that steps through the sound modes."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SoundbarConfigEntry
from .entity import SoundbarEntity
from .protocol import Key

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SoundbarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the button."""
    async_add_entities([SoundModeButton(entry.runtime_data, "sound_mode")])


class SoundModeButton(SoundbarEntity, ButtonEntity):
    """Next sound mode."""

    _attr_translation_key = "sound_mode"

    @property
    def available(self) -> bool:
        """Only while connected."""
        return self._client.connected

    async def async_press(self) -> None:
        """Press the key."""
        await self._client.press(Key.SOUND_MODE)
