#!/usr/bin/env bash
# Let the PC wake this laptop (Calypso): turn on Wake-on-LAN on the wired card, for good, without ethtool.
#   sudo bash /opt/argus/deploy/linux/laptop-wol-setup.sh           set it up (idempotent)
#   bash /opt/argus/deploy/linux/laptop-wol-setup.sh --check        only show the current state, change nothing
#   sudo bash /opt/argus/deploy/linux/laptop-wol-setup.sh off       take it away again
# Optional: IFACE=enp3s0 to name the wired card (default: the first wired one).
#
# What it does: a systemd .link file (WakeOnLan=magic, matched by the card's MAC, applied by udev at every boot),
# the same setting on the NetworkManager connection when NetworkManager manages the card, and the device's
# wakeup flag in sysfs. What it can't do (printed at the end): the cable to the router and the BIOS settings.
set -euo pipefail
LINK=/etc/systemd/network/50-argus-wol.link
MODE=set
case "${1:-}" in
  --check) MODE=check ;;
  off) MODE=off ;;
  "") ;;
  *) echo "Usage: $0 [--check|off]" >&2; exit 2 ;;
esac

if [ "$MODE" != check ] && [ "$(id -u)" != 0 ]; then
  echo "Run it as root: sudo bash $0" >&2
  exit 1
fi

# The wired card: IFACE, else the first non-virtual, non-wireless interface with a device behind it.
iface=${IFACE:-}
if [ -z "$iface" ]; then
  for d in /sys/class/net/*; do
    n=$(basename "$d")
    [ -e "$d/device" ] && [ ! -d "$d/wireless" ] && [ ! -d "$d/phy80211" ] || continue
    case "$n" in lo|docker*|veth*|br-*|virbr*|tailscale*|wg*) continue ;; esac
    iface=$n
    break
  done
fi
[ -n "$iface" ] && [ -e "/sys/class/net/$iface" ] || { echo "No wired network card found (set IFACE=...)." >&2; exit 1; }
mac=$(cat "/sys/class/net/$iface/address")
carrier=$(cat "/sys/class/net/$iface/carrier" 2>/dev/null || echo 0)
wakeup=/sys/class/net/$iface/device/power/wakeup

nm_con=""
if command -v nmcli >/dev/null 2>&1 && nmcli -t -f DEVICE,CONNECTION device 2>/dev/null | grep -q "^$iface:"; then
  nm_con=$(nmcli -t -f DEVICE,CONNECTION device | sed -n "s/^$iface://p" | head -1)
fi

show_state() {
  echo "Wired card: $iface ($mac), cable: $([ "$carrier" = 1 ] && echo plugged in || echo not plugged in)"
  echo "  .link file ($LINK): $([ -f "$LINK" ] && echo present || echo missing)"
  echo "  device wakeup (sysfs): $(cat "$wakeup" 2>/dev/null || echo unknown)"
  if [ -n "$nm_con" ]; then
    echo "  NetworkManager \"$nm_con\" wake-on-lan: $(nmcli -g 802-3-ethernet.wake-on-lan connection show "$nm_con" 2>/dev/null || echo unknown)"
  else
    echo "  NetworkManager: not managing this card"
  fi
}

if [ "$MODE" = check ]; then
  show_state
  exit 0
fi

if [ "$MODE" = off ]; then
  rm -f "$LINK"
  [ -n "$nm_con" ] && nmcli connection modify "$nm_con" 802-3-ethernet.wake-on-lan default >/dev/null 2>&1 || true
  [ -w "$wakeup" ] && echo disabled > "$wakeup" || true
  echo "Off: Wake-on-LAN is back to the system default (takes full effect after a reboot)."
  exit 0
fi

mkdir -p "$(dirname "$LINK")"
want=$(printf '[Match]\nPermanentMACAddress=%s\n\n[Link]\nWakeOnLan=magic\n' "$mac")
if [ "$(cat "$LINK" 2>/dev/null || true)" != "$want" ]; then
  printf '%s\n' "$want" > "$LINK"
  echo "Wrote $LINK"
fi
udevadm control --reload >/dev/null 2>&1 || true
udevadm trigger --action=add "/sys/class/net/$iface" >/dev/null 2>&1 || true

if [ -n "$nm_con" ]; then
  nmcli connection modify "$nm_con" 802-3-ethernet.wake-on-lan magic
  echo "Set wake-on-lan magic on the NetworkManager connection \"$nm_con\""
fi

if [ -w "$wakeup" ]; then
  echo enabled > "$wakeup"
fi

echo
show_state
echo
echo "Still to do by hand:"
[ "$carrier" = 1 ] || echo "  - Plug the laptop's network cable into the router (Wi-Fi can't wake it from power-off)."
echo "  - Dell BIOS (F2 at start): Power Management > Wake on LAN/WLAN > LAN only (or LAN or WLAN),"
echo "    and Deep Sleep Control > Disabled."
echo "  - On the PC: put the laptop's MAC ($mac) and Wi-Fi MAC in power.laptop_macs in argus.yaml,"
echo "    then try: python -m argus.devices.wake_laptop   (or scripts\\wake-calypso.ps1) with the laptop shut down."
