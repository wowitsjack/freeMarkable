#!/bin/bash
# Installed by freeMarkable as /home/root/xovi/freemarkable/autostart.sh
# Run at boot by xovi-autostart.service - only if you chose "start XOVI after
# every reboot" in freeMarkable. The XOVI developers advise against starting
# XOVI at boot; these guards keep it safe:
#
#  * the crash fallback (scripts/pre-start/freemarkable.sh) returns to the
#    stock UI if xochitl crashes with XOVI, instead of rebooting;
#  * after two boots in a row where XOVI did not come up, autostart stops
#    trying. Reset with:  rm /home/root/xovi/freemarkable/autostart-failures
#
# Turn it off without uninstalling:  touch /home/root/xovi/freemarkable/disable-autostart

XOVI=/home/root/xovi
FM="$XOVI/freemarkable"
COUNT_FILE="$FM/autostart-failures"
LOG="$FM/autostart.log"
MAX_FAILURES=2

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') - $*" >> "$LOG"
}

xovi_running() {
    local pid
    pid=$(pidof xochitl) || return 1
    grep -q "$XOVI/xovi.so" "/proc/$pid/maps" 2>/dev/null
}

failures=$(cat "$COUNT_FILE" 2>/dev/null)
case "$failures" in ''|*[!0-9]*) failures=0 ;; esac

if [ "$failures" -ge "$MAX_FAILURES" ]; then
    log "Skipped: XOVI did not come up on the last $failures boots. Fix the cause, then: rm $COUNT_FILE"
    exit 0
fi
echo $((failures + 1)) > "$COUNT_FILE"
sync

# Let the stock UI finish starting before XOVI restarts it.
sleep 3
log "Starting XOVI"
"$XOVI/start" > /dev/null 2>&1

# Healthy = XOVI loaded, no crash fallback, still up after 30 seconds.
sleep 30
if xovi_running && [ ! -e "$FM/last-fallback" ]; then
    echo 0 > "$COUNT_FILE"
    sync
    log "XOVI is running"
else
    log "XOVI did not stay up (attempt $((failures + 1)) of $MAX_FAILURES); see $FM/fallback.log"
fi
exit 0
