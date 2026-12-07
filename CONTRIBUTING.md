# Contributing to ACTux

Thanks for helping out. Bug reports, testing on other distributions and desktops, fixes and new features are all
welcome.

## Reporting bugs

Open an issue at https://github.com/Taiga192/ACTux/issues (the settings window has a **Report a bug** button on the
**About** page). Say what you did, what you expected and what happened, plus your distribution, desktop, launcher and
Proton version. The **Status** page shows the game version and packet source.

Logs in `logs/` help a lot, but read them before you attach them:

- `host.log`, `overlays.log`, `settings.log`, `update.log` and `triggers.log` are usually fine to share.
- **Never attach** recordings (`*.pcap`) or combat logs (`Network_*.log`). They contain chat, character names and
  other players' data. If one is needed to reproduce a parser bug, say so in the issue and we'll find a private way.

## Getting the code running

Follow the installation in the README, but clone your fork instead. `./install.sh` builds everything and downloads what
isn't in the repository (the parser plugin, Deucalion, Triggernometry). After that:

- `./start.sh` from a terminal runs ACTux with the host's output in the terminal.
- `python3 actux/settings.py` opens just the settings window, `python3 actux/overlays.py` just the overlays.
- To run a second copy next to your real one, give it another port and overlay list:
  `ACT_PORT=10699 ACT_OVERLAYS=/tmp/test-overlays.json ./start.sh`.

Building by hand:

| Part | Command |
|---|---|
| host | `dotnet build host/host.csproj -o host/out-next` (used from the next start) |
| C helpers | `gcc -O2 -shared -fPIC -o native/libk32.so native/k32.c` and the same for `oodle.c` |
| bridge | `dotnet publish bridge/bridge.csproj -c Release -o bridge/out` |
| Triggernometry runner | `dotnet build triggers/triggers.csproj -c Release -o triggers/out` |

`docs/architecture.md` explains how the parts fit together and where things live.

## Making changes

- Keep a pull request to one topic, and describe how you tested it (which game content, which packet source).
- Run `pyflakes actux` and `sh -n start.sh install.sh` before you push; the checks on GitHub run the same and build
  the bridge, the Triggernometry runner and the C helpers. The host can't be built there because the parser plugin
  can't be redistributed, so build and run it yourself.
- Don't commit anything from `plugins/`, `deucalion/`, `triggernometry/`, `state/` or `logs/`. The plugin in
  particular is closed source and must not be redistributed.
- ACTux never writes to the game's memory or files. Reading memory is fine; changes that write need a very good
  reason and a discussion first.
- Code from other projects goes into `third_party/<project>/` with its license, and gets a line in the README's credits.

## Code style

- Clear names instead of comments. Code has no comments apart from license headers in third-party code; if something
  needs explaining, the names, a smaller function or the pull request description should do it.
- Python: 4 spaces, single quotes, lines up to 120 characters, imports grouped as standard library, PySide6, then
  ACTux's own modules. Build paths with `paths.py`, not from `__file__`.
- C# and C: 4 spaces; follow the style of the file you're in.
- User-facing text is short and plain, says what happens and what to do, and avoids jargon. Keep the README in step
  with what the settings window shows.

## License

By contributing you agree that your contribution is released under the MIT license, like the rest of ACTux.
