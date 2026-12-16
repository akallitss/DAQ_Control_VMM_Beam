#!/bin/bash
# LOW-GAIN NOISE SCANS, HV OFF, 15 Dec 2026, DAQ box dedippcy245 (replaces the queued gain1_20261215.sh HV-on chain).
# User 15 Dec ~11:25: open point 1 of the 14 Dec VMM calibration deck = "noise scan ... at the lowest gain, HV off" (is the
# ~3 mV noise chip + cable, or chamber / pickup?); run it in the lunch slot, everything off by 13:45. Detector cables stay
# PLUGGED (the unplugged comparison needs someone in the lab, later).
# Per gain g in 0.5, 1.0 (then 4.5 as same-session reference if time is left): start file = v3_hvm with sg set (0 = 0.5,
# 1 = 1, 3 = 4.5 mV/fC) on H1-H9, monitor map (HV off), baseline_scan.py --hv off (equalised at X0, noise rate vs distance
# above the baseline, 30 s per point). Then HV checked off, LV off. NO HV is switched on by this script.
# Question: how low (in fC) can the threshold go at gain 1 for ~50 Hz noise per channel, vs v3 at 4.5 mV/fC? Method of the
# 18 Nov gain scan (gain_chain_20261118.sh): HV-on threshold-above-baseline scan (baseline_scan.py), then bscan_target.py.
#   0. waits for the v1/v3 supervisor's ENDDONE (HV off, LV off), refuses on its ALERT_END
#   1. LV on (from off), 300 s, warm resets, FEC ping
#   2. gain-1 start file = v3_hvm with sg 1 on H1-H9 (thresholds/trims as v3); monitor map of it, HV OFF (~9 min)
#   3. HV up to the working point (420/720, 430/730, 430/730), guard retry-detector-off until the cut-off
#   4. baseline_scan.py --hv on: equalised at X0 = 8 mV, points 30 ... 2 mV above baseline, 40 s each
#   5. bscan_target.py: every channel at its own HV-on noise rate 50 Hz and 10 Hz -> gain1 R50 / R10 files (+ v3_hvm masks)
#   6. 60 s noise_probe at the working point: gain1 R50, gain1 R10, v3_hvm
#   7. HV down, every channel off < 5 V, then LV off
# HARD CUT-OFF: at CUT (13:25) anything still running is stopped and step 7 starts (done by ~13:40).
#   setsid nohup bash ~/trim_work/gain1_20261215.sh >> ~/trim_work/out/gain1_20261215/chain.log 2>&1 < /dev/null &
# STOP: touch ~/trim_work/out/gain1_20261215/STOP (step 7 still runs)
set -u
export KRB5CCNAME=KCM:
unset HV_LAB_TARGETS
O=~/trim_work/out/noise_lowgain_20261215
PREV=~/trim_work/out/v3test_20261214b
DAQ=/local/p2/DAQ_Control_VMM_Beam
T=$DAQ/vmm_monitor_tool
HVL=$T/hv_lab.py
H=~/trim_work/out/hv_lab
CE=/local/p2/testbench/TestBenchCERN/config_ext
FEC_IP=192.168.0.12
CUT=${CUT:-"2026-12-15 13:30"}
LATEST=${LATEST:-"2026-12-15 12:30"}
P=p2b-config-cern-ext_
V3H=${P}gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v3_hvm.txt
V1H=${P}gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt
mkdir -p $O $H
CUT_S=$(date -d "$CUT" +%s)
HV_UP=0
say() { echo "[$(date '+%F %T')] $*"; }
beat() { echo "$(date -Iseconds) $*" > $O/HEARTBEAT; }
note() { (cd $DAQ && .venv/bin/python lab_logbook.py note "$*" > /dev/null 2>&1) || say "logbook note failed"; }
maxv() { python3 $HVL state 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="vmon") print $(i+1)}' | sort -g | tail -1; }
npow() { python3 $HVL state 2>/dev/null | awk '$3=="power" && $4=="1"' | wc -l; }
below5() { local m; m=$(maxv); [ -n "$m" ] && awk -v m="$m" 'BEGIN{exit !(m<5)}'; }
late() { [ "$(date +%s)" -ge "$CUT_S" ] || [ -f $O/STOP ]; }
lv() {
    curl -s -m 60 -X POST -H 'Content-Type: application/json' -d "{\"action\":\"$1\"}" localhost:5002/power/run; echo
    local i r
    for i in $(seq 1 60); do
        sleep 5
        r=$(curl -s -m 15 localhost:5002/power/status | python3 -c "import sys,json; print(json.load(sys.stdin).get('running'))")
        [ "$r" = "None" ] && break
    done
    curl -s -m 15 localhost:5002/power/status | python3 -c "
import sys,json; d=json.load(sys.stdin); print(d.get('last',{}).get('action'), 'rc', d.get('last',{}).get('rc'), d.get('readings'))"
}
lv_state() {
    lv measure > /dev/null
    curl -s -m 15 localhost:5002/power/status | python3 -c "
import sys,json; rows=(json.load(sys.stdin).get('readings') or {}).get('rows') or []
v={r['name']: float(r.get('v') or 0) for r in rows}
on=[v.get('ALINX 12V',0) > 11, v.get('Hybrids 3.3V',0) > 3.0, v.get('Hybrids 2.2V',0) > 2.0]
print('all-on' if all(on) else ('all-off' if v and all(x < 0.5 for x in v.values()) else 'mixed'))"
}
warm_until_ready() {
    python3 - "$1" "$2" <<'EOF'
import json, sys, time, urllib.request
G = 'http://localhost:5002'
def req(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(G + path, data=data, headers={'Content-Type': 'application/json'},
                               method='POST' if body is not None else 'GET')
    with urllib.request.urlopen(r, timeout=120) as f:
        return json.loads(f.read().decode())
for k in range(1, int(sys.argv[1]) + 1):
    try:
        req('/chip_config/warm_reset', {})
        t0 = time.time()
        while time.time() - t0 < 300:
            time.sleep(3)
            w = req('/chip_config/status').get('warm_reset', {})
            if w.get('running') is False:
                break
        failed = (w.get('last') or {}).get('failed')
    except Exception as e:
        failed = 'error %s' % e
    print('[%s] warm reset %d: failed=%s' % (time.strftime('%F %T'), k, failed), flush=True)
    if failed == 0:
        sys.exit(0)
    time.sleep(float(sys.argv[2]))
sys.exit(1)
EOF
}
finish() {   # HV down and OFF first, then LV (user rule)
    beat "end sequence"
    touch $H/GUARD_STOP
    local i
    for i in $(seq 1 30); do pgrep -f "hv_lab.py guard" > /dev/null || break; sleep 5; done
    pgrep -f "hv_lab.py guard" > /dev/null && pkill -f "hv_lab.py guard"
    [ "$HV_UP" = 1 ] && { say "ramp-down"; python3 $HVL ramp-down || say "ramp-down reported a problem"; }
    local lim=$(( $(date +%s) + 1800 )) m p
    while true; do
        m=$(maxv); p=$(npow)
        if [ -n "$m" ] && awk -v m="$m" 'BEGIN{exit !(m<5)}' && [ "$p" = 0 ]; then break; fi
        if [ "$(date +%s)" -ge "$lim" ]; then
            say "ALERT: HV not off after 30 min (max $m V, $p powered) - LV LEFT ON"; echo "ALERT $(date -Iseconds)" > $O/ALERT_END
            note "low-gain noise scans end: HV not off - LV left ON, needs a look"; beat ALERT_END; exit 1
        fi
        [ -n "$m" ] && awk -v m="$m" 'BEGIN{exit !(m<5)}' && [ "$p" != 0 ] && python3 $HVL ramp-down > /dev/null 2>&1
        sleep 30
    done
    say "HV OFF on all six channels (max vmon $m V)"; python3 $HVL state
    curl -s -m 30 -X POST -H 'Content-Type: application/json' -d "{\"file\": \"$V1H\"}" localhost:5002/chip_config/select > /dev/null
    note "low-gain noise scans end: HV OFF on all six channels; LV off"
    say "LV off: $(lv off | tr '\n' ' ' | cut -c1-300)"
    say "ENDDONE"; beat ENDDONE
}
# run a step in the background and stop it at the cut-off (TERM, then KILL); returns its exit code, 124 = cut off
step() {
    local name=$1; shift
    beat "$name"
    setsid "$@" &
    local pid=$!
    while kill -0 $pid 2>/dev/null; do
        if late; then
            say "CUT-OFF / STOP during $name: stopping it"
            kill -TERM -- -$pid 2>/dev/null; sleep 20; kill -KILL -- -$pid 2>/dev/null
            wait $pid 2>/dev/null; return 124
        fi
        sleep 10
    done
    wait $pid
}

say "low-gain noise chain, HV off (pid $$), cut-off $CUT"
beat "waiting for the v1/v3 test to end"
LATEST_S=$(date -d "$LATEST" +%s)
while ! grep -q "] ENDDONE" $PREV/supervisor.log 2>/dev/null; do
    [ -f $PREV/ALERT_END ] && { say "v1/v3 test ended with ALERT_END: NOT starting"; exit 1; }
    [ -f $O/STOP ] && { say "STOP before start: nothing touched"; exit 0; }
    [ "$(date +%s)" -ge "$LATEST_S" ] && { say "v1/v3 test not ended by $LATEST: NOT starting"; exit 1; }
    sleep 30
done
say "v1/v3 test ended (ENDDONE)"
[ "$(systemctl is-enabled sleep.target 2>&1)" = masked ] || { say "sleep.target NOT masked: stop"; exit 1; }
pgrep -f "hv_lab.py guard" > /dev/null && { say "a guard is still running: stop"; exit 1; }
sleep 60
below5 && [ "$(npow)" = 0 ] || { say "HV not off: stop (nothing touched)"; exit 1; }
note "low-gain noise scans (user 15 Dec, deck open point 1): HV OFF, cables plugged; LV on, gains 0.5 and 1 mV/fC (then 4.5 if time), monitor map + noise-vs-threshold scan each; LV off by 13:45"

say "LV on: $(lv on | tr '\n' ' ' | cut -c1-200)"; beat "LV boot"; sleep 300
[ "$(lv_state)" = all-on ] && warm_until_ready 20 30 && ping -c2 -W2 $FEC_IP > /dev/null \
    || { say "ALERT: LV / hybrids / FEC not ready"; echo "ALERT LV" > $O/ALERT; finish; exit 1; }
say "LV on, hybrids ready, FEC answers"

one_gain() {  # gain sg x0 points
    local g=$1 sg=$2 x0=$3 pts=$4
    local S=${P}gain${g}_peaktime200_opt_cosmic_gtest_v3_hv0.txt EQ=${P}gain${g}_peaktime200_opt_cosmic_noise_eq_hv0.txt
    for f in $S $EQ; do [ -e $CE/$f ] && { say "gain $g: $f exists, skipped (never overwrite)"; return 1; }; done
    python3 $T/vmm_trim.py sdt $CE/$V3H --out $O/$S --chips 2-19 --by 0 > /dev/null || return 1
    sed -i -E "/Hyb [1-9] Vmm [01] Reg bank1spi2 +Field sg /s/Field sg +[0-9]+/Field sg  $sg/" $O/$S
    sed -i "1i # $(date -Iseconds): low-gain noise scan start file = $V3H with sg $sg ($g mV/fC) on H1-H9" $O/$S
    local n; n=$(grep -cE "Hyb [1-9] Vmm [01] Reg bank1spi2 +Field sg  $sg( |$)" $O/$S)
    [ "$n" = 18 ] || { say "gain $g: $n gain lines (want 18)"; return 1; }
    install -m 660 -g basketp2 $O/$S $CE/$S
    mkdir -p $O/mapwork_g$g
    step map_g$g python3 $T/vmm_monitor_scan.py map --ext $CE/$S --unmask --bin ~/trim_work/build/vmm_monitor \
        --workdir $O/mapwork_g$g --out $O/map_g$g.json > $O/map_g$g.log 2>&1
    local rc=$?; say "gain $g: monitor map rc=$rc"
    [ $rc = 0 ] && [ -s $O/map_g$g.json ] || return 1
    late && return 1
    step scan_g$g python3 $T/fastscan/baseline_scan.py --out-dir $O/hv0_g$g --hv off --chips 2-19 \
        --start-file $S --map-start $O/map_g$g.json --x0 $x0 --eq-name $EQ \
        --points $pts --repeat "" --fixed-seconds 30 --map-at "" --no-refs --no-end-map \
        --restore $V1H > $O/hv0_g$g.stdout 2>&1
    say "gain $g: scan rc=$? $(grep ALLDONE $O/hv0_g$g/scan.log 2>/dev/null | tail -1 | cut -c1-250)"
}
PTS_LOW=20,16,13,11,10,9,8,7,6,5,4,3,2,1
one_gain 0.5 0 6 $PTS_LOW
late || one_gain 1.0 1 6 $PTS_LOW
# same-session gain-4.5 reference only if it can finish before the cut-off (~30 min)
if [ $(( CUT_S - $(date +%s) )) -gt 1980 ]; then one_gain 4.5 3 12 30,25,21,18,16,14,13,12,11,10,9,8,7,6,5,4,3
else say "no time for the gain-4.5 reference"; fi
finish
