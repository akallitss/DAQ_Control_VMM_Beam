#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compare two fast-rate-scan fits (noise_ratefit.py fitpoints output) channel by channel.

Per channel: monitor baseline (mV), noise sigma (centre-fixed fit, mV), threshold distance above the baseline at the
start file of the scan (d_at_map, mV) and that distance in units of sigma (= how far into the noise the threshold sits).
Per chip: medians, the median change, and how many channels moved by more than --dbase mV or --dsig (relative).

    compare_fits.py A.json B.json [--labels 16Nov_hv0 1Dec_hv200] [--out cmp.json]

Chip -> chamber of each layout is printed for reference (16 Nov: VMM 8-13 det2 / 14-19 det1; from 24 Nov: 8-13 det1 /
14-19 det5; 2-7 det3 throughout).
"""
import argparse
import json
import statistics as st

LAYOUT = {'until_20261124': {**{c: 'det3' for c in range(2, 8)}, **{c: 'det2' for c in range(8, 14)},
                             **{c: 'det1' for c in range(14, 20)}},
          'from_20261124': {**{c: 'det3' for c in range(2, 8)}, **{c: 'det1' for c in range(8, 14)},
                            **{c: 'det5' for c in range(14, 20)}}}


def channels(fit):
    """{(chip, ch): {'base', 'sigma', 'd', 'nsig'}} for channels with a good centre-fixed fit."""
    out = {}
    for c, cd in fit['chips'].items():
        for ch, v in cd['channels'].items():
            if v.get('quality') != 'ok' or not v.get('fixed'):
                continue
            s = v['fixed']['sigma_mV']
            out[(int(c), int(ch))] = {'base': v['baseline_mV'], 'sigma': s, 'd': v['d_at_map_mV'],
                                      'nsig': v['d_at_map_mV'] / s if s else float('nan')}
    return out


def med(x):
    return st.median(x) if x else float('nan')


def compare(A, B, dbase=5.0, dsig=0.3):
    rows, common = {}, sorted(set(A) & set(B))
    for chip in sorted({c for c, _ in common}):
        k = [key for key in common if key[0] == chip]
        db = [B[x]['base'] - A[x]['base'] for x in k]
        rs = [B[x]['sigma'] / A[x]['sigma'] for x in k if A[x]['sigma']]
        dn = [B[x]['nsig'] - A[x]['nsig'] for x in k]
        rows[chip] = {'n': len(k), 'sigma_A': med([A[x]['sigma'] for x in k]), 'sigma_B': med([B[x]['sigma'] for x in k]),
                      'sigma_ratio': med(rs), 'dbase_med': med(db), 'dbase_rms': st.pstdev(db) if len(db) > 1 else 0.0,
                      'nsig_A': med([A[x]['nsig'] for x in k]), 'nsig_B': med([B[x]['nsig'] for x in k]),
                      'dnsig_med': med(dn), 'n_base_moved': sum(abs(d) > dbase for d in db),
                      'n_sigma_moved': sum(abs(r - 1) > dsig for r in rs)}
    return rows, len(common), len(set(A) - set(B)), len(set(B) - set(A))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('a'), ap.add_argument('b')
    ap.add_argument('--labels', nargs=2, default=['A', 'B'])
    ap.add_argument('--dbase', type=float, default=5.0, help='mV: baseline shift counted as moved')
    ap.add_argument('--dsig', type=float, default=0.3, help='relative sigma change counted as moved')
    ap.add_argument('--out')
    a = ap.parse_args()
    A, B = channels(json.load(open(a.a))), channels(json.load(open(a.b)))
    rows, n, onlyA, onlyB = compare(A, B, a.dbase, a.dsig)
    la, lb = a.labels
    print('%s vs %s: %d channels fitted in both (%d only in %s, %d only in %s)' % (la, lb, n, onlyA, la, onlyB, lb))
    print('threshold position = (threshold - baseline) / sigma at the start file of each scan (trimmed_Km18_v1)')
    print('%-4s %-11s %4s | %-15s %-6s | %-13s %-6s | %-17s %-6s' % ('chip', 'chamber', 'n', 'sigma mV A->B', 'ratio',
                                                                   'base shift mV', 'moved', 'thr/sigma A->B', 'moved'))
    for c, r in rows.items():
        print('%-4d %-11s %4d | %5.2f -> %5.2f   %5.2f  | %+5.1f (rms %3.1f) %4d  | %5.1f -> %5.1f (%+4.1f) %4d'
              % (c, '%s->%s' % (LAYOUT['until_20261124'][c], LAYOUT['from_20261124'][c]), r['n'], r['sigma_A'],
                 r['sigma_B'], r['sigma_ratio'], r['dbase_med'], r['dbase_rms'], r['n_base_moved'], r['nsig_A'],
                 r['nsig_B'], r['dnsig_med'], r['n_sigma_moved']))
    if a.out:
        json.dump({'labels': a.labels, 'files': [a.a, a.b], 'n_common': n, 'chips': rows}, open(a.out, 'w'), indent=1)


if __name__ == '__main__':
    main()
