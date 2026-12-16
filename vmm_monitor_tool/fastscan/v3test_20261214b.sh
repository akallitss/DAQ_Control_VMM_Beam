#!/bin/bash
# v1 vs v3 trim test after the stand was rebuilt, 14 Dec 2026, DAQ box dedippcy245 -- RESTART (b), hardened.
# User 14 Dec: det5 is off the stand, det2 is back at P2_MID and the 24 Nov read-out swap is reversed (layout as before
# 23 Nov: MID det2 = H4-H6 / VMM 8-13, OUT det1 = H7-H9 / VMM 14-19; p2-setups 03610a0). v2 was calibrated with det5,
# so: new 200 V scan, new trim file v3 (same REF recipe), then REF runs alternating v1_hvm / v3_hvm, as long as the
# statistics need (DEADLINE), then HV OFF, then LV off. Gas OK, HV 420/720, 430/730, 430/730 (user).
# First attempt (v3test_20261214.sh) died at 10:04: the PC went to deep SUSPEND (desktop idle timer; a console login at
# 09:46) in the middle of the 200 V scan. The user masked sleep/suspend/hibernate (10:45). Hardening here (user: "make
# sure it's guarded against these things and able to run autonomously"):
#   * runs itself under systemd-inhibit (sleep + idle), and refuses to start if sleep.target is not masked
#   * clean LV power cycle at the start (the hybrid supplies were left on with the ALINX off)
#   * the 200 V scan is retried once after an HV-down + LV power cycle
#   * before every run: FEC ping + links; a failed run or a dead FEC -> recovery (guard stopped, HV down < 5 V,
#     LV power cycle, warm resets, HV up, guard restarted), at most MAX_RECOVER times, else the end sequence
#   * heartbeat file $W/HEARTBEAT (time + phase) for outside monitoring
#   A. scan (+fit)  B. v3 build + checks  C. HV up + guard  D. 60 s noise gate  E. ABBA runs  F. HV OFF, then LV off
#   setsid nohup bash ~/trim_work/v3test_20261214b.sh >> ~/trim_work/out/v3test_20261214b/supervisor.log 2>&1 < /dev/null &
# STOP between steps / runs: touch ~/trim_work/out/v3test_20261214b/STOP (the end sequence still runs)
set -u
if [ -z "${V3_INHIBITED:-}" ]; then
    export V3_INHIBITED=1
    systemd-inhibit --what=sleep:idle --who=v3test-probe --why=probe true > /dev/null 2>&1 && \
    exec systemd-inhibit --what=sleep:idle --who=v3test_20261214b --why="VMM v1/v3 trim test with HV on" --mode=block bash "$0" "$@"
