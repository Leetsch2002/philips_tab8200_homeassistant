import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.config_entries import SOURCE_BLUETOOTH
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from custom_components.philips_soundbar_ble.protocol import FEATURES, INIT_FRAMES, SOURCES, Key, key_frame, short_frame
from custom_components.philips_soundbar_ble import client as C

D = "philips_soundbar_ble"; A = "AA:BB:CC:DD:EE:FF"; MP = "media_player.philips_tab8200"

@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations, mock_bluetooth_adapters, mock_bleak_scanner_start): yield

class Bar:
    """Fake soundbar."""
    def __init__(self): self.vol, self.muted, self.mode, self.is_connected, self.sent, self.max = 7, False, 0, False, [], 31
    async def connect(self, cls, dev, name, disc, **k): self.disc = disc; self.is_connected = True; return self
    async def start_notify(self, u, cb): self.cb = cb
    async def disconnect(self): self.is_connected = False
    awake, order = False, [4, 1, 2, 0x40]
    def next_mode(self):
        if self.awake: self.order = self.order[1:] + self.order[:1]
        self.awake = True
        return bytes([self.order[0], 0, 0, 0])
    def push(self, f):
        for i in range(0, len(f), 9): self.cb(None, bytearray(f[i:i+9]))
    def rep(self, a, b, v): self.push(short_frame(bytes([1, a, b]) + v))
    async def write_gatt_char(self, u, f, response):
        self.sent.append(f)
        if f == INIT_FRAMES[2]:
            body = bytearray(276); body[:3] = b"\x10\x03\x52"; body[22] = 31; body[24] = self.vol; body[26] = 2; body[20] = 4; body[32] = 2; body[72] = 0x10; body[98] = 8
            d = (len(body)).to_bytes(2, "little") + bytes(body); self.push(b"\x55\xaa" + d + bytes([-sum(d) & 255]))
        if f[4:7] == b"\x01\x02\x12": self.vol = f[9]; self.rep(2, 0x22, f[7:11])
        if f[4:7] == b"\x07\x01\x12": self.push(short_frame(b"\x07\x01\x22" + f[7:11]))
        if f[6] == 0x11 and f[4:6] in (b"\x02\x03", b"\x01\x06"): self.push(short_frame(f[4:6] + b"\x21" + f[7:11]))
        if f == INIT_FRAMES[5]: self.push(short_frame(b"\x01\x05\x51" + bytes(4)))
        for k in Key:
            if f == key_frame(k):
                if k in (Key.VOLUME_UP, Key.VOLUME_DOWN):
                    n = max(0, min(self.max, self.vol + (1 if k == Key.VOLUME_UP else -1)))
                    if n != self.vol: self.vol = n; asyncio.get_running_loop().call_soon(self.rep, 2, 0x22, bytes([0, 0, n, 0]))
                if k == Key.MUTE: self.muted = not self.muted; self.rep(2, 0x24, bytes([1 if self.muted else 2, 0, 0, 0]))
                if k == Key.SOUND_MODE: self.rep(1, 0x23, self.next_mode())
                if k == Key.POWER: self.is_connected = False; self.disc(self)

@pytest.fixture
async def bar(hass):
    b = Bar(); assert await async_setup_component(hass, "bluetooth", {})
    with patch.object(C, "establish_connection", b.connect), patch.object(C.bluetooth, "async_ble_device_from_address", return_value=MagicMock()), patch.object(C.bluetooth, "async_address_present", return_value=True):
        e = MockConfigEntry(domain=D, title="Philips TAB8200", data={"address": A}, unique_id=A); e.add_to_hass(hass)
        assert await hass.config_entries.async_setup(e.entry_id); await hass.async_block_till_done()
        assert hass.states.get(MP).state == "off"
        e.runtime_data.seen(); await hass.async_block_till_done(wait_background_tasks=True)
        b.entry = e; yield b
        await hass.config_entries.async_unload(e.entry_id); await hass.async_block_till_done()
        assert not b.is_connected

async def call(hass, s, **d): await hass.services.async_call("media_player", s, {"entity_id": MP, **d}, blocking=True)

async def test_state_and_commands(hass, bar):
    s = hass.states.get(MP); assert s.state == "paused" and s.attributes["volume_level"] == 7/31 and s.attributes["is_volume_muted"] is False
    assert bar.sent == list(INIT_FRAMES)
    await call(hass, "volume_set", volume_level=12/31); assert bar.vol == 12
    assert hass.states.get(MP).attributes["volume_raw"] == 12
    await call(hass, "volume_set", volume_level=9/31); assert bar.vol == 9
    await call(hass, "volume_set", volume_level=1); assert bar.vol == 31; await call(hass, "volume_down"); await hass.async_block_till_done(); assert hass.states.get(MP).attributes["volume_raw"] == 30
    n = len(bar.sent); await call(hass, "volume_mute", is_volume_muted=True); await call(hass, "volume_mute", is_volume_muted=True)
    assert len(bar.sent) == n + 1 and hass.states.get(MP).attributes["is_volume_muted"]
    await call(hass, "media_next_track"); assert bar.sent[-1] == key_frame(Key.NEXT)
    b = [x for x in hass.states.async_entity_ids("button")]; await hass.services.async_call("button", "press", {"entity_id": b[0]}, blocking=True)
    await hass.services.async_call("button", "press", {"entity_id": b[0]}, blocking=True)
    assert hass.states.get(MP).attributes["sound_mode_raw"] == 1

async def test_off_then_no_toggle_back_on(hass, bar):
    await call(hass, "turn_off"); assert hass.states.get(MP).state == "off"
    n = len(bar.sent); await call(hass, "turn_off"); assert len(bar.sent) == n
    bar.entry.runtime_data.seen(); await hass.async_block_till_done(wait_background_tasks=True); assert not bar.is_connected
    with pytest.raises(HomeAssistantError): await call(hass, "volume_up")

