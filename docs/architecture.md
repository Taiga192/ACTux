# How ACTux works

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

ACTux has three kinds of parts:

- **The host** (`host/`, .NET 10 or newer, native Linux). It loads ravahn's FFXIV_ACT_Plugin unmodified, feeds it packets from
  one of the packet sources, keeps the DPS numbers and serves everything on an OverlayPlugin-compatible WebSocket.
- **Wine helpers.** `bridge/` (`actbridge.exe`) runs inside the game's Wine prefix: it loads Deucalion, relays its data
  to the host and does anti-AFK. `triggers/` (`actux-triggers.exe`) runs Triggernometry unmodified in its own prefix and
  takes the place of ACT for it: log lines, zone, combat state and the party list come from the WebSocket, and speech
  and sounds go back to it. The settings window talks to it on 127.0.0.1:10612.
- **The desktop app** (`actux/`, Python and PySide6). Overlay windows, the settings window, text to speech, the updater
  and a few small background helpers. Each part is its own process; they share state through files in `state/`.

Apart from loading Deucalion, ACTux never writes to the game: memory is only read and the game files are untouched.
The WebSocket accepts connections only from websites on the allowed list, so other pages open in a browser can't read
combat data.

## Layout

| Path | Contents |
|---|---|
| `start.sh`, `install.sh` | starting ACTux and installing it; the only entry points players use |
| `actux/` | the desktop app, see below |
| `host/` | the parser host: plugin loader, capture, DPS engine, WebSocket server, Deucalion client |
| `bridge/` | `actbridge.exe` for the game's Wine prefix |
| `triggers/` | the Triggernometry runner |
| `native/` | small C helpers: read-only memory access, running the game's Oodle codec |
| `opcodes/` | opcode overrides per game version |
| `web/overlayplugin/` | OverlayPlugin's bundled overlays (enmity, target bars, miniparse) |
| `third_party/` | code from other projects, each under its own license |
| `tools/` | developer tools: log repair, Browsingway import, plugin metadata extraction |
| `docs/` | documentation for contributors |

Not in the repository, created on your machine:

| Path | Contents |
|---|---|
| `plugins/`, `deucalion/`, `triggernometry/` | downloaded by the updater; never commit or redistribute them |
| `state/` | settings, overlay list, history, Wine prefix for Triggernometry, notifications |
| `logs/` | logs of every part, combat logs and recordings (unless another folder is picked). Recordings can contain chat. |
| `host/out-new/`, `host/out-next/`, `host/out-prev/` | the host build in use, the next one (switched to at start) and the previous one |

## The desktop app

Scripts in `actux/` that are started as programs:

| File | What it does |
|---|---|
| `settings.py` | the settings window: the window, tray icon and page list. Pages live in `pages/`. |
| `overlays.py`, `overlay/Overlay.qml` | overlay windows (Qt WebEngine, layer-shell) |
| `tts.py` | speaks a callout or plays a sound; started by the host for every callout |
| `update.py` | installer and updater: ACTux itself, the parser, Unscrambler, Deucalion, Triggernometry |
| `autoupdate.py` | checks for updates while ACTux runs and posts notifications; never restarts anything |
| `restart.py` | stops every part of ACTux and starts it again; only run when the player asks |
| `antiafk.py` | anti-AFK, through the bridge |
| `triggers.py` | starts, stops and talks to the Triggernometry runner |

Shared modules:

| File | What it holds |
|---|---|
| `paths.py` | where the repository, `state/` and `logs/` are; use it instead of building paths from `__file__` |
| `common.py` | settings defaults, reading and writing state files, finding ACTux processes |
| `widgets.py` | small Qt helpers shared by the settings pages |
| `notifications.py` | the notification list shown in the settings window; any part may add to it |
| `gamepath.py` | finding the game folder and its version |

`tts.py` is started with `python3 -I`, so it can't import the other modules and works out its paths on its own.

### Adding a settings page

1. Add `actux/pages/<name>.py` with a `QWidget` subclass whose constructor takes the main window.
2. Add it to `MainWindow.PAGES` in `actux/settings.py`. Order there is the order in the sidebar; Notifications and
   About stay last.
3. Store values with `main_window.put(('key',), value)` and add a default to `DEFAULTS` in `common.py`.

## Processes and state files

`start.sh` runs the updater, then starts the host and, next to it, the overlays, anti-AFK, the update checks,
Triggernometry (if turned on) and the settings window. Overlays and the update checks quit when the host is gone.

| File in `state/` | Written by | Read by |
|---|---|---|
| `settings.json` | settings window | everything |
| `overlays.json` | settings window | overlays |
| `zone.txt`, `combat.txt` | host | settings window |
| `notifications.json` | updater, update checks | settings window |
| `installed.json` | updater | updater, settings window |
| `*.pid` | each part, for itself | the others, to find it |

Processes are always found by exact PID, either from a pid file or by matching the script path inside this checkout.

## Testing without the game

- `dotnet host/out-new/acthost.dll replay <pcap>` re-parses a recording.
- `dotnet host/out-new/acthost.dll check <path to ffxiv_dx11.exe>` runs the compatibility checks.
- `ACT_PORT`, `ACT_OVERLAYS`, `ACT_NO_OVERLAYS=1` and `ACT_NO_SETTINGS=1` let a second copy run next to your real one.
