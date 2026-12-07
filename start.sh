#!/bin/sh
script="$(readlink -f "$0")"
root="$(dirname "$script")"

if [ "$1" = "--terminal" ] && [ ! -t 1 ]; then
    for terminal in konsole kitty alacritty foot xterm; do
        command -v "$terminal" >/dev/null || continue
        case "$terminal" in
            konsole) exec konsole --hold -e "$script" ;;
            foot | kitty) exec "$terminal" "$script" ;;
            *) exec "$terminal" -e "$script" ;;
        esac
    done
    echo "no terminal found"
    exit 1
fi

cd "$root/host" || exit 1
mkdir -p ../logs

if pgrep -f 'acthost[.]dll live' >/dev/null; then
    [ -n "$ACT_NO_SETTINGS" ] || setsid ../actux/settings.py >>../logs/settings.log 2>&1 </dev/null &
    echo "ACTux is already running"
    exit 0
fi

if [ -t 1 ]; then
    python3 ../actux/update.py --auto </dev/null
else
    python3 ../actux/update.py --auto >../logs/update.log 2>&1 </dev/null
fi

if [ -f out-next/acthost.dll ]; then
    rm -rf out-prev
    [ -d out-new ] && mv out-new out-prev
    mv out-next out-new
fi

[ -n "$ACT_NO_OVERLAYS" ] || ACT_HOST_PID=$$ setsid ../actux/overlays.py >../logs/overlays.log 2>&1 </dev/null &
setsid ../actux/antiafk.py >/dev/null 2>>../logs/antiafk.err </dev/null &
ACT_HOST_PID=$$ setsid ../actux/autoupdate.py >/dev/null 2>>../logs/autoupdate.err </dev/null &
setsid ../actux/triggers.py start --if-enabled >/dev/null 2>>../logs/triggers.err </dev/null &
[ -n "$ACT_NO_SETTINGS" ] || setsid ../actux/settings.py >../logs/settings.log 2>&1 </dev/null &

if [ -t 1 ]; then
    exec dotnet out-new/acthost.dll live
fi
[ -f ../logs/host.log ] && mv -f ../logs/host.log ../logs/host.prev.log
exec dotnet out-new/acthost.dll live >../logs/host.log 2>&1 </dev/null
