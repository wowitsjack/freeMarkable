#!/bin/bash
# Run by freeMarkable on the tablet to install xovi-tripletap
# (rmitchellscott/xovi-tripletap): triple-press the power button to run
# /home/root/xovi/start.
#
# Usage: install-tripletap.sh <path/to/xovi-tripletap.zip>
#
# Same result as upstream install.sh, except that the service is enabled with
# persist-unit.sh instead of upstream's "umount -R /etc", which would also
# unmount the SSH host keys on a running Paper Pro.

set -eu

ZIP=${1:?usage: install-tripletap.sh <zip>}
INSTALL_DIR=/home/root/xovi-tripletap
PERSIST=/home/root/xovi/freemarkable/persist-unit.sh
STAGING=$(mktemp -d /home/root/.fm-tripletap.XXXXXX)
trap 'rm -rf "$STAGING"' EXIT

case "$(uname -m)" in
    aarch64|arm64) EVTEST_ARCH=arm64 ;;
    armv7l|armv6l|armhf) EVTEST_ARCH=arm32 ;;
    *) echo "Unsupported architecture: $(uname -m)" >&2; exit 1 ;;
esac

unzip -q -o "$ZIP" -d "$STAGING"
SRC=$(dirname "$(find "$STAGING" -maxdepth 2 -name main.sh -type f | head -n 1)")
if [ ! -f "$SRC/main.sh" ] || [ ! -f "$SRC/xovi-tripletap.service" ]; then
    echo "main.sh or xovi-tripletap.service not found in $ZIP" >&2
    exit 1
fi

systemctl stop xovi-tripletap 2>/dev/null || true
mkdir -p "$INSTALL_DIR"
cp "$SRC"/*.sh "$SRC/xovi-tripletap.service" "$INSTALL_DIR/"
[ -f "$SRC/config.default" ] && cp "$SRC/config.default" "$INSTALL_DIR/"
cp "$SRC/evtest.$EVTEST_ARCH" "$INSTALL_DIR/evtest"
chmod +x "$INSTALL_DIR"/*.sh "$INSTALL_DIR/evtest"
basename "$SRC" | sed 's/^xovi-tripletap-/v/' > "$INSTALL_DIR/version.txt"

# v1.0+ keeps its settings in a config file; keep an existing one.
if [ -x "$INSTALL_DIR/migrate-to-config.sh" ] && [ ! -f "$INSTALL_DIR/config" ]; then
    (cd "$INSTALL_DIR" && ./migrate-to-config.sh > /dev/null)
fi

"$PERSIST" install "$INSTALL_DIR/xovi-tripletap.service"
systemctl restart xovi-tripletap

sleep 1
if systemctl is-active --quiet xovi-tripletap; then
    echo "xovi-tripletap $(cat "$INSTALL_DIR/version.txt") is running"
else
    echo "xovi-tripletap service did not start" >&2
    systemctl status xovi-tripletap --no-pager 2>&1 | tail -n 15 >&2
    exit 1
fi
