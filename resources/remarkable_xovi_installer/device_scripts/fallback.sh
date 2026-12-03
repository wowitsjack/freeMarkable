#!/bin/bash
# Installed by freeMarkable as /home/root/xovi/freemarkable/fallback.sh
# Started by xovi-fallback.service (OnSuccess= of xochitl while XOVI is active)
# every time xochitl stops. Only acts when xochitl crashed: then it records the
# reason and runs xovi/stock to bring back the stock UI, without a reboot.

DIR=/home/root/xovi/freemarkable
LOG="$DIR/fallback.log"
mkdir -p "$DIR"

eval "$(systemctl show xochitl.service -p ActiveState -p ExecMainCode -p ExecMainStatus \
        | sed 's/^\([A-Za-z]*\)=\(.*\)$/\1="\2"/')"

# A restart is already bringing xochitl back up.
case "$ActiveState" in
    active|activating|reloading) exit 0 ;;
esac

# ExecMainCode: 1 = exited, 2 = killed by a signal, 3 = killed and dumped core.
crashed=0
case "$ExecMainCode" in
    1) [ "$ExecMainStatus" != "0" ] && crashed=1 ;;
    2) case "$ExecMainStatus" in 1|2|9|15) ;; *) crashed=1 ;; esac ;;  # HUP INT KILL TERM = stopped
    3) crashed=1 ;;
esac
# A deliberate stop (systemctl stop, rebuild_hashtable): leave it stopped.
[ "$crashed" = 1 ] || exit 0

{
    echo "===== $(date '+%Y-%m-%d %H:%M:%S'): xochitl crashed with XOVI (code $ExecMainCode, status $ExecMainStatus); returning to the stock UI"
    journalctl -u xochitl -b --no-pager -n 300 2>/dev/null \
        | grep -iE "panic|couldn.t resolve|fatal|abort|segfault|core-dump|Main process exited" \
        | tail -n 25
} >> "$LOG"
tail -n 300 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"

date '+%Y-%m-%d %H:%M:%S' > "$DIR/last-fallback"
# xochitl allows 4 starts in 10 minutes before the tablet reboots; reset that.
systemctl reset-failed xochitl.service 2>/dev/null
/home/root/xovi/stock
