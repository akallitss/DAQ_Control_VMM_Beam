#!/bin/bash
# Weekend ABBA test v3_hvm / v4_hvm with det4 at P2_IN, 18-21 Dec 2026, box dedippcy245. From det4_20261217.sh.
# User 18 Dec 18:25: "gas is ok, cabling unchanged, go with the v3/v4 ABBA". Question: is det4's higher silent share
# (14.9 % with v4 against 10.4 % for det3 with v1/v3) due to the v4 trims or to the detector; plus v3/v4 on det1, det2 and
# det2's drift over 60 h. Layout unchanged: IN det4 (VMM 2-7, only c3/c4/c5 cabled), MID det2, OUT det1, all 430/730 V.
#   A. checks, LV power cycle + warm resets + FEC   B. HV up (staged) + guard
#   C. 49-min runs, ABBA v3 v4 v4 v3 v3 v4 ... until DEADLINE   D. HV OFF, then LV off
# The muon analysis runs alongside on the box: /local/p2/data/analysis_abba_20261218 (loop_abba.sh, own systemd unit).
#   setsid nohup bash ~/trim_work/abba_det4_20261218.sh >> ~/trim_work/out/abba_det4_20261218/supervisor.log 2>&1 < /dev/null &
# STOP between runs: touch ~/trim_work/out/abba_det4_20261218/STOP (the end sequence still runs)
set -u
if [ -z "${V3_INHIBITED:-}" ]; then
    export V3_INHIBITED=1
    systemd-inhibit --what=sleep:idle --who=abba-probe --why=probe true > /dev/null 2>&1 && \
    exec systemd-inhibit --what=sleep:idle --who=abba_det4_20261218 --why="VMM v3/v4 ABBA with det4, HV on" --mode=block bash "$0" "$@"