fi
export KRB5CCNAME=KCM:
unset HV_LAB_TARGETS
W=~/trim_work/out/v3test_20261214b
DAQ=/local/p2/DAQ_Control_VMM_Beam
T=$DAQ/vmm_monitor_tool
HVL="$T/hv_lab.py"
H=~/trim_work/out/hv_lab
CE=/local/p2/testbench/TestBenchCERN/config_ext
DATA=/local/p2/data
FEC_IP=192.168.0.12
DEADLINE=${DEADLINE:-"2026-12-15 12:00"}
PFX=p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18
V1=${PFX}_v1.txt
V1H=${PFX}_v1_hvm.txt
V3N=${PFX}_v3
V3H=${V3N}_hvm.txt
RUNHV_REF='{"hv_P2_IN_mesh": 420, "hv_P2_IN_drift": 720, "hv_P2_MID_mesh": 430, "hv_P2_MID_drift": 730, "hv_P2_OUT_mesh": 430, "hv_P2_OUT_drift": 730}'
MIN=49
SLOT_MIN=56
MAXRUNS=32
MAX_RECOVER=3
mkdir -p $W/cs_logs $W/newtrim $W/probe $H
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
    python3 $HVL guard --until $GUNTIL --on-trip retry-detector-off --retries 1 --end down >> $H/guard_v3test_20261214b.stdout 2>&1 &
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
    echo "user 14 Dec: v1/v3 trim test at IN 420/720, MID det2 430/730, OUT det1 430/730; guard: trip -> retry once, then that detector off; at the end HV OFF then LV off" > $H/HV_GO
    echo '{"hw": [], "detectors": [], "time": "'$(date -Iseconds)'", "note": "reset for the v1/v3 test 14 Dec (b)"}' > $H/GIVEN_UP.json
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
        note "v1/v3 test end: HV not off - LV left ON, needs a look"; beat "ALERT_END"; exit 1
    fi
    python3 $HVL state
    curl -s -m 30 -X POST -H 'Content-Type: application/json' -d "{\"file\": \"$V1H\"}" localhost:5002/chip_config/select > /dev/null
    note "v1/v3 test end: HV OFF on all six channels; LV off"
    say "LV off: $(lv off | tr '\n' ' ' | cut -c1-300)"
    say "ENDDONE"; beat "ENDDONE"
}
recover() {  # reason ; HV down -> LV power cycle -> HV up again
    NREC=$((NREC + 1))
    say "RECOVERY $NREC/$MAX_RECOVER: $1"; beat "recovery $NREC"
    note "v1/v3 test: recovery $NREC ($1): HV down, LV power cycle, HV up"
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
want = {'0': {'0': 720, '1': 420, '2': 730, '3': 430}, '1': {'0': 430, '1': 730}}
ok = all(float(h[c][k]) == v for c, chs in want.items() for k, v in chs.items())
det = {x['name']: (x.get('chamber'), x['vmm_map']['enp2s0']['vmms']) for x in d['detectors']}
ok_det = det.get('P2_MID') == ('det2', [8, 9, 10, 11, 12, 13]) and det.get('P2_OUT') == ('det1', [14, 15, 16, 17, 18, 19])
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
scan_once() {  # attempt
    local d=$W/hv200_try$1
    say "fast_ratescan --hv 200 (attempt $1) -> $d"; beat "scan attempt $1"
    python3 $T/fastscan/fast_ratescan.py --hv 200 --out-dir $d --restore $V1H > $d.stdout 2>&1
    say "  $(grep ALLDONE $d/scan.log 2>/dev/null | tail -1 | cut -c1-300)"
    grep -q "ALLDONE status: ok" $d/scan.log 2>/dev/null || return 1
    ln -sfn $d $W/hv200
}

# ---------------------------------------------------------------------------------------------------------------
say "v1/v3 test supervisor b (pid $$, under systemd-inhibit), deadline $DEADLINE"
beat "start"
[ "$(systemctl is-enabled sleep.target 2>&1)" = masked ] || { say "sleep.target is NOT masked: stop (the PC could suspend)"; exit 1; }
for f in $V1 $V1H; do [ -f $CE/$f ] || { say "MISSING $CE/$f: stop"; exit 1; }; done
if [ -e $CE/${V3N}.txt ] || [ -e $CE/$V3H ]; then say "$V3N already in config_ext: stop (never overwrite)"; exit 1; fi
pgrep -x dumpcap > /dev/null && { say "a capture is running: stop"; exit 1; }
pgrep -f "hv_lab.py guard" > /dev/null && { say "an hv_lab guard is running: stop"; exit 1; }
curl -s -m 10 localhost:5002/power/status > /dev/null || { say "GUI not answering: stop"; exit 1; }
m=$(maxv)
[ -n "$m" ] || { say "banco not readable: stop (nothing touched)"; exit 1; }
awk -v m="$m" 'BEGIN{exit !(m<5)}' || { say "HV is ON (max $m V): stop (nothing touched)"; exit 1; }
note "v1/v3 trim test restarted (b) after the PC suspended at 10:04 (sleep now masked): 200 V fast scan -> v3, then 49-min REF runs alternating v1_hvm / v3_hvm until $DEADLINE, then HV OFF and LV off"

# A. LV (clean power cycle) + 200 V scan, one retry after HV down + LV power cycle
lv_on_ready || { say "ALERT: LV/hybrids/FEC not ready"; echo "ALERT $(date -Iseconds): LV start" > $W/ALERT; finish; exit 1; }
stopped && { finish; exit 0; }
if ! scan_once 1; then
    say "scan attempt 1 failed: HV down check, LV power cycle, retry"
    wait_hv_off || { echo "ALERT $(date -Iseconds): HV not off after scan 1" > $W/ALERT; finish; exit 1; }
    lv_on_ready && scan_once 2 || { say "ALERT: scan failed twice - no v3; end"; echo "ALERT $(date -Iseconds): scan failed twice" > $W/ALERT; finish; exit 1; }
fi
systemd-run --user --scope -q -p MemoryMax=4G python3 $T/noise_ratefit.py fitpoints --map $W/hv200/map_start.json \
    --sdtcal ~/trim_work/out/sdtcal.json --points $W/hv200 --out $W/fit_hv200.json > $W/fit_hv200.log 2>&1 \
    || { say "ALERT: fit failed"; echo "ALERT fit" > $W/ALERT; finish; exit 1; }
say "fit_hv200.json written"
stopped && { finish; exit 0; }

# B. v3
V3OK=1
(cd $T/fastscan && python3 ref_retrim.py --start-ext $CE/$V1 --map $W/hv200/map_start.json --fit $W/fit_hv200.json \
    --trimcurve ~/trim_work/out/trimcurve_ch5_40.json --name $V3N --out-dir $W/newtrim --chips 2-19 \
    --limit-hz 50 --burst-hz 1e4 --min-trim 8) > $W/newtrim/ref_retrim.out 2>&1 \
    || { say "ALERT: ref_retrim failed: $(tail -2 $W/newtrim/ref_retrim.out)"; V3OK=0; }
cat $W/newtrim/ref_retrim.out
if [ "$V3OK" = 1 ]; then
    cp $W/newtrim/$V3H $W/newtrim/${V3N}_hvm.nomasks.txt
    python3 - $CE/$V1 $CE/$V1H $W/newtrim/${V3N}.txt $W/newtrim/$V3H $W/newtrim/${V3N}.report.json <<'EOF' || V3OK=0
import json, re, sys
v1, v1h, v3, v3h, rep = sys.argv[1:]
rd = lambda p: [l.rstrip('\n') for l in open(p)]
sm = lambda ls: [l for l in ls if re.search(r'Field\s+sm\s', l)]
core = lambda ls: [l for l in ls if l.strip() and not l.startswith('#') and not re.search(r'Field\s+(sd|sm)\s', l)]
L1, L1h, L3, L3h = map(rd, (v1, v1h, v3, v3h))
have = set(sm(L3h))
add = [l for l in sm(L1h) if l not in have]
if add:
    L3h += ['# 2026-12-14: HV-on burst masks carried over from p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt (a 200 V calibration scan cannot see them)'] + add
    open(v3h, 'w').write('\n'.join(L3h) + '\n')
print('masks carried over from v1_hvm: %d; v3_hvm masks now %d (v1_hvm %d)' % (len(add), len(sm(L3h)), len(sm(L1h))))
ok = True
if core(L1) != core(L3) or core(L1h) != core(L3h):
    print('CHECK FAILED: v3 differs from v1 outside the sd/sm lines'); ok = False
r = json.load(open(rep))['chips']
miss = [c for c in range(2, 20) if str(c) not in r]
if miss:
    print('CHECK FAILED: no data for chips %s' % miss); ok = False
tot = {c: (r[str(c)]['old_total_hz'], r[str(c)]['pred_total_hz']) for c in range(2, 20) if str(c) in r}
print('predicted noise at 200 V per chip (old v1 -> v3, Hz): ' + ', '.join('%d: %.0f->%.0f' % (c, a, b) for c, (a, b) in tot.items()))
sys.exit(0 if ok else 1)
EOF
fi
if [ "$V3OK" = 1 ]; then
    install -m 660 -g basketp2 $W/newtrim/${V3N}.txt $CE/${V3N}.txt && install -m 660 -g basketp2 $W/newtrim/$V3H $CE/$V3H \
        && say "v3 copied into config_ext" || { say "ALERT: copy failed"; V3OK=0; }
fi
[ "$V3OK" = 1 ] || { say "ALERT: v3 not usable - REF runs with v1_hvm only"; echo "ALERT $(date -Iseconds): v3 not built/checked" > $W/ALERT_V3; }
stopped && { finish; exit 0; }

# C. HV up + guard (scan left the LV on)
fec_ok || { recover "FEC not answering before the HV ramp" || { finish; exit 1; }; }
if [ "$HV_UP" = 0 ]; then
    hv_up || { note "v1/v3 test: HV did not reach the operating point - no runs"; finish; exit 1; }
    say "Run HV (metadata): $(settings "$RUNHV_REF")"
fi

# D. 60 s noise gate at the operating HV (one retry after a recovery if the probe itself failed)
gate() {
    python3 $T/noise_probe.py --ext $V1H --ext $V3H --seconds 60 --out-dir $W/probe --restore > $W/probe/probe.log 2>&1
    [ -f $W/probe/${V1H%.txt}.rates.json ] && [ -f $W/probe/${V3H%.txt}.rates.json ]
}
if [ "$V3OK" = 1 ]; then
    beat "noise gate"
    if ! gate; then
        say "noise probe failed: $(tail -2 $W/probe/probe.log | tr '\n' ' ' | cut -c1-300)"
        recover "noise probe failed" && gate || { say "noise probe failed again: v1 only"; V3OK=0; echo "ALERT $(date -Iseconds): noise probe failed twice" > $W/ALERT_V3; }
    fi
fi
if [ "$V3OK" = 1 ]; then
    python3 - $W/probe/${V1H%.txt}.rates.json $W/probe/${V3H%.txt}.rates.json <<'EOF' || { V3OK=0; echo "ALERT $(date -Iseconds): v3 failed the 60 s noise gate" > $W/ALERT_V3; }
import json, sys
def rates(p):
    d = json.load(open(p)); s = d['live_s'] or 1e-9
    return {int(c): sum(v.values()) / s for c, v in d['hits'].items()}, d['live_s']
a, la = rates(sys.argv[1]); b, lb = rates(sys.argv[2])
print('60 s at the operating HV, live %.0f / %.0f s; chip rate v1_hvm -> v3_hvm (Hz):' % (la, lb))
for c in range(2, 20):
    print('  chip %2d  %10.0f  %10.0f' % (c, a.get(c, 0), b.get(c, 0)))
ta, tb = sum(a.get(c, 0) for c in range(2, 20)), sum(b.get(c, 0) for c in range(2, 20))
print('  total    %10.0f  %10.0f' % (ta, tb))
bad = [c for c in range(2, 20) if b.get(c, 0) > 1e5 and b.get(c, 0) > 3 * a.get(c, 0)]
ok = lb > 20 and tb < 3 * ta + 2e4 and not bad
print('v3 gate: %s%s' % ('PASS' if ok else 'FAIL', (' (hot chips %s)' % bad) if bad else ''))
sys.exit(0 if ok else 1)
EOF
fi
stopped && { finish; exit 0; }

# E. runs, ABBA: v3 v1 v1 v3 v3 v1 ...
note "v1/v3 test: HV at 420/720, 430/730, 430/730 V, guard on; runs: $([ "$V3OK" = 1 ] && echo 'v3_hvm/v1_hvm alternating (ABBA)' || echo 'v1_hvm only (v3 not usable)')"
n=0; fails=0
while [ $n -lt $MAXRUNS ]; do
    stopped && { note "v1/v3 test: runs stopped by the STOP flag"; break; }
    [ $(( END_S - $(date +%s) )) -lt $(( SLOT_MIN * 60 )) ] && { say "deadline $DEADLINE: no time for another run"; break; }
    renew; disk_ok
    if ! fec_ok; then recover "FEC not answering before a run" || break; fi
    [ -n "$GPID" ] && ! kill -0 $GPID 2>/dev/null && { say "guard process ended: restarting it"; start_guard; }
    python3 $HVL check-on > /dev/null 2>&1 || say "WARNING HV not all at target (guard may have switched a detector off): $(python3 $HVL check-on 2>&1 | tail -1)"
    if [ "$V3OK" = 1 ] && [ $(( ((n + 1) / 2) % 2 )) = 0 ]; then short=V3; file=$V3H; else short=V1; file=$V1H; fi
    n=$((n + 1))
    if one_run $short $file R$n; then fails=0; else
        fails=$((fails + 1))
        if [ $fails -ge 3 ]; then say "3 failed runs in a row: ending"; note "v1/v3 test: 3 failed runs in a row - ending"; break; fi
        recover "run R$n failed" || break
        n=$((n - 1))   # repeat the same slot (keeps the ABBA balance)
    fi
done
# F. end
finish
