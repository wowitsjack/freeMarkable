#!/bin/bash
# Run by freeMarkable on the tablet.
#
# Usage: uninstall.sh                    remove XOVI, AppLoad, KOReader, triple-tap
#                                        and their boot services; back to stock UI
#        uninstall.sh --deactivate-only  only stop XOVI and remove the boot
#                                        services (used before a reinstall)
#
# Handles both the current XOVI layout (xovi/services/...) and the one written
# by freeMarkable 1.1 and older (xovi.conf drop-in, xovi-autostart in /etc).
# persist-unit.sh is passed in next to this script, because the copy on the
# tablet may be missing or out of date.

DEACTIVATE_ONLY=0
[ "${1:-}" = "--deactivate-only" ] && DEACTIVATE_ONLY=1

HERE=$(cd "$(dirname "$0")" && pwd)
PERSIST="$HERE/persist-unit.sh"

echo "Removing boot services..."
for unit in xovi-tripletap.service xovi-autostart.service; do
    systemctl stop "$unit" 2>/dev/null
    systemctl disable "$unit" 2>/dev/null
    if [ -x "$PERSIST" ]; then
        "$PERSIST" remove "$unit" > /dev/null
    else
        rm -f "/etc/systemd/system/$unit" "/etc/systemd/system/multi-user.target.wants/$unit"
    fi
done

echo "Deactivating XOVI..."
for dir in /etc/systemd/system/*.service.d; do
    [ -d "$dir" ] || continue
    if [ -f "$dir/00-xovi.conf" ] || [ -f "$dir/xovi.conf" ]; then
        rm -f "$dir/xovi.conf" 2>/dev/null
        mountpoint -q "$dir" && umount "$dir"
        rm -f "$dir/xovi.conf" 2>/dev/null
    fi
done
rm -f /run/systemd/system/xovi-fallback.service
systemctl daemon-reload

if [ "$DEACTIVATE_ONLY" = 0 ]; then
    echo "Removing files..."
    rm -rf /home/root/xovi /home/root/shims /home/root/xovi-tripletap /home/root/.fm-old-xovi
fi

# Leftovers from older freeMarkable versions and interrupted installs.
rm -rf /home/root/koreader /home/root/.fm-tripletap.*
rm -f /home/root/extensions.zip /home/root/extensions-*.zip \
      /home/root/install-xovi-for-rm /home/root/xovi.so /home/root/xovi-*.so \
      /home/root/appload.so /home/root/qtfb-shim*.so \
      /home/root/koreader-remarkable*.zip /home/root/xovi-tripletap*.zip

if [ "$DEACTIVATE_ONLY" = 0 ]; then
    systemctl reset-failed xochitl 2>/dev/null
    systemctl restart xochitl
    echo "Uninstall complete: the tablet is back on the stock UI."
else
    echo "Previous installation deactivated."
fi
