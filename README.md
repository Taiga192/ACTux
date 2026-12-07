# ACTux

**A native Linux combat tracker and overlay host for Final Fantasy XIV.**
ACTux does the job of ACT (Advanced Combat Tracker) and OverlayPlugin without Windows, Wine or Dalamud: your DPS meter,
cactbot timelines and callouts run as transparent windows above the game.

> **Note:** Third-party tools are against the FFXIV Terms of Service. As with ACT and IINACT, you use ACTux at your own risk.

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Getting started](#getting-started)
- [The settings window](#the-settings-window)
- [Packet sources](#packet-sources)
- [After a game patch](#after-a-game-patch)
- [Troubleshooting](#troubleshooting)
- [Uninstalling](#uninstalling)
- [How it works](#how-it-works)
- [Project status](#project-status)
- [Credits and licenses](#credits-and-licenses)

## Features

- **The real parser.** ACTux runs ravahn's unmodified FFXIV_ACT_Plugin, the same parser ACT uses, in a native .NET process.
  Its output was compared line by line with IINACT.
- **Your usual overlays.** It serves the OverlayPlugin WebSocket API, so cactbot (raidboss, oopsy, …), mopimopi, Kagerou,
  Ember, enmity overlays, target bars and the rest of OverlayPlugin's list work unchanged.
- **Overlays above the game.** They are transparent, click-through windows on the monitor of your choice. You can move and
  resize them in the settings window or directly over the game, and on KDE Plasma they hide when the game isn't focused.
- **Callouts.** cactbot's text-to-speech plays through Google TTS, eSpeak NG or Piper on the audio output you pick.
- **Triggernometry.** Trigger packs from Triggernometry repositories run in the background, without a window of their
  own, and speak through the same callouts. You pick packs and switch triggers on and off in the settings window.
- **Start at any time.** With the Deucalion packet source you can start or restart ACTux in the middle of a session.
- **Fight history.** Every finished fight is kept with per-player numbers and the boss's remaining HP.
- **FFLogs-ready logs.** Network logs are written in ACT's format, checksums included, to a folder of your choice.
- **Anti-AFK.** Optionally keeps the game from logging you out in long login queues.
- **Safe updates.** ACTux updates itself from GitHub and installs new versions of the parser and its helpers when it
  starts. While it runs, it checks every 30 minutes and right after a game patch, and tells you in the settings window
  when something new is out. It never restarts on its own. Everything is built and tested against your game first, and
  you can roll back.

## Requirements

| What | Why |
|---|---|
| A Wayland desktop with **layer-shell**: KDE Plasma, Hyprland, Sway, … (**not GNOME**) | overlay windows above the game |
| .NET 10 SDK, gcc | building the parser host |
| Python 3 with PySide6 and Qt WebEngine, layer-shell-qt | overlays and settings window |
| mpv, PipeWire (`pactl`) | callouts and sounds |
| Wireshark's `dumpcap`, your user in the `wireshark` group | network capture without root |
| umu-launcher (`umu-run`) | Deucalion packet source (recommended) and Triggernometry |

**Arch / CachyOS**

```sh
sudo pacman -S dotnet-sdk gcc pyside6 qt6-webengine layer-shell-qt mpv wireshark-cli umu-launcher
sudo usermod -aG wireshark $USER
```

**Fedora**

```sh
sudo dnf install dotnet-sdk-10.0 gcc python3-pyside6 layer-shell-qt mpv wireshark-cli
sudo usermod -aG wireshark $USER
```

**Ubuntu**

```sh
sudo apt install dotnet-sdk-10.0 gcc liblayershellqtinterface mpv wireshark-common pulseaudio-utils
pip install PySide6
sudo usermod -aG wireshark $USER
```

Log out and back in after `usermod`, so the group change applies. On Fedora and Ubuntu, install umu-launcher from its
[releases](https://github.com/Open-Wine-Components/umu-launcher/releases).

Optional, for offline callouts: `espeak-ng`, or `piper-tts` with a voice model.

## Installation

```sh
git clone https://github.com/Taiga192/ACTux.git
cd ACTux
./install.sh
```

The installer:

1. checks the requirements and tells you exactly what's missing (it never uses `sudo` itself),
2. downloads ravahn's FFXIV_ACT_Plugin, Unscrambler, Deucalion and Triggernometry from GitHub, shows their SHA-256 and
   compares it with the digest GitHub publishes where there is one,
3. builds everything and tests it against your installed game,
4. adds **ACTux** to your application menu.

The installer looks for the game in the usual XIVLauncher, Steam and Lutris locations. If yours is somewhere else, start
the game once before installing (the installer reads the folder from the running game), or point it at the game:

```sh
FFXIV_EXE=/path/to/game/ffxiv_dx11.exe ./install.sh
```

## Getting started

1. Start **ACTux** from your application menu.
   This starts the parser in the background, the overlay windows and the settings window.
2. Start the game as usual. With the default packet source, it doesn't matter which one you start first.
3. In the settings window, open **Overlays**, pick an overlay from the list (for example *cactbot → raidboss* or
   *DPS meter → mopimopi*) and click **Add**.
4. Drag the new overlay into place on the monitor preview, or tick **Move/resize in game** and drag it over the game.
   Untick it again when you're done.
5. For spoken callouts, open the **cactbot** page and set the alert output to *TTS only* or *Text and TTS*.
   Use **Audio** to pick the output device and voice.
6. Optional: for Triggernometry trigger packs, open **Triggernometry**, tick *Run Triggernometry trigger packs* and use
   **Add repository…**.

The **Status** page shows whether the game, packets and overlays are seen. If something doesn't work, start there.

Closing the settings window keeps ACTux running in the system tray. Use **Quit ACTux** in the tray menu to stop everything.
Starting ACTux again while it runs just brings the window back.

Prefer a terminal? `./start.sh` runs the same thing and prints the parser's output there.

## The settings window

| Page | What you can do |
|---|---|
| **Overlays** | Add OverlayPlugin and cactbot overlays or any URL. Set position, size, monitor, opacity, zoom and click-through. Changes apply immediately. |
| **History** | Finished fights of the day (pick earlier days in the Day box) with duration, boss HP left, DPS and deaths, plus a per-player table. |
| **cactbot** | cactbot's own configuration: triggers, timelines, alert output, callout texts. |
| **Triggernometry** | Turn Triggernometry on, add trigger repositories from its list or by address, import shared triggers, switch folders and triggers on and off, test a trigger. *Advanced editor…* opens Triggernometry's own editor for writing triggers. |
| **Audio** | Output device, volume, mute, TTS engine, language, voice, speed and a test button. |
| **Connection** | WebSocket port and the websites allowed to connect. |
| **Parser** | Who counts in the DPS meter (party, party and alliance, everyone, only you), packet source, encounter timeout, the folder for combat logs and recordings, and automatic cleanup. |
| **Anti-AFK** | Presses Left Ctrl in the game every couple of minutes, but only while the game is in the background or idle. Works even when the parser isn't updated yet. |
| **Updates** | Versions, installing updates at start on or off, and checking, installing and rolling back by hand. |
| **Status** | Game, opcodes, packet source, connected overlays and recent errors. Start and stop the parser. |
| **Console** | The parser's output. |
| **Notifications** | Update news and problems, with **Restart now** when an update is ready. |
| **About** | The build you're running, the GitHub page and a link to support the project on Ko-fi. |

## Packet sources

ACTux can get the game's network data in two ways. Choose on the **Parser** page.

**Deucalion (default)**
[Deucalion](https://github.com/ff14wed/deucalion) is the component ACT uses on Windows. It's loaded into the game and
passes on packets the game has already decoded. That means you can start or restart ACTux at any time, even in the
middle of a duty. ACTux loads it through a small helper that runs in the game's Wine/Proton prefix via `umu-run`. The
network capture keeps running as a backup.

**Network capture only**
Nothing is loaded into the game. FFXIV sends the decryption keys only at login, so ACTux must be running **before you log
in to a character**. If you started it later, log out to the title screen and back in.

## After a game patch

Each patch can change the game's network format. Updates for the parser usually appear within a day or two of a patch;
anti-AFK keeps working in the meantime.

ACTux checks GitHub every 30 minutes while it runs, and as soon as it sees that the game was patched. When something
new is out, a popup and an entry on the **Notifications** page tell you. ACTux never restarts on its own, so a fight is
never interrupted: click **Restart now** when it suits you, or just start ACTux the next time you play. With
**Install updates when ACTux starts** on (the default), every start installs what's new. The new version is tested
against the patched game before it replaces the old one; if the test fails, the old version stays and you get a
notification. **Roll back** on the **Updates** page undoes an update.

You can also open **Updates**, click **Check for updates**, then **Install update…**; ACTux asks to restart when it's
done.

ACTux updates itself only when your copy has no local changes and no commits that aren't on GitHub, so a copy you
develop in is left alone. The result of the last automatic run is in `logs/update.log`, the background checks are in
`logs/autoupdate.log` and restarts in `logs/restart.log`.

The **Notifications** page collects update news and problems: new versions, failed updates, a game patch the parser
doesn't support yet. New ones also pop up when the settings window is open (or the next time you open it).

From a terminal: `./update.py`, `./update.py --check` or `./update.py --rollback`.

## Troubleshooting

**Overlays don't appear.**
Your desktop needs Wayland with layer-shell support: KDE Plasma, Hyprland and Sway work, GNOME doesn't. Check that
**Overlays** shows "Overlay windows are running", and use **Restart overlays** if not. On KDE Plasma, overlays are hidden
while another window is focused. You can turn that off on the Overlays page.

**Overlays show no data.**
Look at the **Status** page. If you use *Network capture only* and "Decryption keys" says *not yet*, log out to the title
screen and back in. If "Opcodes" reports a missing file, run an update.

**An overlay page can't connect.**
Its website has to be listed on the **Connection** page. Adding an overlay through the settings does this automatically.
Custom pages need their address added there.

**IINACT is running too.**
That's fine. IINACT uses port 10501, ACTux uses 10601.

**No callouts.**
Set cactbot's alert output to a TTS option on the **cactbot** page, check that **Audio** isn't muted, and use the test
button. Google TTS needs an internet connection; eSpeak NG and Piper work offline.

**Deucalion doesn't connect after a patch.**
Deucalion may need an update for the new patch. Check **Updates**. Until then, choose *Network capture only* and log in
after starting ACTux.

**Triggernometry stays on "Starting…".**
The first start creates a small Wine prefix of its own (in `state/triggernometry/`) and can take a minute. If it never
finishes, look at `logs/triggers.log` and `logs/triggers-wine.log`. Triggers from repositories can't run scripts or
start programs; that is Triggernometry's default for downloaded packs.

**Logs from older versions are rejected by FFLogs.**
Logs written before 2026-12-02 lack checksums. Repair them with `python3 tools/fixlog.py logs/<file>.log`.

The parser's output is in `logs/host.log` (also on the **Console** page), and the overlays log to `logs/overlays.log`.

## Uninstalling

```sh
rm ~/.local/share/applications/actux.desktop
rm -r ~/.local/share/overlays.py ~/.cache/overlays.py ~/.local/share/ACTux ~/.cache/ACTux ~/.cache/actux-fontconfig
rm -r /path/to/ACTux
```

The second line removes the overlays' browser data (such as settings saved by the overlay pages) and caches. Your settings, fight
history and logs live in the `state/` and `logs/` folders inside the ACTux folder.

## How it works

```
game ──packets──► dumpcap ──► Oodle (the game's own code, mapped read-only) ──► Unscrambler ──┐
game ──Deucalion pipe──► actbridge.exe (Wine) ──TCP──────────────────────────────────────────┤
game memory ──read-only (process_vm_readv)───────────────────────────────────────────────────┤
                                                                                              ▼
                                       ravahn's FFXIV_ACT_Plugin (unmodified) ──► log lines / combat data
                                                                                              ▼
                       OverlayPlugin-compatible WebSocket (127.0.0.1:10601) ──► overlays (Qt WebEngine windows)
                                                                                              └──► Triggernometry (Wine)
```

Triggernometry runs unmodified as well. A small .NET Framework program takes the place of ACT: it reads log lines,
zone, combat state and the party list from the WebSocket, and sends speech and sounds back to it. The settings window
talks to it on 127.0.0.1:10612.

Apart from loading Deucalion, ACTux never writes to the game: memory is only read and the game files are untouched.
The WebSocket accepts connections only from websites on the allowed list, so other pages open in your browser can't read
your combat data.

| Path | Contents |
|---|---|
| `host/` | the parser host (.NET 10): plugin loader, capture, DPS engine, WebSocket server, Deucalion client |
| `native/` | small C helpers: read-only memory access, running the game's Oodle codec |
| `bridge/` | `actbridge.exe`, runs in the game's prefix: loads Deucalion, relays its data, anti-AFK |
| `triggers/`, `triggers.py` | runs Triggernometry headless under Wine (umu) in its own prefix, fed from the WebSocket |
| `overlays.py`, `overlay/` | overlay windows (PySide6, QML, layer-shell) |
| `settings.py` | settings window |
| `tts.py` | callouts and sounds |
| `update.py`, `install.sh` | installer and updater |
| `autoupdate.py`, `restart.py`, `notifications.py` | background update checks, restarting ACTux, notifications |
| `web/overlayplugin/` | OverlayPlugin's bundled overlays (enmity, target bars, miniparse) |
| `opcodes/` | opcode overrides per game version |
| `state/`, `logs/` | your settings, history and logs (combat logs and recordings go here unless you pick another folder). Recordings can contain chat, so keep them private. |

**Environment variables:** `ACT_PORT` (WebSocket port), `ACT_NO_OVERLAYS=1` and `ACT_NO_SETTINGS=1` (start without
overlay windows or settings window).

**Testing modes:** `dotnet host/out-new/acthost.dll replay <pcap>` re-parses a recording, and
`dotnet host/out-new/acthost.dll check <path to ffxiv_dx11.exe>` runs the compatibility checks.

## Project status

ACTux is used daily on CachyOS with KDE Plasma 6 (Wayland), XIVLauncher.Core, GE-Proton and umu. Other distributions,
launchers and compositors should work but haven't been tested yet. Reports are welcome.

Not supported yet: other ACT plugins. Triggernometry's on-screen auras (images and text drawn over the game) are untested.

## Credits and licenses

ACTux is released under the MIT license (see `LICENSE`).

Included in this repository:
- [Unscrambler](https://github.com/perchbirdd/Unscrambler) by perchbirdd, WTFPL (`third_party/Unscrambler`)
- [OverlayPlugin](https://github.com/OverlayPlugin/OverlayPlugin), MIT: its overlay pages (`web/overlayplugin`), its job
  gauge structures (`third_party/OverlayPlugin/JobGauge`), and ports of its memory readers and extra log lines
  (`host/Enmity.cs`, `host/Extra.cs`)
- [cactbot](https://github.com/OverlayPlugin/cactbot), Apache-2.0: its job gauge structures for the *jobs* overlay
  (`third_party/cactbot`)
- opcode overrides from [IINACT](https://github.com/marzent/IINACT) and OverlayPlugin

Downloaded to your machine by the updater (not part of this repository):
- [FFXIV_ACT_Plugin](https://github.com/ravahn/FFXIV_ACT_Plugin) by ravahn (closed source, includes Machina and Newtonsoft.Json)
- [Deucalion](https://github.com/ff14wed/deucalion) by ff14wed, GPL-3.0
- [Triggernometry](https://github.com/paissaheavyindustries/Triggernometry) by Paissa Heavy Industries, MIT

The anti-AFK feature follows the idea of NightmareXIV's [AntiAfkKick](https://github.com/NightmareXIV/AntiAfkKick); the
code is independent. Overlays such as cactbot, mopimopi and Kagerou are loaded from their own websites.

FINAL FANTASY is a registered trademark of Square Enix Holdings Co., Ltd. ACTux is not affiliated with Square Enix, ACT,
ravahn, OverlayPlugin or cactbot.
