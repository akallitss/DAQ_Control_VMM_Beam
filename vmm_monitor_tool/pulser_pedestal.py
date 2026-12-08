#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pedestal and noise per channel from a capture taken with the internal test
pulser and neighbour read-out (files from pulser_files.py).

For every (chip, channel) it separates the hits by the over-threshold flag:
    over = 1   the channel fired by itself (pulsed channels: the pulse; others: noise)
    over = 0   read out only because a neighbour fired -> ADC = baseline + noise
and classifies each channel by its role in the phase:
    P  pulsed channel (st 1)
    U  upper neighbour (pulsed channel + 1)
    L  lower neighbour (pulsed channel - 1)
For the neighbour read-outs it gives n, mean, std (sigma), median and a robust
sigma (1.4826 x MAD), in ADC counts. For the pulsed channels it gives the
over-threshold rate (= pulser rate if every pulse is seen) and the ADC of the
pulse. Several phase captures can be merged later with `merge`.

    pulser_pedestal.py analyse CAPTURE.pcapng --ext PHASE_FILE.txt --chips 2,3 --out RESULT.json
    pulser_pedestal.py merge P0.json P1.json P2.json --out MERGED.json
    pulser_pedestal.py summary DIR/*_a*_p*.ped.json --out DIR/summary.json      # per channel + per chip

numpy only; reads pcapng blocks directly (same decoding as
cosmic_vmm_analysis/neighbor_baseline.py: VM3 payload, 6-byte words from
offset 16; chip = d1>>22 & 0x1F, adc = d1>>12 & 0x3FF, channel = d2>>8 & 0x3F,
over-threshold flag = d2>>14 & 1). Run it under a memory cap on the 8 GB box.
"""

import argparse
import json
import os
import re
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vmm_trim  # noqa: E402

NCH = 64


def gray2bin(g):
    b = g.copy()
    s = g >> 1
    while s.any():
        b ^= s
        s >>= 1
    return b


def decode(path, limit_mb=0, with_bcid=False):
    """-> chip, channel, adc, over (numpy arrays, in stream order) [+ bcid with with_bcid] and the time
    span (s) of the capture."""
    limit = int(limit_mb * 1e6) if limit_mb else None
    out = ([], [], [], [], [])
    t0 = t1 = None
    tick = 1e-6
    done = 0
    with open(path, 'rb', buffering=16 << 20) as f:
        head = f.read(12)
        if len(head) < 12 or struct.unpack('<I', head[8:12])[0] != 0x1A2B3C4D:
            raise SystemExit('%s: not a little-endian pcapng file' % path)
        f.seek(0)
        while True:
            hdr = f.read(8)
            if len(hdr) < 8:
                break
            btype, blen = struct.unpack('<II', hdr)
            body = f.read(blen - 8)
            if len(body) < blen - 8:
                break
            done += blen
            if limit and done > limit:
                break
            if btype == 1:
                o = 8
                while o + 4 <= len(body) - 4:
                    code, ln = struct.unpack('<HH', body[o:o + 4])
                    if code == 0:
                        break
                    if code == 9 and ln >= 1:
                        r = body[o + 4]
                        tick = 2.0 ** -(r & 0x7F) if r & 0x80 else 10.0 ** -r
                    o += 4 + ((ln + 3) & ~3)
                continue
            if btype != 6:
                continue
            _, ts_hi, ts_lo, caplen, _ = struct.unpack('<IIIII', body[:20])
            data = body[20:20 + caplen]
            off = 14
            if data[12:14] == b'\x81\x00':
                off = 18
            elif data[12:14] != b'\x08\x00':
                continue
            if len(data) < off + 28 or data[off + 9] != 17:
                continue
            p = data[off + (data[off] & 0x0F) * 4 + 8:]
            if len(p) < 22 or p[4:7] != b'VM3':
                continue
            t = ((ts_hi << 32) | ts_lo) * tick
            t0 = t if t0 is None else t0
            t1 = t
            nw = (len(p) - 22 + 5) // 6
            b = np.frombuffer(p, dtype=np.uint8, count=6 * nw, offset=16).reshape(-1, 6).astype(np.uint32)
            d1 = (b[:, 0] << 24) | (b[:, 1] << 16) | (b[:, 2] << 8) | b[:, 3]
            d2 = (b[:, 4] << 8) | b[:, 5]
            m = (d2 & 0x8000) != 0
            if m.any():
                d1, d2 = d1[m], d2[m]
                out[0].append(((d1 >> 22) & 0x1F).astype(np.uint8))
                out[1].append(((d2 >> 8) & 0x3F).astype(np.uint8))
                out[2].append(((d1 >> 12) & 0x3FF).astype(np.uint16))
                out[3].append(((d2 >> 14) & 1).astype(np.uint8))
                if with_bcid:
                    out[4].append(gray2bin((d1 & 0xFFF).astype(np.uint16)))
    arrs = [np.concatenate(x) if x else np.zeros(0, dtype=np.uint16) for x in out]
    if not with_bcid:
        arrs = arrs[:4]
    return arrs, ((t1 - t0) if t0 is not None else 0.0)


def hist_stats(h):
    """Statistics of an ADC histogram (1024 bins)."""
    n = int(h.sum())
    if n == 0:
        return {'n': 0}
    x = np.arange(h.size)
    mean = float((h * x).sum() / n)
    std = float(np.sqrt(max((h * (x - mean) ** 2).sum() / n, 0.0)))
    c = np.cumsum(h)
    med = int(np.searchsorted(c, (n + 1) / 2.0))
    dev = np.abs(x - med)
    order = np.argsort(dev, kind='stable')
    cd = np.cumsum(h[order])
    mad = float(dev[order][np.searchsorted(cd, (n + 1) / 2.0)])
    lo = int(np.searchsorted(c, 0.01 * n))
    hi = int(np.searchsorted(c, 0.99 * n))
    return {'n': n, 'mean': round(mean, 2), 'std': round(std, 2), 'median': med,
            'sigma_mad': round(1.4826 * mad, 2), 'p01': lo, 'p99': hi}


def roles(pulsed):
    """{channel: role} for one chip: P pulsed, U = pulsed+1, L = pulsed-1 (a channel can be both U and L
    only if two pulsed channels are 2 apart, which the 3-phase pattern avoids)."""
    r = {}
    for ch in pulsed:
        r[ch] = 'P'
    for ch in pulsed:
        if ch + 1 < NCH and ch + 1 not in r:
            r[ch + 1] = 'U'
        if ch - 1 >= 0 and ch - 1 not in r:
            r[ch - 1] = 'L'
    return r


def analyse(pcap, ext_path, chips, limit_mb=0):
    (chip, ch, adc, over), span = decode(pcap, limit_mb)
    ext = vmm_trim.ExtFile.load(ext_path)
    st = ext.channel_bits('st')
    masked = ext.channel_bits('sm')
    fin = ext.final()
    res = {'pcap': os.path.basename(pcap), 'ext': os.path.basename(ext_path), 'live_s': round(span, 3),
           'hits_total': int(chip.size), 'chips': {}}
    for c in chips:
        sel = chip == c
        cc, aa, oo = ch[sel].astype(np.int64), adc[sel].astype(np.int64), over[sel]
        H_nb = np.zeros((NCH, 1024), dtype=np.int64)
        H_ov = np.zeros((NCH, 1024), dtype=np.int64)
        if cc.size:
            np.add.at(H_nb, (cc[oo == 0], aa[oo == 0]), 1)
            np.add.at(H_ov, (cc[oo == 1], aa[oo == 1]), 1)
        pulsed = sorted(st.get(c, []))
        role = roles(pulsed)
        chans = {}
        for k in range(NCH):
            nb, ov = hist_stats(H_nb[k]), hist_stats(H_ov[k])
            chans[str(k)] = {'role': role.get(k, '-'), 'masked': k in masked.get(c, []),
                             'over_rate_hz': round(ov['n'] / span, 1) if span else None,
                             'nb': nb, 'over': ov}
        pr = [chans[str(k)]['over_rate_hz'] for k in pulsed if chans[str(k)]['over_rate_hz'] is not None]
        res['chips'][str(c)] = {
            'pulsed': pulsed,
            'sdp10': fin.get((c, 'bank1spi1', 'sdp10')),
            'sng': fin.get((c, 'bank1spi2', 'sng')),
            'pulsed_rate_hz_median': float(np.median(pr)) if pr else None,
            'channels': chans}
    return res


def print_table(res):
    print('%s  live %.2f s  %d hits' % (res['pcap'], res['live_s'], res['hits_total']))
    for c, d in res['chips'].items():
        print('chip %s: sdp10 %s sng %s, %d pulsed, median pulsed rate %s Hz'
              % (c, d['sdp10'], d['sng'], len(d['pulsed']), d['pulsed_rate_hz_median']))
        print('  ch role  over/s    pulse ADC (mean+-std) | nb n     mean   std  med  sig_mad  p01..p99')
        for k in range(NCH):
            x = d['channels'][str(k)]
            nb, ov = x['nb'], x['over']
            pulse = ('%6.1f +- %5.1f' % (ov['mean'], ov['std'])) if ov['n'] else '      -        '
            nbs = ('%6d %7.1f %5.1f %4d %6.1f  %4d..%d' % (nb['n'], nb['mean'], nb['std'], nb['median'],
                                                         nb['sigma_mad'], nb['p01'], nb['p99'])) if nb['n'] else '     0'
            print('  %2d  %s%s  %8.1f  %s | %s' % (k, x['role'], '*' if x['masked'] else ' ', x['over_rate_hz'] or 0,
                                                pulse, nbs))


def merge(paths):
    """Combine the phases: per channel, its L, U and combined neighbour statistics (combined from the
    pooled moments of L and U)."""
    out = {'phases': [os.path.basename(p) for p in paths], 'chips': {}}
    for p in paths:
        with open(p) as f:
            r = json.load(f)
        for c, d in r['chips'].items():
            oc = out['chips'].setdefault(c, {})
            for k, x in d['channels'].items():
                if x['role'] in ('L', 'U') and x['nb']['n']:
                    oc.setdefault(k, {})[x['role']] = dict(x['nb'], phase_file=r['pcap'])
    for c, oc in out['chips'].items():
        for k, d in oc.items():
            parts = [d[r] for r in ('L', 'U') if r in d]
            n = sum(q['n'] for q in parts)
            mean = sum(q['n'] * q['mean'] for q in parts) / n
            var = sum(q['n'] * (q['std'] ** 2 + (q['mean'] - mean) ** 2) for q in parts) / n
            d['combined'] = {'n': n, 'mean': round(mean, 2), 'std': round(var ** 0.5, 2)}
    return out


AMP_RE = re.compile(r'_a(\d+)_p(\d)\.ped\.json$')


def summary(paths, nmin=500):
    """Pedestal and noise per channel and per chip from the analysed phase captures of one scenario
    (files *_a<sdp10>_p<phase>.ped.json, from `analyse`).

    Per channel (same method as the 29 Nov 2026 pedestal run, P2_basket_analysis
    det2_audit_pedestal_run.py): the neighbour read-outs (roles L and U, at least `nmin` of them in a
    capture) give at each pulse amplitude an n-weighted mean ADC and robust sigma. The mean contains a
    small crosstalk proportional to the pulse, so the pedestal is the straight line through the
    amplitudes taken at amplitude 0 (least squares; with one amplitude only, the plain mean, flagged).
    Noise = the n-weighted robust sigma (1.4826 x MAD) at the lowest amplitude.
    Per chip: median pedestal, channel-to-channel spread of the pedestals (rms and robust), median and
    range of the noise, outlier channels (pedestal more than 5 robust spreads from the chip median,
    noise more than twice the chip median)."""
    acc = {}                                       # (chip, ch) -> amp -> [n, sum n*mean, sum n*sigma, sum n*std]
    used = []
    for p in paths:
        m = AMP_RE.search(p)
        if not m:
            raise SystemExit('%s: name must end in _a<amplitude>_p<phase>.ped.json' % p)
        amp = int(m.group(1))
        with open(p) as f:
            r = json.load(f)
        used.append(os.path.basename(p))
        for c, d in r['chips'].items():
            for k, x in d['channels'].items():
                nb = x['nb']
                if x['role'] not in ('L', 'U') or nb.get('n', 0) < nmin:
                    continue
                a = acc.setdefault((int(c), int(k)), {}).setdefault(amp, [0, 0.0, 0.0, 0.0])
                a[0] += nb['n']
                a[1] += nb['n'] * nb['mean']
                a[2] += nb['n'] * nb['sigma_mad']
                a[3] += nb['n'] * nb['std']
    rows = []
    for (c, k), by_amp in sorted(acc.items()):
        amps = sorted(by_amp)
        means = [by_amp[a][1] / by_amp[a][0] for a in amps]
        if len(amps) >= 2:
            slope, ped = np.polyfit(amps, means, 1)
        else:
            slope, ped = float('nan'), means[0]
        lo = by_amp[amps[0]]
        hyb, vmm = vmm_trim.hyb_vmm(c)
        rows.append({'chip': c, 'hyb': hyb, 'vmm': vmm, 'ch': k, 'pedestal_adc': round(float(ped), 2),
                     'sigma_adc': round(lo[2] / lo[0], 2), 'std_adc': round(lo[3] / lo[0], 2),
                     'crosstalk_adc_per_dac': round(float(slope), 4) if len(amps) >= 2 else None,
                     'amplitudes': amps, 'extrapolated': len(amps) >= 2,
                     'n': int(sum(by_amp[a][0] for a in amps))})
    chips = {}
    for c in sorted({r['chip'] for r in rows}):
        rc = [r for r in rows if r['chip'] == c]
        ped = np.array([r['pedestal_adc'] for r in rc])
        sig = np.array([r['sigma_adc'] for r in rc])
        std = np.array([r['std_adc'] for r in rc])
        med_p, med_s = float(np.median(ped)), float(np.median(sig))
        rob = float(1.4826 * np.median(np.abs(ped - med_p)))
        out_p = [r['ch'] for r in rc if rob > 0 and abs(r['pedestal_adc'] - med_p) > 5 * rob]
        out_s = [r['ch'] for r in rc if r['sigma_adc'] > 2 * med_s]
        chips[c] = {'channels_measured': len(rc), 'channels_missing': sorted(set(range(NCH)) - {r['ch'] for r in rc}),
                    'pedestal_median_adc': round(med_p, 2), 'pedestal_spread_rms_adc': round(float(ped.std()), 2),
                    'pedestal_spread_robust_adc': round(rob, 2), 'sigma_median_adc': round(med_s, 2),
                    'sigma_min_adc': round(float(sig.min()), 2), 'sigma_max_adc': round(float(sig.max()), 2),
                    'rms_median_adc': round(float(np.median(std)), 2), 'rms_min_adc': round(float(std.min()), 2),
                    'rms_max_adc': round(float(std.max()), 2),
                    'outliers_pedestal': out_p, 'outliers_sigma': out_s}
    return {'inputs': used, 'nmin': nmin, 'chips': chips, 'channels': rows}


def print_summary(res):
    print('chip hyb vmm  channels  pedestal   spread rms (robust)   noise rms median (min..max)   robust sigma   outliers')
    for c, s in res['chips'].items():
        out = []
        if s['outliers_pedestal']:
            out.append('pedestal ch %s' % ','.join(map(str, s['outliers_pedestal'])))
        if s['outliers_sigma']:
            out.append('noise ch %s' % ','.join(map(str, s['outliers_sigma'])))
        hyb, vmm = vmm_trim.hyb_vmm(int(c))
        print('%4d %3d %3d  %5d/64  %8.1f   %5.2f (%5.2f)          %5.2f (%5.2f..%6.2f)        %5.2f        %s'
              % (int(c), hyb, vmm, s['channels_measured'], s['pedestal_median_adc'], s['pedestal_spread_rms_adc'],
                 s['pedestal_spread_robust_adc'], s['rms_median_adc'], s['rms_min_adc'], s['rms_max_adc'],
                 s['sigma_median_adc'], '; '.join(out) or '-'))
    print('all values in ADC counts of the 10-bit amplitude (pdo). pedestal = neighbour ADC extrapolated to zero pulse '
          'amplitude; noise rms = plain standard deviation at the lowest amplitude; robust sigma = 1.4826 x MAD (steps of '
          '0.74 ADC because the ADC is an integer; the 29 Nov reference numbers use it)')


def write_csv(res, path):
    keys = ['chip', 'hyb', 'vmm', 'ch', 'pedestal_adc', 'sigma_adc', 'std_adc', 'crosstalk_adc_per_dac', 'extrapolated', 'n']
    with open(path, 'w') as f:
        f.write(','.join(keys) + '\n')
        for r in res['channels']:
            f.write(','.join('' if r[k] is None else str(r[k]) for k in keys) + '\n')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('analyse')
    s.add_argument('pcap')
    s.add_argument('--ext', required=True, help='the exception file the capture was taken with')
    s.add_argument('--chips', required=True)
    s.add_argument('--mb', type=float, default=0, help='read only the first MB (0 = all)')
    s.add_argument('--out', required=True)
    s.add_argument('--quiet', action='store_true')
    m = sub.add_parser('merge')
    m.add_argument('results', nargs='+')
    m.add_argument('--out', required=True)
    u = sub.add_parser('summary', help='pedestal and noise per channel and per chip of one scenario')
    u.add_argument('results', nargs='+', help='the *_a<amp>_p<phase>.ped.json files of the scenario')
    u.add_argument('--out', required=True, help='JSON output; a .csv with one line per channel is written next to it')
    u.add_argument('--nmin', type=int, default=500, help='minimum neighbour read-outs per channel and capture')
    a = ap.parse_args(argv)
    if a.cmd == 'summary':
        res = summary(a.results, a.nmin)
        with open(a.out, 'w') as f:
            json.dump(res, f, indent=1)
        write_csv(res, os.path.splitext(a.out)[0] + '.csv')
        print_summary(res)
        print('wrote', a.out, 'and', os.path.splitext(a.out)[0] + '.csv')
        return
    if a.cmd == 'analyse':
        res = analyse(a.pcap, a.ext, vmm_trim.parse_list(a.chips, 0, vmm_trim.N_CHIPS - 1, 'chip'), a.mb)
        with open(a.out, 'w') as f:
            json.dump(res, f, indent=1)
        if not a.quiet:
            print_table(res)
        print('wrote', a.out)
    else:
        res = merge(a.results)
        with open(a.out, 'w') as f:
            json.dump(res, f, indent=1)
        print('wrote', a.out)


if __name__ == '__main__':
    main()
