#!/usr/bin/env bash
# Argus Sentry on Calypso: build from /opt/argus/sentry, install, start. Run with sudo.
#   sudo /opt/argus/deploy/linux/sentry-install.sh
set -euo pipefail
cd "$(dirname "$0")/../../sentry"
if ! command -v cargo >/dev/null; then
  echo "Rust isn't installed: sudo pacman -S rust (then run this again)"; exit 1
fi
BUILD="$(mktemp -d)"
chown "${SUDO_USER:-root}" "$BUILD"
sudo -u "${SUDO_USER:-root}" env CARGO_TARGET_DIR="$BUILD" cargo build --release --locked
install -m 0755 "$BUILD/release/argus-sentry" /usr/local/bin/argus-sentry
rm -rf "$BUILD"
install -m 0644 ../deploy/linux/argus-sentry.service /etc/systemd/system/argus-sentry.service
systemctl daemon-reload
systemctl enable --now argus-sentry
sleep 1
systemctl --no-pager --lines=3 status argus-sentry || true
echo "Argus Sentry installed. Argus shows this machine in Helios > Security within a minute."
