#!/bin/bash
# Autonomous copy of the VMM cosmic runs that exist only on the box (run_466 and later, incl. the weekend ABBA runs) to the
# Transcend USB disk (NTFS, UUID D8F69264F69242A4, holds the old box's backup - nothing there is deleted or overwritten:
# everything goes into its own folder dedippcy245_backup_20261218/). User 18 Dec evening: "start an autonomous copy".
# 1. waits (every 5 min, until GIVE_UP) for the disk to be mounted by the user, e.g.
#      sudo mkdir -p /mnt/transcend && sudo mount -t ntfs3 -o uid=$(id -u),gid=$(id -g) /dev/sda1 /mnt/transcend
# 2. checks it is writable and has room, then rsyncs runs >= 466 (+ ~/trim_work/out logs), low I/O priority (DAQ first)
# 3. repeats every 30 min while the weekend supervisor runs; after its ENDDONE a final pass + size check -> BACKUP_DONE
# Never deletes anything on either side (no --delete). Log + state: ~/trim_work/out/backup_transcend_20261218/
#   setsid nohup bash ~/trim_work/backup_transcend_20261218.sh >> ~/trim_work/out/backup_transcend_20261218/backup.log 2>&1 < /dev/null &
# STOP: touch ~/trim_work/out/backup_transcend_20261218/STOP
set -u
UUID=D8F69264F69242A4
W=~/trim_work/out/backup_transcend_20261218
RUNS=/local/p2/data/cosmics_3det_202610/runs
FIRST=466
SUP=~/trim_work/out/abba_det4_20261218/supervisor.log
GIVE_UP=$(date -d "${GIVE_UP:-2026-12-23 12:00}" +%s)
mkdir -p $W
say() { echo "[$(date '+%F %T')] $*"; }
beat() { echo "$(date -Iseconds) $*" > $W/HEARTBEAT; }
mnt() { findmnt -n -o TARGET -S UUID=$UUID 2>/dev/null | head -1; }
runlist() { ls -d $RUNS/run_* 2>/dev/null | awk -F_ -v f=$FIRST '$NF+0 >= f' | sort -t_ -k2 -n; }
need_gb() { du -scBG $(runlist) ~/trim_work/out 2>/dev/null | tail -1 | tr -dc 0-9; }
one_pass() {  # mountpoint
    local M=$1 D=$1/dedippcy245_backup_20261218 rc=0
    mkdir -p $D/cosmics_3det_202610/runs $D/trim_work_out || { say "cannot create $D (not writable?)"; return 1; }
    local free need have
    free=$(df -BG --output=avail $M | tail -1 | tr -dc 0-9)
    have=$(du -sBG $D 2>/dev/null | cut -f1 | tr -dc 0-9)
    need=$(need_gb)
    say "pass: $(runlist | wc -l) runs >= $FIRST, need ${need} GB, already on disk ${have:-0} GB, free ${free} GB"
    if [ $(( need - ${have:-0} + 5 )) -gt "$free" ]; then
        say "NOT ENOUGH ROOM on the Transcend: nothing copied"; echo "ALERT $(date -Iseconds): not enough room (need ${need} GB, free ${free} GB)" > $W/ALERT_SPACE; return 1
    fi
    for r in $(runlist); do
        ionice -c2 -n7 nice -n 15 rsync -rt --modify-window=2 --partial --no-perms --no-owner --no-group \
            $r $D/cosmics_3det_202610/runs/ || { rc=1; say "rsync $(basename $r) failed (rc $?)"; }
    done
    ionice -c2 -n7 nice -n 15 rsync -rt --modify-window=2 --no-perms --no-owner --no-group --exclude '*.pcap*' \
        ~/trim_work/out/ $D/trim_work_out/ || { rc=1; say "rsync trim_work/out failed"; }
    sync
    say "pass done (rc $rc), on disk now $(du -sh $D | cut -f1)"
    return $rc
}
verify() {  # every file of every run present with the same size
    local M=$1 D=$1/dedippcy245_backup_20261218/cosmics_3det_202610/runs bad=0 r
    for r in $(runlist); do
        n=$(rsync -rn --size-only --out-format='%n' $r $D/ | grep -vc '/$')
        [ "$n" = 0 ] || { bad=$((bad + 1)); say "verify: $(basename $r) has $n file(s) missing or different in size"; }
    done
    return $bad
}
say "backup to the Transcend started (pid $$), runs >= $FIRST, waiting for the disk to be mounted (until $(date -d @$GIVE_UP '+%F %T'))"
while :; do
    [ -f $W/STOP ] && { say "STOP flag"; exit 0; }
    M=$(mnt)
    if [ -z "$M" ]; then
        beat "waiting for mount"
        [ "$(date +%s)" -ge "$GIVE_UP" ] && { say "disk never mounted: giving up"; echo "ALERT $(date -Iseconds): Transcend never mounted" > $W/ALERT_MOUNT; exit 1; }
        sleep 300; continue
    fi
    beat "copying to $M"
    ended=0; grep -q ENDDONE $SUP 2>/dev/null && ended=1
    if one_pass $M && [ $ended = 1 ]; then
        if verify $M; then
            say "BACKUP DONE: all $(runlist | wc -l) runs (run_$FIRST ... $(runlist | tail -1 | xargs basename)) verified on $M"
            echo "$(date -Iseconds) $(runlist | wc -l) runs verified" > $W/BACKUP_DONE; beat "BACKUP_DONE"; exit 0
        fi
        say "verify found differences: next pass in 5 min"; sleep 300; continue
    fi
    [ -f $W/ALERT_SPACE ] && { beat "ALERT_SPACE"; exit 1; }
    [ "$(date +%s)" -ge "$GIVE_UP" ] && { say "deadline reached before the weekend run ended"; exit 1; }
    sleep 1800
done
