"""Diagnostics: the state and recent Bluetooth traffic."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import SoundbarConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SoundbarConfigEntry
) -> dict[str, Any]:
    """Return diagnostics."""
    client = entry.runtime_data
    return {
        "connected": client.connected,
        "enabled": client.enabled,
        "state": repr(client.state),
        "log": list(client.log),
    }
