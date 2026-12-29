"""Media player."""

from __future__ import annotations

from typing import Any

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerState,
)
from homeassistant.components.media_player import (
    MediaPlayerEntityFeature as Feature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SoundbarConfigEntry
from .entity import SoundbarEntity
from .protocol import PLAYBACK_SOURCES, SOUND_MODES, SOURCES, Key

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SoundbarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the media player."""
    async_add_entities([SoundbarMediaPlayer(entry.runtime_data, "media_player")])


class SoundbarMediaPlayer(SoundbarEntity, MediaPlayerEntity):
    """The soundbar. "Off" means that no connection is possible."""

    _attr_name = None
    _attr_translation_key = "soundbar"
    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _base_features = (
        Feature.TURN_OFF
        | Feature.VOLUME_SET
        | Feature.VOLUME_STEP
        | Feature.VOLUME_MUTE
        | Feature.SELECT_SOURCE
        | Feature.SELECT_SOUND_MODE
    )
    _playback_features = (
        Feature.PLAY | Feature.PAUSE | Feature.NEXT_TRACK | Feature.PREVIOUS_TRACK
    )

    _attr_source_list = list(SOURCES)
    _attr_sound_mode_list = list(SOUND_MODES)

    @property
    def available(self) -> bool:
        """Unavailable while the connection is released for the app."""
        return self._client.enabled

    @property
    def state(self) -> MediaPlayerState:
        """Return the state."""
        if not self._client.connected:
            return MediaPlayerState.OFF
        if not self._has_playback or self._client.state.playing is None:
            return MediaPlayerState.ON
        if self._client.state.playing:
            return MediaPlayerState.PLAYING
        return MediaPlayerState.PAUSED

    @property
    def _has_playback(self) -> bool:
        return self._client.state.source in PLAYBACK_SOURCES

    @property
    def supported_features(self) -> Feature:
        """Offer playback keys only for sources that have playback."""
        if self._has_playback:
            return self._base_features | self._playback_features
        return self._base_features

    @property
    def volume_level(self) -> float | None:
        """Return the volume."""
        state = self._client.state
        if state.volume is None:
            return None
        return min(1.0, state.volume / state.volume_max)

    @property
    def is_volume_muted(self) -> bool | None:
        """Return the mute state."""
        return self._client.state.muted

    @property
    def source(self) -> str | None:
        """Return the source."""
        value = self._client.state.source
        return next((name for name, code in SOURCES.items() if code == value), None)

    @property
    def sound_mode(self) -> str | None:
        """Return the sound mode."""
        value = self._client.state.sound_mode
        return next((name for name, code in SOUND_MODES.items() if code == value), None)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the raw values."""
        state = self._client.state
        return {"volume_raw": state.volume, "sound_mode_raw": state.sound_mode}

    async def async_turn_off(self) -> None:
        """Turn off."""
        if self._client.connected:
            await self._client.power_off()

    async def async_set_volume_level(self, volume: float) -> None:
        """Set the volume."""
        await self._client.set_volume(round(volume * self._client.state.volume_max))

    async def async_volume_up(self) -> None:
        """One step up."""
        await self._client.press(Key.VOLUME_UP)

    async def async_volume_down(self) -> None:
        """One step down."""
        await self._client.press(Key.VOLUME_DOWN)

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute."""
        await self._client.set_mute(mute)

    async def async_media_play(self) -> None:
        """Play."""
        await self._client.play_pause(True)

    async def async_media_pause(self) -> None:
        """Pause."""
        await self._client.play_pause(False)

    async def async_media_next_track(self) -> None:
        """Next track."""
        await self._client.press(Key.NEXT)

    async def async_media_previous_track(self) -> None:
        """Previous track."""
        await self._client.press(Key.PREVIOUS)

    async def async_select_source(self, source: str) -> None:
        """Select a source."""
        await self._client.set_source(SOURCES[source])

    async def async_select_sound_mode(self, sound_mode: str) -> None:
        """Select a sound mode."""
        await self._client.set_sound_mode(SOUND_MODES[sound_mode])
