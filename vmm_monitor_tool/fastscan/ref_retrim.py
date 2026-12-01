#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Re-make the REF trim file (trimmed_Km18_v1 recipe) for a new stand layout from ONE fast rate scan.

User, 1 Dec 2026: a new trim file for the current layout (det5 at P2_MID, read-out swapped, new PC), with the SAME
recipe as the REF file, calibrated with all six HV channels at 200 V (fast_ratescan.py --hv 200).

The 13 Nov recipe (docs/PER_CHANNEL_THRESHOLDS.md) and what this tool does for each step:
  1. equalize + refine threshold-baseline inside each chip (chip sdt unchanged = the K=-18 level)
     -> `refine` of vmm_monitor_scan.py on the scan's map_start.json (a map of the start file, i.e. with its trims),
        --min-trim 8 as on 13 Nov. One pass: the start file is already equalized.
  2. the tuner raised every channel above --limit-hz (50 Hz) until it was below, masking only at trim 0
     -> done from the MEASURED rate curve of each channel in the same scan (fit json 'points', d in mV above the
        baseline, rate in Hz, at the calibration HV): its rate at the refined threshold is interpolated
        (log-linear), and it is raised by the fewest trim steps that bring it to <= --limit-hz.
  3. `sl 1` on the blind channels: kept (they are lines of the start file; only the trim lines are replaced).
  4. the `_hvm` variant masks burst channels: here every channel above --burst-hz even at the highest threshold of the
     scan, or that cannot reach --limit-hz before trim 0. The base file keeps only the masks of the start file.

Writes into --out-dir: NAME.txt, NAME_hvm.txt (exception files; copy them into config_ext/ to use), NAME.report.json.

    ref_retrim.py --start-ext config_ext/..._trimmed_Km18_v1.txt --map SCAN/map_start.json --fit fit.json \
        --trimcurve out/trimcurve_ch5_40.json --name p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v2 \
        --out-dir DIR [--chips 2-19 --limit-hz 50 --burst-hz 1e4 --min-trim 8]