fi
export KRB5CCNAME=KCM:
export HV_LAB_TARGETS='{"P2_IN_Mesh": 430, "P2_IN_Drift": 730}'
W=~/trim_work/out/abba_det4_20261218
DAQ=/local/p2/DAQ_Control_VMM_Beam
T=$DAQ/vmm_monitor_tool
HVL="$T/hv_lab.py"
H=~/trim_work/out/hv_lab
CE=/local/p2/testbench/TestBenchCERN/config_ext
DATA=/local/p2/data
FEC_IP=192.168.0.12
DEADLINE=${DEADLINE:-"2026-12-21 08:00"}
PFX=p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18
V1H=${PFX}_v1_hvm.txt
V3H=${PFX}_v3_hvm.txt
V4H=${PFX}_v4_hvm.txt
RUNHV_REF='{"hv_P2_IN_mesh": 430, "hv_P2_IN_drift": 730, "hv_P2_MID_mesh": 430, "hv_P2_MID_drift": 730, "hv_P2_OUT_mesh": 430, "hv_P2_OUT_drift": 730}'
MIN=49
SLOT_MIN=56
MAXRUNS=80
MAX_RECOVER=3
mkdir -p $W/cs_logs $H
CSV=$W/runs.csv
[ -f $CSV ] || echo "run,short,file,pass,start,end" > $CSV
END_S=$(date -d "$DEADLINE" +%s)
HV_UP=0
GPID=""
NREC=0
say() { echo "[$(date '+%F %T')] $*"; }
beat() { echo "$(date -Iseconds) $*" > $W/HEARTBEAT; }
stopped() { [ -f $W/STOP ] && { say "STOP flag"; return 0; }; return 1; }
note() { (cd $DAQ && .venv/bin/python lab_logbook.py note "$*" > /dev/null 2>&1) || say "logbook note failed"; }
renew() { kinit -R > /dev/null 2>&1 && say "kerberos renewed" || true; }
maxv() { python3 $HVL state 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="vmon") print $(i+1)}' | sort -g | tail -1; }
npow() { python3 $HVL state 2>/dev/null | awk '$3=="power" && $4=="1"' | wc -l; }
below5() { local m; m=$(maxv); [ -n "$m" ] && awk -v m="$m" 'BEGIN{exit !(m<5)}'; }
fec_ok() { ping -c2 -W2 $FEC_IP > /dev/null 2>&1; }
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
lv_state() {  # prints all-on | all-off | mixed
    lv measure > /dev/null
    curl -s -m 15 localhost:5002/power/status | python3 -c "
import sys,json; rows=(json.load(sys.stdin).get('readings') or {}).get('rows') or []
v={r['name']: float(r.get('v') or 0) for r in rows}
on=[v.get('ALINX 12V',0) > 11, v.get('Hybrids 3.3V',0) > 3.0, v.get('Hybrids 2.2V',0) > 2.0]
off=[x < 0.5 for x in v.values()]
print('all-on' if all(on) else ('all-off' if v and all(off) else 'mixed'))"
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
settings() { curl -s -m 30 -X POST -H 'Content-Type: application/json' -d "{\"changes\": $1}" localhost:5002/settings; echo; }
wait_hv_off() {  # up to 30 min: every channel power 0 and < 5 V (ramp-down re-sent if needed)
    local lim=$(( $(date +%s) + 1800 )) m p
    while true; do
        m=$(maxv); p=$(npow)
        if [ -n "$m" ] && awk -v m="$m" 'BEGIN{exit !(m<5)}' && [ "$p" = 0 ]; then say "HV off (max vmon $m V)"; return 0; fi
        [ "$(date +%s)" -ge "$lim" ] && { say "HV NOT off after 30 min (max $m V, $p powered)"; return 1; }
        [ -n "$m" ] && awk -v m="$m" 'BEGIN{exit !(m<5)}' && [ "$p" != 0 ] && python3 $HVL ramp-down > /dev/null 2>&1
        sleep 30
    done
}
start_guard() {
    rm -f $H/GUARD_STOP
    GUNTIL=$(date -d "$DEADLINE 30 minutes" +%Y-%m-%dT%H:%M)
    python3 $HVL guard --until $GUNTIL --on-trip retry-detector-off --retries 1 --end down >> $H/guard_abba_det4_20261218.stdout 2>&1 &
    GPID=$!
    say "guard started (pid $GPID) until $GUNTIL"
}
stop_guard() {
    touch $H/GUARD_STOP
    local i
    for i in $(seq 1 30); do pgrep -f "hv_lab.py guard" > /dev/null || break; sleep 5; done
    pgrep -f "hv_lab.py guard" > /dev/null && { say "guard still alive after 150 s: killing it"; pkill -f "hv_lab.py guard"; }
    GPID=""
}
hv_up() {
    echo "user 18 Dec: weekend v3/v4 ABBA with det4, IN det4 / MID det2 / OUT det1 all 430/730; guard: trip -> retry once, then that detector off; at the end HV OFF then LV off" > $H/HV_GO
    echo '{"hw": [], "detectors": [], "time": "'$(date -Iseconds)'", "note": "reset for the v3/v4 ABBA 18 Dec"}' > $H/GIVEN_UP.json
    say "ramp-up"; HV_UP=1
    python3 $HVL ramp-up --rup 5 --hold 120 --i-max 1.0 || say "ramp-up reported a problem"
    python3 $HVL state
    python3 $HVL check-on > /dev/null 2>&1 || { say "HV not at the operating point: $(python3 $HVL check-on 2>&1 | tail -1)"; return 1; }
    start_guard
}
lv_on_ready() {  # LV from off (power cycle), boot wait, warm resets, FEC ping
    local s; s=$(lv_state)
    if [ "$s" != "all-off" ]; then
        below5 || { say "lv_on_ready: HV not < 5 V - refusing to touch LV"; return 1; }
        say "LV state $s: LV off first (clean power cycle): $(lv off | tr '\n' ' ' | cut -c1-200)"; sleep 60
    fi
    say "LV on: $(lv on | tr '\n' ' ' | cut -c1-200)"; beat "LV boot wait"; sleep 300
    [ "$(lv_state)" = "all-on" ] || { say "LV not nominal: $(lv measure | tr '\n' ' ' | cut -c1-300)"; return 1; }
    warm_until_ready 20 30 || { say "hybrids never ready"; return 1; }
    fec_ok || { say "FEC $FEC_IP not answering after LV on"; return 1; }
    say "LV on, hybrids ready, FEC answers"
}
finish() {   # HV down and OFF first, then LV (user rule)
    beat "end sequence"
    stop_guard
    [ "$HV_UP" = 1 ] && { say "ramp-down"; python3 $HVL ramp-down || say "ramp-down reported a problem"; }
    if ! wait_hv_off; then
        echo "ALERT $(date -Iseconds): HV not off, LV left ON" > $W/ALERT_END
        note "v3/v4 ABBA end: HV not off - LV left ON, needs a look"; beat "ALERT_END"; exit 1
    fi
    python3 $HVL state
    curl -s -m 30 -X POST -H 'Content-Type: application/json' -d "{\"file\": \"$V1H\"}" localhost:5002/chip_config/select > /dev/null
    note "v3/v4 ABBA end: HV OFF on all six channels; LV off"
    say "LV off: $(lv off | tr '\n' ' ' | cut -c1-300)"
    say "ENDDONE"; beat "ENDDONE"
}
recover() {  # reason ; HV down -> LV power cycle -> HV up again
    NREC=$((NREC + 1))
    say "RECOVERY $NREC/$MAX_RECOVER: $1"; beat "recovery $NREC"
    note "v3/v4 ABBA: recovery $NREC ($1): HV down, LV power cycle, HV up"
    if [ $NREC -gt $MAX_RECOVER ]; then say "too many recoveries: ending"; return 1; fi
    stop_guard
    python3 $HVL ramp-down || say "ramp-down reported a problem"
    wait_hv_off || return 1
    HV_UP=0
    lv_on_ready || return 1
    hv_up || return 1
    settings "$RUNHV_REF" > /dev/null
    return 0
}
disk_ok() {
    local g
    g=$(df -BG --output=avail $DATA | tail -1 | tr -dc 0-9)
    [ "$g" -ge 65 ] || say "WARNING only ${g} GB free on $DATA (config_scan refuses below 60 GB)"
}
check_meta() {  # run, expected config file
    python3 - "$1" "$2" <<'EOF'
import json, sys
d = json.load(open('/local/p2/data/cosmics_3det_202610/runs/%s/run_config.json' % sys.argv[1]))
h = d['sub_runs'][0]['hvs']
want = {'0': {'0': 730, '1': 430, '2': 730, '3': 430}, '1': {'0': 430, '1': 730}}
ok = all(float(h[c][k]) == v for c, chs in want.items() for k, v in chs.items())
det = {x['name']: (x.get('chamber'), x['vmm_map']['enp2s0']['vmms']) for x in d['detectors']}
ok_det = det.get('P2_IN') == ('det4', [2, 3, 4, 5, 6, 7]) and det.get('P2_MID') == ('det2', [8, 9, 10, 11, 12, 13]) and det.get('P2_OUT') == ('det1', [14, 15, 16, 17, 18, 19])
ok_cfg = d.get('chip_config') == sys.argv[2]
print(('metadata OK' if ok and ok_det and ok_cfg else 'METADATA MISMATCH') + ': hvs %s | detectors %s | chip_config %s' % (h, det, d.get('chip_config')))
sys.exit(0 if ok and ok_det and ok_cfg else 1)
EOF
}
one_run() {  # short file pass
    local short=$1 file=$2 pass=$3 hhmm log run t0 t1 meta
    hhmm=$(date -d "+$((MIN + 18)) minutes" +%H:%M)
    log=$W/cs_logs/$(date +%Y%m%d_%H%M)_${pass}_${short}.log
    say "run $short ($pass): $file, until $hhmm"; beat "run $pass $short"
    (cd $DAQ && .venv/bin/python config_scan.py --until $hhmm --minutes $MIN --configs $file) > $log 2>&1
    run=$(grep -o "started run_[0-9]*" $log | tail -1 | cut -d' ' -f2)
    t0=$(grep "started run_" $log | tail -1 | cut -c1-19)
    if [ -n "$run" ] && grep -q "$run finished" $log; then
        t1=$(grep "$run finished" $log | tail -1 | cut -c1-19)
        echo "$run,$short,$file,$pass,$t0,$t1" >> $CSV
        say "  $(grep "$run finished" $log | tail -1 | cut -d'|' -f2-)"
        if meta=$(check_meta $run $file 2>&1); then say "  $meta" | cut -c1-200; else
            say "  $meta"; echo "ALERT $(date -Iseconds): $run metadata mismatch" >> $W/ALERT_META; fi
        return 0
    fi
    say "  NOT finished (${run:-no run started}): $(grep -v '^\s*$' $log | tail -3 | tr '\n' ' ' | cut -c1-500)"
    [ -n "$run" ] && echo "$run,$short,$file,$pass,$t0,FAILED" >> $CSV
    return 1
}


# ---------------------------------------------------------------------------------------------------------------
die() { say "ALERT: $1"; echo "ALERT $(date -Iseconds): $1" > $W/ALERT; note "v3/v4 ABBA stopped: $1"; HV_UP=1; finish; exit 1; }

say "v3/v4 ABBA supervisor (pid $$, under systemd-inhibit), runs until $DEADLINE"
beat "start"
[ "$(systemctl is-enabled sleep.target 2>&1)" = masked ] || { say "sleep.target is NOT masked: stop"; exit 1; }
for f in $V1H $V3H $V4H; do [ -f $CE/$f ] || { say "MISSING $CE/$f: stop"; exit 1; }; done
pgrep -x dumpcap > /dev/null && { say "a capture is running: stop"; exit 1; }
pgrep -f "hv_lab.py guard" > /dev/null && { say "an hv_lab guard is running: stop"; exit 1; }
curl -s -m 10 localhost:5002/power/status > /dev/null || { say "GUI not answering: stop"; exit 1; }
below5 || { say "HV on or banco not readable (max $(maxv) V): stop (nothing touched)"; exit 1; }
echo "user, $(date '+%F %T'): gas ok, cabling unchanged (det4 IN c3/c4/c5, det2 MID, det1 OUT), go with the v3/v4 ABBA" > $W/GAS_OK
note "Weekend v3/v4 ABBA with det4 at P2_IN started (gas ok, cabling unchanged per user): LV on, HV 430/730 V on all three, 49-min runs v3_hvm/v4_hvm alternating until $DEADLINE, then HV OFF and LV off"

# A. LV
lv_on_ready || die "LV, hybrids or FEC not ready"
stopped && { finish; exit 0; }

# B. HV up from 0 + guard
hv_up || die "HV did not reach the operating point"
grep -q P2_IN $H/GIVEN_UP.json && { say "ALERT: det4 switched off in the ramp"; echo "ALERT $(date -Iseconds): det4 off" > $W/ALERT_DET4; }
settings "$RUNHV_REF" > /dev/null

# C. runs, ABBA: v3 v4 v4 v3 v3 v4 ...  (v3 first: the last runs of 17-18 Dec were v4)
n=0; fails=0
while [ $n -lt $MAXRUNS ]; do
    stopped && { note "v3/v4 ABBA: runs stopped by the STOP flag"; break; }
    [ $(( END_S - $(date +%s) )) -lt $(( SLOT_MIN * 60 )) ] && { say "deadline $DEADLINE: no time for another run"; break; }
    renew; disk_ok
    if ! fec_ok; then recover "FEC not answering before a run" || break; fi
    [ -n "$GPID" ] && ! kill -0 $GPID 2>/dev/null && { say "guard process ended: restarting it"; start_guard; }
    python3 $HVL check-on > /dev/null 2>&1 || say "WARNING HV not all at target (guard may have switched a detector off): $(python3 $HVL check-on 2>&1 | tail -1)"
    if [ $(( ((n + 1) / 2) % 2 )) = 0 ]; then short=V3; file=$V3H; else short=V4; file=$V4H; fi
    n=$((n + 1))
    if one_run $short $file R$n; then fails=0; else
        fails=$((fails + 1))
        if [ $fails -ge 3 ]; then say "3 failed runs in a row: ending"; note "v3/v4 ABBA: 3 failed runs in a row - ending"; break; fi
        recover "run R$n failed" || break
        n=$((n - 1))   # repeat the same slot (keeps the ABBA balance)
    fi
done
# D. end
finish
