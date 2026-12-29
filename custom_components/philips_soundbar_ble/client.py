"""Bluetooth connection to the soundbar."""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Callable
from dataclasses import replace

from bleak import BleakClient
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .protocol import (
    CHAR_UUID,
    FEATURES,
    INIT_FRAMES,
    Key,
    Parser,
    State,
    apply,
    key_frame,
    source_frame,
    volume_frame,
)

_LOGGER = logging.getLogger(__name__)

RETRY_SECONDS = 30
POWER_OFF_PAUSE = 20
SOUND_MODE_TIMEOUT = 1.2
SOUND_MODE_PRESSES = 6


class SoundbarClient:
    """Keeps a connection while the soundbar is on and tracks its state."""

    def __init__(self, hass: HomeAssistant, address: str, name: str) -> None:
        self.hass = hass
        self.address = address
        self.name = name
        self.state = State()
        self.enabled = True
        self._client: BleakClient | None = None
        self._parser = Parser()
        self._connect_lock = asyncio.Lock()
        self._command_lock = asyncio.Lock()
        self.log: deque[str] = deque(maxlen=300)
        self._listeners: set[Callable[[], None]] = set()
        self._cancel_retry: CALLBACK_TYPE | None = None
        self._not_before = 0.0
        self._changed = asyncio.Event()
        self._connect_task: asyncio.Task[None] | None = None
        self._last_seen_log = 0.0
        self._stopped = False

    @property
    def connected(self) -> bool:
        """Return whether the soundbar is connected, which means it is on."""
        return self._client is not None and self._client.is_connected

    @callback
    def add_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Call listener on every change."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    def _record(self, kind: str, data: bytes = b"") -> None:
        """Keep recent traffic for the diagnostics download."""
        self.log.append(f"{dt_util.utcnow().isoformat()} {kind} {data.hex()}".rstrip())

    @callback
    def _notify(self) -> None:
        self._changed.set()
        for listener in list(self._listeners):
            listener()

    @callback
    def advertised(self, rssi: int) -> None:
        """Handle an advertisement."""
        now = self.hass.loop.time()
        if not self.connected and now - self._last_seen_log >= 10:
            self._last_seen_log = now
            self._record(f"advertisement rssi {rssi}")
        self.seen()

    @callback
    def seen(self) -> None:
        """Connect, because the soundbar advertises."""
        if (
            self.enabled
            and not self._stopped
            and not self.connected
            and not self._connect_lock.locked()
            and self._cancel_retry is None
            and self.hass.loop.time() >= self._not_before
        ):
            self._connect_task = self.hass.async_create_background_task(
                self._connect(), f"philips_soundbar_ble connect {self.address}"
            )

    async def _connect(self) -> None:
        async with self._connect_lock:
            if self.connected or not self.enabled or self._stopped:
                return
            device = bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            if device is None:
                return
            client: BleakClient | None = None
            self._record("connecting")
            try:
                client = await establish_connection(
                    BleakClientWithServiceCache,
                    device,
                    self.name,
                    self._on_disconnect,
                    max_attempts=3,
                )
                self._client = client
                self._parser = Parser()
                self.state = State()
                self._record("connected")
                await client.start_notify(CHAR_UUID, self._on_data)
                for frame in INIT_FRAMES:
                    await client.write_gatt_char(CHAR_UUID, frame, response=False)
                    await asyncio.sleep(0.06)
            except (BleakError, TimeoutError) as err:
                _LOGGER.debug("Connecting to %s failed: %s", self.address, err)
                self._record(f"connect failed: {type(err).__name__}")
                self._client = None
                if client is not None:
                    await self._close(client)
                self._schedule_retry(RETRY_SECONDS)
                self._notify()
                return
            except asyncio.CancelledError:
                self._client = None
                if client is not None:
                    await self._close(client)
                raise
            if self._stopped or not self.enabled:
                await self.disconnect()
                return
            self._notify()

    @callback
    def _schedule_retry(self, delay: float) -> None:
        if self._cancel_retry or self._stopped or not self.enabled:
            return

        @callback
        def _retry(_now: object) -> None:
            self._cancel_retry = None
            if bluetooth.async_address_present(
                self.hass, self.address, connectable=True
            ):
                self.seen()

        self._cancel_retry = async_call_later(self.hass, delay, _retry)

    @callback
    def _on_disconnect(self, client: BleakClient) -> None:
        if client is not self._client:
            return
        self._client = None
        self._record("disconnected")
        self._notify()
        self._schedule_retry(max(5.0, self._not_before - self.hass.loop.time() + 1))

    @callback
    def _on_data(self, _characteristic: object, data: bytearray) -> None:
        old = self.state
        for body in self._parser.feed(bytes(data)):
            self._record("rx", body)
            self.state = apply(self.state, body)
        if self.state != old:
            self._notify()

    async def _send(self, key: Key) -> None:
        await self._write(key_frame(key))

    async def _write(self, frame: bytes) -> None:
        if (client := self._client) is None or not client.is_connected:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="not_connected",
            )
        try:
            self._record("tx", frame)
            await client.write_gatt_char(CHAR_UUID, frame, response=False)
        except (BleakError, TimeoutError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    async def press(self, key: Key) -> None:
        """Press one key."""
        async with self._command_lock:
            await self._send(key)

    async def power_off(self) -> None:
        """Turn the soundbar off. The key is a toggle, so only when connected."""
        async with self._command_lock:
            self._not_before = self.hass.loop.time() + POWER_OFF_PAUSE
            await self._send(Key.POWER)

    async def play_pause(self, play: bool) -> None:
        """Play or pause. The key is a toggle and the report comes late."""
        async with self._command_lock:
            if self.state.playing == play:
                return
            await self._send(Key.PLAY_PAUSE)
            self.state = replace(self.state, playing=play)
            self._notify()

    async def set_mute(self, mute: bool) -> None:
        """Mute or unmute. The key is a toggle."""
        async with self._command_lock:
            if self.state.muted is None:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="mute_unknown",
                )
            if self.state.muted != mute:
                await self._send(Key.MUTE)

    async def set_volume(self, target: int) -> None:
        """Set the volume."""
        async with self._command_lock:
            await self._write(volume_frame(max(0, min(target, self.state.volume_max))))

    async def set_sound_mode(self, target: int) -> None:
        """Step to a sound mode. The first press may only show the current one."""
        async with self._command_lock:
            for _ in range(SOUND_MODE_PRESSES):
                before = self.state.sound_mode
                if before == target:
                    return
                await self._send(Key.SOUND_MODE)
                try:
                    async with asyncio.timeout(SOUND_MODE_TIMEOUT):
                        while self.state.sound_mode == before:
                            self._changed.clear()
                            await self._changed.wait()
                except TimeoutError:
                    continue
            if self.state.sound_mode != target:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="sound_mode_not_reached",
                )

    async def set_source(self, source: int) -> None:
        """Select a source."""
        async with self._command_lock:
            await self._write(source_frame(source))

    async def set_feature(self, key: str, enable: bool) -> None:
        """Switch a feature."""
        async with self._command_lock:
            await self._write(FEATURES[key].frame(enable))

    async def set_enabled(self, enabled: bool) -> None:
        """Hold the connection, or release it for the phone app."""
        self.enabled = enabled
        if enabled:
            self.seen()
        else:
            await self.disconnect()
        self._notify()

    async def disconnect(self) -> None:
        """Disconnect."""
        if self._cancel_retry:
            self._cancel_retry()
            self._cancel_retry = None
        task, self._connect_task = self._connect_task, None
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()
            await asyncio.wait([task])
        client, self._client = self._client, None
        if client is not None:
            await self._close(client)

    @staticmethod
    async def _close(client: BleakClient) -> None:
        try:
            await client.disconnect()
        except (BleakError, TimeoutError) as err:
            _LOGGER.debug("Disconnecting failed: %s", err)

    async def stop(self) -> None:
        """Disconnect for good."""
        self._stopped = True
        await self.disconnect()
