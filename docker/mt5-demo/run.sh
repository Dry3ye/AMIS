#!/bin/sh
# Always use a fresh, isolated Wine prefix; never attach a personal terminal.
set -eu
umask 077
if [ "$(id -u)" -ne 10001 ]; then
  echo "Wine must run as the unprivileged atos user." >&2
  exit 1
fi
export HOME=/home/atos
export USER=atos
export WINEPREFIX=/home/atos/isolated-wine
export DISPLAY=:99
export WINEARCH=win64
export WINEDEBUG=-all

bridge_pid=""
xvfb_pid=""
cleanup() {
  if [ -n "$bridge_pid" ]; then kill "$bridge_pid" 2>/dev/null || true; fi
  wineserver -k >/dev/null 2>&1 || true
  if [ -n "$xvfb_pid" ]; then kill "$xvfb_pid" 2>/dev/null || true; fi
}
trap cleanup EXIT
trap 'exit 0' INT TERM

# This exact path is container-private; never bind-mount a user's Wine prefix.
rm -rf /home/atos/isolated-wine
mkdir -m 0700 /home/atos/isolated-wine
# A stopped/restarted container may retain the old private-display lock.
rm -f /tmp/.X11-unix/X99 /tmp/.X99-lock
Xvfb "$DISPLAY" -screen 0 1280x720x16 -nolisten tcp >/dev/null 2>&1 &
xvfb_pid=$!
i=0
while [ ! -S /tmp/.X11-unix/X99 ]; do
  i=$((i + 1))
  if [ "$i" -ge 15 ] || ! kill -0 "$xvfb_pid" 2>/dev/null; then
    echo "The private display did not start." >&2
    exit 1
  fi
  sleep 1
done
wineserver -p 900
if ! timeout --kill-after=5s 90s wineboot -u >/dev/null 2>&1; then
  echo "Wine initialization failed." >&2
  exit 1
fi
# Do not leave Wine's debugger waiting on an invisible crash dialog.
timeout --kill-after=5s 30s wine reg delete \
  'HKLM\Software\Microsoft\Windows NT\CurrentVersion\AeDebug' /v Debugger /f \
  >/dev/null 2>&1 || true

# The broker installer may download/update MT5. It is started without any
# account credentials. Kill anything it launched before writing our config.
echo "Installing the isolated MT5 terminal; this may take several minutes."
timeout --kill-after=10s 240s wine /home/atos/mt5setup.exe /auto >/dev/null 2>&1 || true
wineserver -k >/dev/null 2>&1 || true
timeout --kill-after=5s 15s wineserver -w >/dev/null 2>&1 || true
rm -f /home/atos/mt5setup.exe

find "$WINEPREFIX/drive_c" -type f -iname terminal64.exe -print > /run/atos/terminals
if [ "$(wc -l < /run/atos/terminals | tr -d ' ')" -ne 1 ]; then
  echo "MT5 installation did not produce exactly one terminal." >&2
  exit 1
fi
IFS= read -r terminal < /run/atos/terminals
terminal_windows=$(winepath -w "$terminal" 2>/dev/null | tr -d '\r')
if [ -z "$terminal_windows" ]; then
  echo "MT5 terminal path could not be resolved." >&2
  exit 1
fi

# This config and the staged secret copies live only on the private tmpfs.
python /opt/atos/mt5_demo_gateway.py write-config \
  --secret-dir /run/atos/secrets --destination /run/atos/terminal.ini
wine "$terminal" /portable '/config:Z:\run\atos\terminal.ini' >/dev/null 2>&1 &

# Wait for the terminal process rather than connecting to or starting any
# previously installed terminal. The isolated prefix contains only this one.
i=0
while ! pgrep -x terminal64.exe >/dev/null 2>&1; do
  i=$((i + 1))
  if [ "$i" -ge 30 ]; then
    echo "The isolated MT5 terminal did not start." >&2
    exit 1
  fi
  sleep 1
done

wine /opt/winpython/python.exe 'Z:\opt\atos\mt5_demo_gateway.py' serve \
  --secret-dir 'Z:\run\atos\secrets' --terminal "$terminal_windows" \
  --symbols "${ATOS_MT5_SYMBOLS:-EURUSD,GBPUSD,USDJPY,XAUUSD}" --port 8766 &
bridge_pid=$!

# Stop instead of silently continuing after either process disappears. The
# gateway's MT5 initialize() may itself launch a terminal in a narrow race;
# this is not a substitute for the investor credential or the account checks.
while kill -0 "$bridge_pid" 2>/dev/null; do
  if ! pgrep -x terminal64.exe >/dev/null 2>&1; then
    echo "The isolated MT5 terminal stopped." >&2
    exit 1
  fi
  sleep 5
done
wait "$bridge_pid" || exit 1