async def test_release_for_app(hass, bar):
    sw = "switch.philips_tab8200_bluetooth_connection"
    await hass.services.async_call("switch", "turn_off", {"entity_id": sw}, blocking=True)
    assert not bar.is_connected and hass.states.get(MP).state == "unavailable"
    bar.entry.runtime_data.seen(); await hass.async_block_till_done(wait_background_tasks=True); assert not bar.is_connected
    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True); await hass.async_block_till_done(wait_background_tasks=True)
    assert bar.is_connected and hass.states.get(MP).state == "paused"

async def test_drop_reconnects(hass, bar):
    bar.is_connected = False; bar.disc(bar); await hass.async_block_till_done(); assert hass.states.get(MP).state == "off"
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=10)); await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(MP).state == "paused"

async def test_flow(hass):
    assert await async_setup_component(hass, "bluetooth", {})
    i = MagicMock(address=A); i.name = "Philips TAB8200-LE"
    r = await hass.config_entries.flow.async_init(D, context={"source": SOURCE_BLUETOOTH}, data=i); assert r["step_id"] == "confirm"
    with patch(f"custom_components.{D}.async_setup_entry", return_value=True):
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
        await hass.async_block_till_done()
    assert r["type"] == "create_entry" and r["data"] == {"address": A}
    r = await hass.config_entries.flow.async_init(D, context={"source": "user"}); assert r["reason"] == "no_devices_found"

async def test_source_features_diagnostics(hass, bar):
    from custom_components.philips_soundbar_ble.diagnostics import async_get_config_entry_diagnostics as diag
    s = hass.states.get(MP).attributes; assert s["source"] == "bluetooth" and s["sound_mode_raw"] == 4 and s["source_list"] == list(SOURCES)
    for n in SOURCES:
        await call(hass, "select_source", source=n); assert hass.states.get(MP).attributes["source"] == n
    for e, first in (("switch.philips_tab8200_surround", "off"), ("switch.philips_tab8200_dialogue_enhancement", "on")):
        assert hass.states.get(e).state == first
        for a in ("on", "off", "on"):
            await hass.services.async_call("switch", "turn_" + a, {"entity_id": e}, blocking=True); assert hass.states.get(e).state == a
    d = await diag(hass, bar.entry); assert d["connected"] and any(" tx " in x for x in d["log"]) and any(" rx " in x for x in d["log"])

async def test_playback(hass, bar):
    from homeassistant.components.media_player import MediaPlayerEntityFeature as F
    st = lambda: hass.states.get(MP)
    n = lambda: sum(f == key_frame(Key.PLAY_PAUSE) for f in bar.sent)
    assert st().attributes["supported_features"] & F.NEXT_TRACK and st().attributes["supported_features"] & F.PREVIOUS_TRACK
    await call(hass, "media_play"); assert st().state == "playing" and n() == 1
    await call(hass, "media_play"); assert n() == 1
    bar.rep(5, 0x21, bytes([0, 0, 0x73, 0])); assert st().state == "playing"
    await call(hass, "media_pause"); assert st().state == "paused" and n() == 2
    bar.rep(5, 0x21, bytes(4)); assert st().state == "paused"
    await call(hass, "media_play_pause"); assert st().state == "playing" and n() == 3
    await call(hass, "select_source", source="hdmi_arc"); assert st().state == "on" and not st().attributes["supported_features"] & (F.PLAY | F.NEXT_TRACK)

async def test_release_while_connecting(hass, bar):
    """Turning the switch off must win against a connection attempt."""
    c = bar.entry.runtime_data; await c.disconnect(); gate = asyncio.Event()
    async def slow(*a, **k): await gate.wait(); return await bar.connect(*a, **k)
    with patch.object(C, "establish_connection", slow):
        c.seen(); await asyncio.sleep(0.01); assert c._connect_lock.locked()
        async with asyncio.timeout(2): await c.set_enabled(False)
        gate.set(); await hass.async_block_till_done(wait_background_tasks=True)
        assert not bar.is_connected and not c.connected
        c.advertised(-50); assert not c.connected and any("advertisement rssi -50" in x for x in c.log)

async def test_sound_modes(hass, bar):
    with patch.object(C, "SOUND_MODE_TIMEOUT", 0.05):
        for m in ("voice", "movie", "stadium", "music", "music"):
            await call(hass, "select_sound_mode", sound_mode=m); assert hass.states.get(MP).attributes["sound_mode"] == m
        with patch.object(Bar, "next_mode", lambda self: bytes([1, 0, 0, 0])), pytest.raises(HomeAssistantError):
            await call(hass, "select_sound_mode", sound_mode="movie")

@pytest.mark.parametrize("lang", ["en", "de"])
async def test_translations(hass, bar, lang):
    """Every source, sound mode and error has a text."""
    from homeassistant.helpers.translation import async_get_translations
    from custom_components.philips_soundbar_ble.protocol import SOUND_MODES
    e = await async_get_translations(hass, lang, "entity", [D]); x = await async_get_translations(hass, lang, "exceptions", [D])
    for a, names in (("source", SOURCES), ("sound_mode", SOUND_MODES)):
        for n in names: assert e[f"component.{D}.entity.media_player.soundbar.state_attributes.{a}.state.{n}"]
    for k in ("not_connected", "command_failed", "mute_unknown", "sound_mode_not_reached"): assert x[f"component.{D}.exceptions.{k}.message"]
    assert hass.states.get(MP).name == "Philips TAB8200"
