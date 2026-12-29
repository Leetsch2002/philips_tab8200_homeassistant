"""Wire protocol of the Philips TAB8200, decoded from an app capture.

Frame: 55 AA | length (LE16) | body | checksum. `length` counts the body
without the final byte. Short (8 byte) frames carry an extra rotating checksum
before the final one. The final byte makes everything after the header sum to 0.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import IntEnum

CHAR_UUID = "80727376-7380-8365-8665-667669658073"
HEADER = b"\x55\xaa"
MAX_FRAME = 1024


class Key(IntEnum):
    """Remote key codes. `1101` prefixed keys, seen in the capture."""

    POWER = 0x0A
    MUTE = 0x26
    VOLUME_UP = 0x27
    VOLUME_DOWN = 0x28
    PLAY_PAUSE = 0x57
    NEXT = 0x58
    PREVIOUS = 0x59
    SOUND_MODE = 0x80


def _rotating(data: bytes) -> int:
    value = 0
    for byte in data:
        value = (((value >> 1) | (value << 7)) + byte) & 0xFF
    return value


def short_frame(body: bytes) -> bytes:
    """Build a short frame from its seven body bytes."""
    if len(body) != 7:
        raise ValueError("short frames have seven body bytes")
    data = b"\x08\x00" + body
    data += bytes([_rotating(body)])
    return HEADER + data + bytes([-sum(data) & 0xFF])


def key_frame(key: Key) -> bytes:
    """Build the frame for one key press."""
    return short_frame(bytes([0x09, 0x02, 0x11, 0x01, key, 0x01, 0x00]))


def _set_frame(command: bytes, value: bytes) -> bytes:
    return short_frame(command + value)


def volume_frame(volume: int) -> bytes:
    """Build the frame that sets an absolute volume."""
    return _set_frame(b"\x01\x02\x12", bytes([0, 0, volume, 0]))


# Value per source, in the order of the app's list. The keys are translated in
# translations/*.json.
SOURCES = {
    "hdmi_arc": 0x200,
    "bluetooth": 0x08,
    "le_audio": 0x400,
    "optical": 0x10,
    "usb": 0x20,
    "aux": 0x40,
}


# Modes as in the app. 2 was reported while the app showed "Voice"; the
# others follow from the order in which the key steps through them.
SOUND_MODES = {"movie": 0x04, "music": 0x01, "voice": 0x02, "stadium": 0x40}

# Sources whose playback the soundbar can control.
PLAYBACK_SOURCES = frozenset({0x08, 0x400, 0x20})


def source_frame(source: int) -> bytes:
    """Build the frame that selects a source."""
    return _set_frame(b"\x07\x01\x12", source.to_bytes(4, "little"))


@dataclass(frozen=True)
class Feature:
    """An on/off setting: command group and its two values."""

    group: bytes
    on: int
    off: int

    def frame(self, enable: bool) -> bytes:
        """Build the frame that sets it."""
        value = self.on if enable else self.off
        return _set_frame(self.group + b"\x11", value.to_bytes(4, "little"))


# Labels and polarity confirmed on the device.
FEATURES = {
    "surround": Feature(b"\x02\x03", on=0x08, off=0x10),
    "dialogue": Feature(b"\x01\x06", on=0x02, off=0x01),
}


# What the app sends after connecting, unchanged and in the same order.
INIT_FRAMES: tuple[bytes, ...] = tuple(
    bytes.fromhex(frame)
    for frame in (
        "55aa0800030308acc67c9f88d5",
        "55aa0e00100304000004009a0000ffffffff41",
        "55aa0e00100302000004007a0000ffffffff63",
        "55aa0e00100303000004008a0000ffffffff52",
        "55aa1000100101100006005d00000000000000006b",
        "55aa0800010501000000003cb5",
        "55aa08000202010100000048aa",
        "55aa0800020201020000006889",
        "55aa080002020104000000a847",
        "55aa08000202010800000029c2",
        "55aa0800020201100000002ab9",
        "55aa0800020201200000002ca7",
        "55aa0800020201400000003083",
        "55aa080002020180000000383b",
        "55aa080002020100010000688a",
        "55aa080002020100020000a849",
        "55aa08000405010000000048a6",
        "55aa1000100101010006007b00000000000000005c",
        "55aa0a0010010400010000c8000018",
    )
)


@dataclass(frozen=True)
class State:
    """What the soundbar reported."""

    volume: int | None = None
    volume_max: int = 31  # Reported next to the volume; confirmed on the device.
    muted: bool | None = None
    sound_mode: int | None = None
    source: int | None = None
    playing: bool | None = None
    features: tuple[tuple[bytes, int], ...] = ()

    def feature(self, key: str) -> bool | None:
        """Return whether a feature is on."""
        feature = FEATURES[key]
        value = dict(self.features).get(feature.group)
        return {feature.on: True, feature.off: False}.get(value)

    def with_feature(self, group: bytes, value: int) -> State:
        """Return a copy with a new feature value."""
        values = dict(self.features) | {group: value}
        return replace(self, features=tuple(sorted(values.items())))


class Parser:
    """Reassemble frames from notifications."""

    def __init__(self) -> None:
        self._buffer = b""

    def feed(self, data: bytes) -> list[bytes]:
        """Return the bodies of all complete, valid frames."""
        self._buffer += data
        bodies: list[bytes] = []
        while (start := self._buffer.find(HEADER)) >= 0:
            self._buffer = self._buffer[start:]
            if len(self._buffer) < 4:
                return bodies
            length = int.from_bytes(self._buffer[2:4], "little")
            end = 4 + length + 1
            if end > MAX_FRAME:
                self._buffer = self._buffer[2:]
                continue
            if len(self._buffer) < end:
                return bodies
            frame = self._buffer[:end]
            if sum(frame[2:]) & 0xFF:
                self._buffer = self._buffer[2:]
                continue
            bodies.append(frame[4:-1])
            self._buffer = self._buffer[end:]
        self._buffer = self._buffer[-1:] if self._buffer.endswith(b"\x55") else b""
        return bodies


def apply(state: State, body: bytes) -> State:
    """Update the state from one frame body."""
    # Full status, answer to INIT_FRAMES[2].
    if body[:3] == b"\x10\x03\x52" and len(body) >= 100:
        state = state.with_feature(b"\x01\x06", _u16(body, 32))
        state = state.with_feature(b"\x02\x03", _u16(body, 72))
        return replace(
            state,
            volume_max=body[22] or state.volume_max,
            volume=body[24],
            muted=_muted(body[26], state.muted),
            sound_mode=body[20],
            source=_u16(body, 98),
        )
    if len(body) == 8 and body[:3] == b"\x07\x01\x22":
        return replace(state, source=int.from_bytes(body[3:7], "little"))
    if len(body) == 8 and body[2] == 0x21 and body[:2] in _FEATURE_GROUPS:
        return state.with_feature(body[:2], int.from_bytes(body[3:7], "little"))
    if len(body) == 8 and body[0] == 0x01:
        kind, value = body[1:3], int.from_bytes(body[3:7], "little")
        if kind in (b"\x05\x21", b"\x05\x51"):
            # 0x73 while something plays, 0 otherwise. Follows about 2 s late.
            return replace(state, playing=body[5] != 0)
        if kind == b"\x02\x22":
            # The volume byte sits behind two zero bytes.
            return replace(state, volume=body[5])
        if kind == b"\x02\x24":
            return replace(state, muted=_muted(value, state.muted))
        if kind == b"\x01\x23":
            return replace(state, sound_mode=value)
    return state


_FEATURE_GROUPS = {feature.group for feature in FEATURES.values()}


def _u16(data: bytes, start: int) -> int:
    return int.from_bytes(data[start : start + 2], "little")


def _muted(value: int, fallback: bool | None) -> bool | None:
    return {1: True, 2: False}.get(value, fallback)
