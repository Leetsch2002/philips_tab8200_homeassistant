# Philips TAB8200 soundbar for Home Assistant

Control a Philips TAB8200 soundbar from Home Assistant over Bluetooth Low Energy. It works locally, with no cloud and no Philips account.

> [!IMPORTANT]
> **This integration was developed by AI and tested by a human.** The code, the protocol analysis and this README were written by Claude (Anthropic). A human tested it on one real TAB8200.
>
> **Use it at your own risk.** There is no warranty, and the repository owner accepts no liability for any damage or problem that comes from using it. See [LICENSE](LICENSE).

*[Hinweis auf Deutsch](#hinweis-auf-deutsch)*

## What it can do

| Entity | Function |
|---|---|
| Media player | Turn off, volume, mute, source, sound mode |
| Media player, on Bluetooth and USB sources | Also play/pause, next and previous track, playback state |
| Switch "Surround" | Surround on or off |
| Switch "Dialogue enhancement" | Dialogue enhancement on or off |
| Button "Next sound mode" | Steps to the next sound mode |
| Switch "Bluetooth connection" | Turn it off to release the soundbar for the Philips app |

State changes made with the remote show up in Home Assistant by themselves. The integration is available in English and German.

In automations, use these values:

- `source`: `hdmi_arc`, `bluetooth`, `le_audio`, `optical`, `usb`, `aux`
- `sound_mode`: `movie`, `music`, `voice`, `stadium`

## Limitations

- **It cannot turn the soundbar on.** In standby the soundbar does not accept a Bluetooth connection. Use the remote, or let the TV turn it on over HDMI-CEC.
- **The Philips app and Home Assistant cannot be connected at the same time.** Turn off the "Bluetooth connection" switch before you open the app.
- "Off" means that Home Assistant has no connection. It therefore also shows "off" when the soundbar is out of range or the app is connected.
- On HDMI, optical and the audio input, Home Assistant does not know whether something is playing.
- Bass and treble are not supported.

## Requirements

- Home Assistant 2026.10 or newer. The automated tests ran on 2026.10.4, the soundbar was tested with 2026.12.3.
- A Bluetooth adapter or an [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy/) with active connections, in range of the soundbar.

Only the TAB8200 was tested. Other Philips soundbars are not detected.

## Installation

**With the Marketplace (Home Assistant 2026.11 or newer)**

The Marketplace is built into Home Assistant and replaces HACS.

1. Go to *Settings → Marketplace* and select *Add from link* at the top right. The Marketplace may ask you to connect your GitHub account.
2. Under *GitHub link*, enter `Leetsch2002/philips_tab8200_homeassistant` and select *Add*. If it asks for the type, choose the integration type.
3. Open the project and install it.

**By hand**

1. Copy `custom_components/philips_soundbar_ble` into the `custom_components` folder of your Home Assistant configuration.
2. Restart Home Assistant.

**Setup**

1. Turn the soundbar on and make sure that the Philips app is not connected.
2. Home Assistant should discover it under *Settings → Devices & services*. Otherwise choose *Add integration* and search for "Philips Soundbar (Bluetooth)".

## Tip: soundbar turns off while the TV is paused

The soundbar goes to standby after about 15 minutes without sound. According to the manual, holding the standby button for 8 seconds while the soundbar is on turns this auto standby off, and doing it again turns it back on. There is no documented confirmation signal, and here it took more than one attempt. To check, select the optical input and wait 17 minutes without sound.

## Problems

Please open an [issue](https://github.com/Leetsch2002/philips_tab8200_homeassistant/issues) and attach the diagnostics file (*Settings → Devices & services → Philips Soundbar → ⋮ → Download diagnostics*). It contains the recent Bluetooth traffic with the soundbar. There is no promise of support.

## Development

The protocol was worked out from Bluetooth captures of the Philips app and is described in [`protocol.py`](custom_components/philips_soundbar_ble/protocol.py). The tests use a simulated soundbar:

```
pip install -r requirements_test.txt
pytest
```

## Hinweis auf Deutsch

**Diese Integration wurde von einer KI (Claude von Anthropic) entwickelt und von einem Menschen an einer echten TAB8200 getestet.** Die Nutzung erfolgt auf eigene Gefahr. Es gibt keine Gewährleistung, und der Eigentümer dieses Repositorys übernimmt keine Haftung für Schäden oder Probleme, die durch die Nutzung entstehen. Es gilt die [MIT-Lizenz](LICENSE).

## License and trademarks

[MIT](LICENSE). This is an unofficial project. It is not affiliated with, endorsed by or supported by Philips or the maker of the soundbar. Philips is a trademark of its owner.
