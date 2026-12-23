#!/bin/sh
cd "$(dirname "$(readlink -f "$0")")" || exit 1
root="$(pwd)"
missing=""
notes=""

have() {
    command -v "$1" >/dev/null 2>&1
}

need() {
    have "$1" || missing="$missing\n  - $1 ($2)"
}

need dotnet "the .NET 10 SDK or newer: Arch dotnet-sdk, Fedora dotnet-sdk-10.0, Ubuntu dotnet-sdk-10.0"
need gcc "gcc"
need python3 "python3"
need dumpcap "Wireshark's capture tool: Arch wireshark-cli, Fedora wireshark-cli, Ubuntu wireshark-common"
need mpv "mpv (plays callouts)"
need pactl "pactl, part of pipewire-pulse / pulseaudio-utils (lists audio outputs)"

if have dotnet && ! dotnet --list-sdks 2>/dev/null | grep -q '^10\.'; then
    missing="$missing\n  - .NET SDK 10 (dotnet --list-sdks shows no 10.x)"
fi

if have python3 && ! python3 -c 'import PySide6.QtWebEngineQuick, PySide6.QtWidgets' 2>/dev/null; then
    missing="$missing\n  - PySide6 with Qt WebEngine: Arch pyside6 qt6-webengine, Fedora python3-pyside6, pip install PySide6"
fi

qml=$(python3 -c 'from PySide6.QtCore import QLibraryInfo as L; print(L.path(L.LibraryPath.QmlImportsPath))' 2>/dev/null)
layershell_found=""
for folder in "$qml" /usr/lib/qt6/qml /usr/lib64/qt6/qml; do
    [ -d "$folder/org/kde/layershell" ] && layershell_found=yes
done
if [ -z "$layershell_found" ]; then
    missing="$missing\n  - layer-shell-qt (overlay windows above the game): Arch layer-shell-qt, Fedora layer-shell-qt, Ubuntu liblayershellqtinterface"
fi

if ! have umu-run; then
    notes="$notes\n  - umu-run (umu-launcher) not found: the Deucalion packet source (start the parser mid-session) needs it."
    notes="$notes\n    Without it, start ACTux before logging in to a character."
fi

if have dumpcap && ! id -nG | tr ' ' '\n' | grep -qx wireshark \
    && ! getcap "$(command -v dumpcap)" 2>/dev/null | grep -q cap_net_raw; then
    notes="$notes\n  - you can't capture network traffic yet: sudo usermod -aG wireshark \$USER   (then log out and back in)"
fi

case "${XDG_CURRENT_DESKTOP:-}" in
    *GNOME*) notes="$notes\n  - GNOME doesn't support layer-shell: the overlay windows won't show. KDE Plasma, Hyprland, Sway etc. work." ;;
esac

if [ -z "${WAYLAND_DISPLAY:-}" ]; then
    notes="$notes\n  - not a Wayland session: the overlay windows need Wayland (layer-shell)."
fi

if [ -n "$missing" ]; then
    printf "Missing:$missing\n\nInstall these, then run ./install.sh again.\n"
    exit 1
fi
if [ -n "$notes" ]; then
    printf "Notes:$notes\n\n"
fi

echo "Next: download ravahn's FFXIV_ACT_Plugin (the parser), Unscrambler, Deucalion and Triggernometry from GitHub and build."
echo "Start FFXIV first if it's installed somewhere unusual (the updater finds the game folder from the running game)."
python3 actux/update.py || {
    echo "actux/update.py failed (see above)"
    exit 1
}

mkdir -p "$HOME/.local/share/applications"
rm -f "$HOME/.local/share/applications/act-native.desktop"
cat >"$HOME/.local/share/applications/actux.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=ACTux
GenericName=Combat Tracker
Comment=FFXIV parser and overlays (ACT/OverlayPlugin compatible)
Exec=$root/start.sh
Icon=applications-games
Terminal=false
StartupWMClass=actux-settings
Categories=Game;
Actions=terminal;

[Desktop Action terminal]
Name=Start with a terminal window
Exec=$root/start.sh --terminal
EOF

echo "Done. Start it from the app menu (ACTux): it runs in the background with the settings window and a tray icon"
echo "(host output: Console page). From a terminal, ./start.sh shows the output there."
