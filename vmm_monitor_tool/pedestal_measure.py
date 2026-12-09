#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pedestal and noise of every VMM channel for ONE scenario, in one command (about 4 minutes).

Method (I. Mandjavidze, "On software utilities for P2/Basket health evaluation", 3 Aug 2026; used on this
stand on 16 and 29 Nov 2026): the chips are configured from a START exception file (the scenario: gain,
peaking time, trims...), with the chip thresholds raised by --sdt-up DAC counts so that noise does not
fire, neighbour read-out on (sng 1) and the internal test pulser on every third channel (3 phases). When a
pulsed channel fires, its two neighbours are read out too, without a signal of their own: their ADC is
pedestal + noise + a small crosstalk proportional to the pulse. Two pulse amplitudes (--amps) let the
crosstalk be extrapolated to zero. Result per channel: pedestal and noise in ADC counts; per chip: median
pedestal, channel-to-channel spread, noise.

Steps, all done here:
  1. checks: no DAQ run or capture going on, the DAQ GUI answers, LV is on; reads and RECORDS the high
     voltage (it never changes HV or LV: set them in the GUI before, if the scenario needs them);
  2. writes the measurement files (2 amplitudes x 3 phases) into config_ext (GUI drop-down);
  3. for each file: GUI "Configure chip" (warm reset + configuration, retried), acquisition on, 2 s capture
     with dumpcap, acquisition off (same as noise_probe.py; no run number, no logbook entry);
  4. analyses every capture (pulser_pedestal.py analyse, memory-capped) and makes the summary
     (pulser_pedestal.py summary): summary.txt, summary.json, summary.csv; then the maps
     (pedestal_maps.py): pedestal_channels.png, pedestal_map.png and, against the reference
     measurement of the same gain (29 Nov 2026, HV off; --ref to choose another, --ref none for none),
     pedestal_diff.png / .txt / .csv;
  5. at the end, ALWAYS: removes its files from config_ext again (copies stay in OUT/files) and
     configures the chips with the file that was selected in the GUI before (--no-restore to skip).

    pedestal_measure.py --ext START.txt --name g45_hv0                    # START = a file name in config_ext
    pedestal_measure.py --ext START.txt --name g45_hv0 --dry-run          # only check and write the files
    pedestal_measure.py --ext START.txt --name test --chips 2,3 --amps 80 # quicker, fewer chips, no extrapolation