"""
import argparse
import json
import math
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import vmm_monitor_scan as VMS  # noqa: E402
import vmm_trim as VT  # noqa: E402


# ----------------------------------------------------------------- pure logic (tested) --
def valid_points(ch, mv_per_sdt, d_map):
    """(d, rate) points of a channel measured while it was NOT masked, sorted by d. A channel masked at offset o
    was measured at o (that is what masked it) and not below it."""
    pts = sorted((float(d), float(r)) for d, r in ch.get('points', []))
    mo = ch.get('masked_from_offset')
    if mo is not None:
        dmin = d_map + mo * mv_per_sdt - 1e-6
        pts = [(d, r) for d, r in pts if d >= dmin]
    return pts


def rate_at(pts, d, floor=0.01):
    """Rate (Hz) at threshold distance d from measured (d, rate) points: log-linear interpolation; above the highest
    point the last two points' log slope, never above that point's rate; below the lowest point its rate."""
    if not pts:
        return 0.0
    if d <= pts[0][0]:
        return pts[0][1]
    for (d1, r1), (d2, r2) in zip(pts, pts[1:]):
        if d1 <= d <= d2:
            if d2 == d1:
                return r2
            l1, l2 = math.log(max(r1, floor)), math.log(max(r2, floor))
            v = math.exp(l1 + (l2 - l1) * (d - d1) / (d2 - d1))
            return 0.0 if v <= floor * 1.0001 else v
    d2, r2 = pts[-1]
    if len(pts) < 2 or r2 <= floor:
        return r2
    d1, r1 = pts[-2]
    if r1 <= r2 or d2 == d1:            # not falling at the top: keep the last rate (conservative)
        return r2
    slope = (math.log(r2) - math.log(max(r1, floor))) / (d2 - d1)    # < 0
    return min(r2, math.exp(math.log(r2) + slope * (d - d2)))


def tune_channel(pts, d_new, trim_new, step_mv, limit_hz, burst_hz):
    """(trim, raise_steps, predicted_rate, action) for one channel after refine.
    action: 'ok' (<= limit already), 'raised', 'mask_burst' (above burst_hz at the highest measured threshold),
    'mask_floor' (needs more than trim 0 allows)."""
    if pts and pts[-1][1] > burst_hz:
        return trim_new, 0, rate_at(pts, d_new), 'mask_burst'
    r = rate_at(pts, d_new)
    if r <= limit_hz:
        return trim_new, 0, r, 'ok'
    for k in range(1, trim_new + 1):                 # raising the threshold = lowering the trim
        r = rate_at(pts, d_new + k * step_mv)
        if r <= limit_hz:
            return trim_new - k, k, r, 'raised'
    return 0, trim_new, r, 'mask_floor'


# ----------------------------------------------------------------------------- main --
def build(start_ext, m, fit, mv_per_trim, chips, limit_hz, burst_hz, min_trim):
    table, info = VMS.refine(m, mv_per_trim, chips, min_trim=min_trim)
    old = start_ext.trims()
    trims, masks, rep = {}, {}, {}
    for c in chips:
        cs = str(c)
        if cs not in table or cs not in fit['chips']:
            continue
        fc = fit['chips'][cs]
        step, mps = mv_per_trim[cs], fc['mV_per_sdt']
        trims[c], masks[c] = {}, []
        r = rep[cs] = {'refined': 0, 'raised': {}, 'mask_burst': [], 'mask_floor': [], 'no_curve': 0,
                       'pred_total_hz': 0.0, 'old_total_hz': 0.0}
        for ch_s, t_ref in table[cs].items():
            ch = int(ch_s)
            t0 = int(old.get(c, {}).get(ch, m.get('trims', {}).get(cs, {}).get(ch_s, 0)))
            r['refined'] += int(t_ref != t0)
            v = fc['channels'].get(ch_s)
            if not v or v.get('d_at_map_mV') is None:
                trims[c][ch] = t_ref
                r['no_curve'] += 1
                continue
            d_map = float(v['d_at_map_mV'])
            pts = valid_points(v, mps, d_map)
            d_new = d_map - (t_ref - t0) * step           # higher trim = lower threshold
            t, k, pr, act = tune_channel(pts, d_new, t_ref, step, limit_hz, burst_hz)
            r['old_total_hz'] += rate_at(pts, d_map)
            trims[c][ch] = t
            if act == 'raised':
                r['raised'][ch_s] = k
                r['pred_total_hz'] += pr
            elif act.startswith('mask'):
                r[act].append(ch)
                masks[c].append(ch)
            else:
                r['pred_total_hz'] += pr
    return trims, masks, rep, info


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--start-ext', required=True)
    ap.add_argument('--map', required=True, help="the scan's map_start.json (a map of the start file)")
    ap.add_argument('--fit', required=True, help='noise_ratefit.py fitpoints output of the same scan')
    ap.add_argument('--trimcurve', required=True)
    ap.add_argument('--name', required=True, help='file name without .txt')
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--chips', default='2-19')
    ap.add_argument('--limit-hz', type=float, default=50.0)
    ap.add_argument('--burst-hz', type=float, default=1e4)
    ap.add_argument('--min-trim', type=int, default=8)
    a = ap.parse_args()
    chips = VT.parse_list(a.chips, 0, VT.N_CHIPS - 1, 'chip')
    start = VT.ExtFile.load(a.start_ext)
    m, fit = json.load(open(a.map)), json.load(open(a.fit))
    if os.path.basename(m['meta'].get('ext', '')) != os.path.basename(a.start_ext):
        raise SystemExit('the map was taken with %s, not with --start-ext %s' % (m['meta'].get('ext'), a.start_ext))
    mvt = VMS._per_chip(a.trimcurve, 'mV_per_trim', 1.1)
    trims, masks, rep, info = build(start, m, fit, mvt, chips, a.limit_hz, a.burst_hz, a.min_trim)
    os.makedirs(a.out_dir, exist_ok=True)
    note = 'ref_retrim %s: refine of %s + %g Hz tune from %s (%s)' % (
        datetime.now().isoformat(timespec='seconds'), os.path.basename(a.map), a.limit_hz, os.path.basename(a.fit),
        os.path.basename(a.start_ext))
    base = VT.ExtFile(list(start.lines))
    allt = start.trims()
    for c, d in trims.items():
        allt.setdefault(c, {}).update(d)
    base.set_trims(allt, note)
    p_base = os.path.join(a.out_dir, a.name + '.txt')
    base.write(p_base, force=True)
    hvm = VT.ExtFile(list(base.lines))
    hvm.lines.append('# %s: burst / unreachable channels masked (_hvm)' % a.name)
    for c, chs in sorted(masks.items()):
        hyb, vmm = VT.hyb_vmm(c)
        for ch in sorted(chs):
            hvm.lines.append('Sys 0 Bec 0 Hyb %d Vmm %d Reg channel[%02d] Field sm   1' % (hyb, vmm, ch))
    p_hvm = os.path.join(a.out_dir, a.name + '_hvm.txt')
    hvm.write(p_hvm, force=True)
    json.dump({'args': vars(a), 'made': datetime.now().isoformat(timespec='seconds'), 'chips': rep,
               'refine_info': info, 'masks_hvm': {str(c): v for c, v in masks.items() if v}},
              open(os.path.join(a.out_dir, a.name + '.report.json'), 'w'), indent=1)
    print('chip  refined  raised (steps: n)        masked (burst / floor)   noise at the calibration HV: old -> new (Hz)')
    for c in chips:
        r = rep.get(str(c))
        if not r:
            print('%4d  no data' % c)
            continue
        hist = {}
        for k in r['raised'].values():
            hist[k] = hist.get(k, 0) + 1
        print('%4d  %7d  %-24s %-24s %9.0f -> %.0f' % (c, r['refined'], ' '.join('%d:%d' % kv for kv in sorted(hist.items())) or '-',
                                                   '%s / %s' % (r['mask_burst'] or '-', r['mask_floor'] or '-'),
                                                   r['old_total_hz'], r['pred_total_hz']))
    print('wrote %s\n      %s' % (p_base, p_hvm))


if __name__ == '__main__':
    main()
