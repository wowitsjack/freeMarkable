#!/bin/bash
# Installed by freeMarkable as /home/root/xovi/persist-unit.sh
#
# Usage: persist-unit.sh install <path/to/name.service>
#        persist-unit.sh remove  <name.service>
#        persist-unit.sh status  <name.service>
#
# Enables a systemd unit so that it survives reboots.
#
# On the Paper Pro, /etc is an overlay whose writable layer is a tmpfs
# (/var/volatile/etc), so anything written to /etc is gone after a reboot.
# This script therefore writes the unit to the real root filesystem under the
# overlay (through a bind mount of /) and to the live /etc, so it is active now
# and after a reboot. It does not unmount /etc, so SSH keeps working.
#
# A reMarkable OS update replaces the root filesystem; run the installer again
# after updating.

set -u

ACTION=${1:-}
ARG=${2:-}
UNIT_DIR=etc/systemd/system
WANTS_DIR=$UNIT_DIR/multi-user.target.wants
ROOT_WAS_RO=0
BIND_DIR=""

die() {
    echo "persist-unit: $*" >&2
    exit 1
}

[ -n "$ACTION" ] && [ -n "$ARG" ] || die "usage: $0 install <unit-file> | remove <unit-name> | status <unit-name>"
NAME=$(basename "$ARG")

mount_fs_type() {
    awk -v mp="$1" '$2 == mp { fs = $3 } END { print fs }' /proc/mounts
}

mount_options() {
    awk -v mp="$1" '$2 == mp { o = $4 } END { print o }' /proc/mounts
}

cleanup() {
    if [ -n "$BIND_DIR" ]; then
        umount "$BIND_DIR" 2>/dev/null
        rmdir "$BIND_DIR" 2>/dev/null
    fi
    sync
    if [ "$ROOT_WAS_RO" = 1 ]; then
        mount -o remount,ro / 2>/dev/null
    fi
}
trap cleanup EXIT

# Where to write: the live / always, plus the root filesystem under an /etc overlay.
TARGETS="/"
ETC_IS_OVERLAY=0
[ "$(mount_fs_type /etc)" = "overlay" ] && ETC_IS_OVERLAY=1

if [ "$ACTION" != "status" ]; then
    case ",$(mount_options /)," in
        *,ro,*)
            mount -o remount,rw / || die "cannot remount / read-write"
            ROOT_WAS_RO=1
            ;;
    esac
fi

if [ "$ETC_IS_OVERLAY" = 1 ]; then
    BIND_DIR=$(mktemp -d /tmp/fm-rootfs.XXXXXX) || die "mktemp failed"
    mount --bind / "$BIND_DIR" || die "cannot bind-mount /"
    TARGETS="/ $BIND_DIR/"
fi

case "$ACTION" in
    install)
        [ -f "$ARG" ] || die "unit file not found: $ARG"
        for root in $TARGETS; do
            mkdir -p "$root$WANTS_DIR" || die "cannot create $root$WANTS_DIR"
            cp "$ARG" "$root$UNIT_DIR/$NAME.tmp" || die "cannot write $root$UNIT_DIR/$NAME"
            chmod 644 "$root$UNIT_DIR/$NAME.tmp"
            mv -f "$root$UNIT_DIR/$NAME.tmp" "$root$UNIT_DIR/$NAME"
            ln -sfn "/$UNIT_DIR/$NAME" "$root$WANTS_DIR/$NAME"
        done
        systemctl daemon-reload
        echo "persist-unit: $NAME installed and enabled"
        ;;
    remove)
        for root in $TARGETS; do
            rm -f "$root$WANTS_DIR/$NAME" "$root$UNIT_DIR/$NAME"
        done
        systemctl daemon-reload
        echo "persist-unit: $NAME removed"
        ;;
    status)
        root=${BIND_DIR:-}
        root=${root:+$root/}
        root=${root:-/}
        if [ -f "$root$UNIT_DIR/$NAME" ] && [ -L "$root$WANTS_DIR/$NAME" ]; then
            echo "persistent"
        else
            echo "not-persistent"
        fi
        ;;
    *)
        die "unknown action: $ACTION"
        ;;
esac