Output folder (default ~/pedestal/<date>_<name>/): meta.json (who, when, start file, HV and LV readings,
software versions), files/ (the measurement files), *.pcapng (raw captures, ~150 MB each; --delete-pcap),
*.ped.json (per capture), summary.txt / .json / .csv (the result), pedestal_*.png (maps), pedestal_diff.*
(comparison with the reference).
Needs: membership of the groups basketp2 (files) and wireshark (captures). One person at a time on the stand.
"""

import argparse
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import noise_probe as NP  # noqa: E402
import pulser_files as PF  # noqa: E402
import vmm_trim as VT  # noqa: E402

EXT_DIR = os.path.join(NP.BENCH, 'config_ext')
PEDESTAL = os.path.join(HERE, 'pulser_pedestal.py')
MAPS = os.path.join(HERE, 'pedestal_maps.py')
REF_ROOT = '/local/p2/data/pedestal_tests/reference_20261129'   # g3_hv0, g45_hv0, g6_hv0, g45_hv200
APPLY_TRIES, APPLY_WAIT_S = 3, 20      # 29 Nov: right after LV on, the warm reset fails for 1-5 min
EMPTY_MB = 0.05                        # a capture this small = the read-out sent nothing (seen 7 times in scans)

LOGF = None


def log(msg):
    line = '[%s] %s' % (datetime.now().strftime('%H:%M:%S'), msg)
    print(line, flush=True)
    if LOGF:
        LOGF.write(line + '\n')
        LOGF.flush()


def explain(msg):
    """A plain-words line for people new to the VMM (indented under the step it belongs to)."""
    log('      ' + msg)


PLAN = """What this command will do (each step is explained as it happens):
  1. check that the bench is free and the electronics are powered; read the HV (never changed here);
  2. write {n} measurement files: your start file with the chip thresholds raised, neighbour read-out on and the
     test pulser on every third channel ({amps} pulse heights x 3 groups of channels);
  3. for each file: warm reset + configuration of the chips (through the GUI, watch its "VMM Chip Config" panel),
     acquisition on, {sec} s of recording, acquisition off, analysis;
  4. put the chips back to the file that was loaded before, and print the result table."""


def file_names(start, user, name, amps):
    """{(amp, phase): file name in config_ext} for the measurement files of one scenario."""
    stem = os.path.basename(start)[:-4] if start.endswith('.txt') else os.path.basename(start)
    return {(a, p): '%s_ped_%s_%s_a%d_p%d.txt' % (stem, user, name, a, p) for a in amps for p in (0, 1, 2)}


def make_files(start_path, chips, amps, sdt_up, workdir):
    """Write the measurement files into `workdir`: {(amp, phase): path}. The start file is kept except:
    thresholds +sdt_up on the chips, masks of those chips removed, neighbour read-out and test pulse on."""
    ext = VT.ExtFile.load(start_path)
    sdt = ext.sdt()
    missing = [c for c in chips if c not in sdt]
    if missing:
        raise SystemExit('chips %s have no sdt line in %s: choose a start file that sets the thresholds' % (missing, start_path))
    for c in chips:
        ext.set_sdt(c, sdt[c] + sdt_up)
    raised = os.path.join(workdir, 'start_sdt_plus%d.txt' % sdt_up)
    ext.write(raised, force=True)
    out = {}
    for a in amps:
        for p in (0, 1, 2):
            e, _ = PF.make(raised, chips, p, a, unmask=True)
            path = os.path.join(workdir, 'a%d_p%d.txt' % (a, p))
            e.write(path, force=True)
            out[(a, p)] = path
    return out


def lv_readings():
    st = NP.gui('/power/status')
    if not (st.get('readings') or {}).get('rows'):
        NP.gui('/power/run', {'action': 'measure'})
        for _ in range(30):
            time.sleep(2)
            st = NP.gui('/power/status')
            if not st.get('running'):
                break
    rows = (st.get('readings') or {}).get('rows') or []
    return {r['name']: (float(r.get('v') or 0), float(r.get('i') or 0)) for r in rows}


def lv_ok(rd):
    return (rd.get('ALINX 12V', (0, 0))[0] > 11 and rd.get('Hybrids 3.3V', (0, 0))[0] > 3.0
            and rd.get('Hybrids 2.2V', (0, 0))[0] > 2.0)


def hv_record():
    """Read-only: the six HV channels as text, or why they could not be read."""
    try:
        import hv_lab
        ch, _ = hv_lab.state()
        return {'summary': hv_lab.summary(ch),
                'max_vmon_V': max(abs(float(c.get('vmon', 0))) for c in ch.values())}
    except Exception as e:  # noqa: BLE001 - recorded, never blocking
        return {'summary': 'not readable: %s' % e, 'max_vmon_V': None}


def apply(name, nsettings=None):
    for i in range(1, APPLY_TRIES + 1):
        try:
            NP.select_and_apply(name)
            try:
                st = NP.gui('/chip_config/status')
                wr = ((st.get('warm_reset') or {}).get('last') or {})
                explain('warm reset: every hybrid restarts its link to the FEC; %s'
                        % ('all hybrids report "ready" (link status 4)' if wr.get('failed') == 0
                           else 'result %s' % wr.get('failed')))
                explain('configuration sent: FEC registers, hybrid registers, then all registers of every VMM%s'
                        % (' (%d settings from the file on top of the base configuration)' % nsettings if nsettings else ''))
            except Exception:  # noqa: BLE001 - the explanation is optional
                pass
            return
        except SystemExit as e:
            if i == APPLY_TRIES:
                raise SystemExit('Configure chip failed %d times for %s: %s' % (i, name, e))
            log('  Configure chip failed (%s); retry %d/%d in %d s' % (str(e)[:160], i, APPLY_TRIES - 1, APPLY_WAIT_S))
            time.sleep(APPLY_WAIT_S)


def capture(pcap, seconds, max_mb):
    """noise_probe.capture, step by step with explanations."""
    explain('acquisition ON: the FEC starts sending the hits of all chips to this PC (network card %s)' % NP.IFACE)
    NP.sc('acq-on')
    try:
        explain('recording %d s with dumpcap -> %s' % (seconds, os.path.basename(pcap)))
        subprocess.run(['dumpcap', '-q', '-i', NP.IFACE, '-a', 'duration:%d' % seconds,
                        '-a', 'filesize:%d' % (max_mb * 1000), '-w', pcap],
                       capture_output=True, text=True, timeout=seconds + 60)
    finally:
        NP.sc('acq-off')
        explain('acquisition OFF')
    return os.path.getsize(pcap) / 1e6 if os.path.exists(pcap) else 0.0


def capped(args, mem='4G'):
    cmd = ['systemd-run', '--user', '--scope', '-q', '-p', 'MemoryMax=' + mem, NP.P2_PY] + args
    return subprocess.run(cmd, capture_output=True, text=True, timeout=1800)


def main(argv=None):
    global LOGF
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--ext', required=True, help='START exception file (a name in config_ext, or a path to one there)')
    ap.add_argument('--name', required=True, help='short label of the scenario, e.g. g45_hv0 (letters, digits, _ -)')
    ap.add_argument('--chips', default='2-19', help='VMMs to measure (0..19; 0-1 = trigger hybrid H0)')
    ap.add_argument('--amps', default='80,160', help='test-pulse amplitudes (sdp10); two or more = crosstalk extrapolated')
    ap.add_argument('--seconds', type=int, default=2, help='capture time per file')
    ap.add_argument('--max-mb', type=int, default=400)
    ap.add_argument('--sdt-up', type=int, default=40, help='raise the chip thresholds by this many DAC counts')
    ap.add_argument('--out-dir', help='default ~/pedestal/<YYYYmmdd_HHMM>_<name>')
    ap.add_argument('--no-restore', action='store_true', help='do not configure the chips with the previous GUI file at the end')
    ap.add_argument('--delete-pcap', action='store_true', help='delete each capture once it is analysed')
    ap.add_argument('--dry-run', action='store_true', help='checks and files only; nothing configured or captured')
    ap.add_argument('--ref', default='auto',
                    help='summary.json to compare with; auto = the 29 Nov reference of the gain in the START file '
                         'name, HV off (%s/g<gain>_hv0); none = no comparison' % REF_ROOT)
    a = ap.parse_args(argv)

    if not all(ch.isalnum() or ch in '_-' for ch in a.name):
        ap.error('--name: letters, digits, _ and - only')
    start = os.path.basename(a.ext)
    start_path = os.path.join(EXT_DIR, start)
    if not os.path.isfile(start_path):
        ap.error('%s is not in %s' % (start, EXT_DIR))
    chips = VT.parse_list(a.chips, 0, VT.N_CHIPS - 1, 'chip')
    amps = [int(x) for x in a.amps.split(',')]
    if any(not 1 <= x <= 1023 for x in amps):
        ap.error('--amps: values 1..1023')
    user = getpass.getuser()
    out = os.path.abspath(os.path.expanduser(a.out_dir or '~/pedestal/%s_%s' % (datetime.now().strftime('%Y%m%d_%H%M'), a.name)))
    if os.path.exists(out) and os.listdir(out):
        ap.error('%s exists and is not empty: choose another --name or --out-dir' % out)
    os.makedirs(os.path.join(out, 'files'), exist_ok=True)
    LOGF = open(os.path.join(out, 'log.txt'), 'a')
    log('pedestal_measure: user %s, scenario %s, start %s, chips %s, amplitudes %s' % (user, a.name, start, a.chips, amps))
    print(PLAN.format(n=3 * len(amps), amps=len(amps), sec=a.seconds), flush=True)
    log('STEP 1: checks')

    # ---- 1. checks
    if NP.daq_run_active() or NP.capture_active():
        raise SystemExit('a DAQ run or a capture is going on: wait until it is finished')
    try:
        selected = NP.gui('/chip_config/status').get('selected')
    except Exception as e:  # noqa: BLE001
        raise SystemExit('the DAQ GUI does not answer on %s (%s): it must be running (ask the stand responsible)' % (NP.GUI, e))
    lv = lv_readings()
    hv = hv_record()
    log('LV: %s' % ', '.join('%s %.2f V %.2f A' % (k, v[0], v[1]) for k, v in lv.items()))
    log('HV (not touched by this tool): %s' % hv['summary'])
    if not a.dry_run and not lv_ok(lv):
        raise SystemExit('LV is not on (or not nominal): switch it on in the GUI (Power -> on), wait 5 minutes, try again')

    # ---- 2. files
    log('STEP 2: measurement files')
    explain('chip thresholds raised by %d DAC counts: noise alone no longer fires the channels' % a.sdt_up)
    explain('neighbour read-out ON: when a channel fires, its two neighbours are read too, below threshold')
    explain('test pulser ON for one channel in three: their neighbours are read at each pulse with no signal of their '
            'own, so their amplitude = pedestal + noise')
    work = make_files(start_path, chips, amps, a.sdt_up, os.path.join(out, 'files'))
    names = file_names(start, user, a.name, amps)
    clash = [n for n in names.values() if os.path.exists(os.path.join(EXT_DIR, n))]
    if clash and not a.dry_run:
        raise SystemExit('already in config_ext (a run with this name is going on, or was stopped): %s' % clash[0])
    meta = {'user': user, 'name': a.name, 'start_file': start, 'chips': chips, 'amps': amps, 'seconds': a.seconds,
            'sdt_up': a.sdt_up, 'time_start': datetime.now().isoformat(timespec='seconds'), 'gui_selection_before': selected,
            'lv_before': lv, 'hv_before': hv, 'files': {'a%d_p%d' % k: v for k, v in names.items()},
            'p2basket_sc': os.path.realpath('/local/p2/deploy/lib')}
    with open(os.path.join(out, 'meta.json'), 'w') as f:
        json.dump(meta, f, indent=1)
    log('measurement files written to %s/files (%d files)' % (out, len(work)))
    if a.dry_run:
        log('DRY RUN: nothing configured or captured. Files would be copied to config_ext as e.g. %s' % names[(amps[0], 0)])
        return

    placed = []
    try:
        for k, src in work.items():
            shutil.copy(src, os.path.join(EXT_DIR, names[k]))
            placed.append(names[k])
        # ---- 3. captures
        log('STEP 3: %d measurements (keep the GUI open: the "VMM Chip Config" panel shows each configuration)' % len(names))
        for i, k in enumerate(sorted(names), 1):
            n = names[k]
            pcap = os.path.join(out, n[:-4] + '.pcapng')
            log('measurement %d/%d: pulse height %d, pulsed channels %d,%d,%d,... (phase %d)'
                % (i, len(names), k[0], k[1], k[1] + 3, k[1] + 6, k[1]))
            nset = sum(1 for _ in VT.ExtFile.load(work[k]).settings())
            apply(n, nset)
            mb = capture(pcap, a.seconds, a.max_mb)
            if mb < EMPTY_MB:
                log('  EMPTY capture (%.3f MB): the read-out sent nothing; Configure chip again and repeat once' % mb)
                apply(n)
                mb = capture(pcap, a.seconds, a.max_mb)
                if mb < EMPTY_MB:
                    raise SystemExit('capture still empty after a new configuration: stopping (tell the stand responsible)')
            log('  captured %.0f MB' % mb)
            # ---- 4a. analysis of this capture
            r = capped([PEDESTAL, 'analyse', pcap, '--ext', work[k], '--chips', ','.join(map(str, chips)),
                        '--mb', '300', '--out', pcap[:-7] + '.ped.json', '--quiet'])
            if r.returncode != 0:
                raise SystemExit('analysis failed for %s: %s' % (pcap, (r.stdout + r.stderr)[-500:]))
            try:
                with open(pcap[:-7] + '.ped.json') as f:
                    pj = json.load(f)
                nb = [x['nb']['n'] for c in pj['chips'].values() for x in c['channels'].values()
                      if x['role'] in ('L', 'U') and x['nb'].get('n')]
                explain('analysis: %d hits in %.1f s; each neighbour channel was read about %d times without a signal'
                        % (pj['hits_total'], pj['live_s'], sorted(nb)[len(nb) // 2] if nb else 0))
            except Exception:  # noqa: BLE001
                pass
            if a.delete_pcap:
                os.remove(pcap)
    finally:
        for n in placed:
            try:
                os.remove(os.path.join(EXT_DIR, n))
            except OSError as e:
                log('could not remove %s from config_ext: %s' % (n, e))
        if placed:
            log('STEP 4: cleaning up')
            explain('measurement files removed from config_ext (copies kept in %s/files)' % out)
        if placed and selected:
            try:
                NP.gui('/chip_config/select', {'file': selected})
                if not a.no_restore:
                    log('chips back to the previous GUI file: %s' % selected)
                    explain('so the thresholds and the test pulser are back to normal for the next user or run')
                    apply(selected)
                else:
                    log('GUI selection back to %s (chips NOT configured: press Configure chip before a run)' % selected)
            except BaseException as e:  # noqa: BLE001 - report, never hide the first error
                log('could not restore the chips to %s: %s -- press Configure chip in the GUI' % (selected, e))
                traceback.print_exc()

    # ---- 4b. summary
    log('RESULT: per chip, pedestal = neighbour amplitude extrapolated to zero pulse height; noise = its spread')
    peds = [os.path.join(out, names[k][:-4] + '.ped.json') for k in sorted(names)]
    r = capped([PEDESTAL, 'summary'] + peds + ['--out', os.path.join(out, 'summary.json')])
    with open(os.path.join(out, 'summary.txt'), 'w') as f:
        f.write('scenario %s, start file %s, %s\nHV: %s\n\n' % (a.name, start, meta['time_start'], hv['summary']))
        f.write(r.stdout)
    print(r.stdout)
    if r.returncode != 0:
        raise SystemExit('summary failed: %s' % r.stderr[-500:])
    meta.update({'time_end': datetime.now().isoformat(timespec='seconds'), 'hv_after': hv_record()})
    with open(os.path.join(out, 'meta.json'), 'w') as f:
        json.dump(meta, f, indent=1)
    maps(out, a.name, start, a.ref)
    log('DONE: %s/summary.txt (per chip), summary.csv (per channel), pedestal_*.png (maps)' % out)


def reference_for(start, ref):
    """The summary.json to compare with: --ref as given, or for 'auto' the 29 Nov reference of the gain
    written in the START file name (gain3 / gain4.5 / gain6), HV off; None if there is none."""
    if ref == 'none':
        return None
    if ref != 'auto':
        return os.path.abspath(os.path.expanduser(ref))
    m = re.search(r'gain(\d+(?:\.\d+)?)', start)
    if not m:
        return None
    gain = ('%g' % float(m.group(1))).replace('.', '')          # gain3.0 -> 3, gain4.5 -> 45
    path = os.path.join(REF_ROOT, 'g%s_hv0' % gain, 'summary.json')
    return path if os.path.isfile(path) else None


def maps(out, name, start, ref):
    """Pedestal and noise maps (and the comparison with the reference). A failure here never spoils the
    measurement: the summary is already written."""
    explain('pictures of the result: one panel per chip, and chip x channel colour maps')
    args = [MAPS, os.path.join(out, 'summary.json'), '--label', '%s (%s)' % (name, os.path.basename(out))]
    r_path = reference_for(start, ref)
    if r_path:
        args += ['--ref', r_path, '--ref-label', os.path.basename(os.path.dirname(r_path))]
        log('comparison with the reference %s' % r_path)
    else:
        log('no reference to compare with (--ref %s)' % ref)
    try:
        r = capped(args, mem='2G')
    except Exception as e:  # noqa: BLE001 - the measurement is done; report and go on
        log('maps not made: %s' % e)
        return
    print(r.stdout)
    if r.returncode != 0:
        log('maps not made (the summary is fine): %s' % r.stderr[-500:])


if __name__ == '__main__':
    main()
