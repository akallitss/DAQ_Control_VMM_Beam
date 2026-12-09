#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pedestal and noise maps of every VMM channel, from the summary.json that
`pulser_pedestal.py summary` (or pedestal_measure.py) writes.

    pedestal_maps.py RESULT_DIR/summary.json
    pedestal_maps.py RESULT_DIR/summary.json --ref REFERENCE_DIR/summary.json

Pictures (PNG, written next to the summary unless --out-dir is given):
  pedestal_channels.png  one panel per chip: pedestal of each channel (dot) with its
                         noise rms as error bar, the chip median as a dashed line;
                         red = outlier channel (from the summary), a triangle at the
                         panel edge = value outside the drawn range (number printed).
                         With --ref the reference pedestals are drawn in grey behind.
  pedestal_map.png       chip x channel colour maps of the pedestal and of the noise rms.
                         Noise above the colour range is drawn in the top colour and
                         its value is written in the cell.
  pedestal_diff.png      (--ref only) chip x channel maps of pedestal and noise
                         MINUS the reference, +-3 ADC (pedestal) / +-1.5 ADC (noise) range.
  pedestal_diff.csv/.txt (--ref only) per channel and per chip differences.

Noise = the plain rms (std_adc) of the neighbour amplitudes at the lowest pulse
amplitude: the robust sigma of the summary moves in steps of 0.74 ADC (integer ADC),
too coarse for a map. A channel with noise rms < 0.5 ADC is drawn as 'stuck' (its
ADC gives always the same value). All values are ADC counts of the 10-bit amplitude (pdo).

Needs matplotlib: on the DAQ box run it with /local/p2/p2-readout/venv/bin/python
(pedestal_measure.py does that by itself).
"""

import argparse
import csv
import json
import os

import numpy as np

NCH = 64
PED_SPAN = 30.0          # drawn pedestal range around the median of all chips, +- ADC
DIFF_PED = 3.0           # +- range of the pedestal difference map
DIFF_NOISE = 1.5         # +- range of the noise difference map
NOISY_CHIP = 3.0         # a chip whose median noise is this many times the median of all chips is 'noisy'
STUCK_RMS = 0.5          # noise rms below this = the ADC always gives the same value (stuck channel)
MAX_NOTES = 4            # at most this many off-range channels named in a panel


def load(path):
    with open(path) as f:
        res = json.load(f)
    chips = sorted(int(c) for c in res['chips'])
    ped = np.full((len(chips), NCH), np.nan)
    rms = np.full((len(chips), NCH), np.nan)
    row = {c: i for i, c in enumerate(chips)}
    hv = {}
    for r in res['channels']:
        i = row[int(r['chip'])]
        ped[i, r['ch']] = r['pedestal_adc']
        rms[i, r['ch']] = r['std_adc']
        hv[int(r['chip'])] = (r['hyb'], r['vmm'])
    return {'path': path, 'res': res, 'chips': chips, 'ped': ped, 'rms': rms, 'hybvmm': hv}


def label(path, given):
    if given:
        return given
    return os.path.basename(os.path.dirname(os.path.abspath(path))) or path


def chip_name(d, c):
    h, v = d['hybvmm'].get(c, ('?', '?'))
    return 'chip %d (hyb %s vmm %s)' % (c, h, v)


def plot_channels(plt, d, ref, title, out):
    chips = d['chips']
    ncol = 6
    nrow = (len(chips) + ncol - 1) // ncol
    centre = float(np.nanmedian(d['ped']))
    lo, hi = centre - PED_SPAN, centre + PED_SPAN
    glob_rms = float(np.nanmedian(d['rms']))
    fig, axs = plt.subplots(nrow, ncol, figsize=(3.0 * ncol, 2.4 * nrow + 0.8), sharex=True, sharey=True,
                            squeeze=False)
    ch = np.arange(NCH)
    for k, c in enumerate(chips):
        ax = axs[k // ncol][k % ncol]
        i = d['chips'].index(c)
        p, s = d['ped'][i], d['rms'][i]
        cs = d['res']['chips'][str(c)]
        out_ch = set(cs.get('outliers_pedestal', [])) | set(cs.get('outliers_sigma', []))
        if ref is not None and c in ref['chips']:
            ax.plot(ch, ref['ped'][ref['chips'].index(c)], 'o', ms=2.5, color='0.72', zorder=1)
        noisy = cs['rms_median_adc'] > NOISY_CHIP * glob_rms
        stuck = np.isfinite(s) & (s < STUCK_RMS)
        ok = np.array([x not in out_ch for x in ch]) & ~stuck
        ax.errorbar(ch[ok], np.clip(p[ok], lo, hi), yerr=None if noisy else s[ok], fmt='o', ms=2.5, lw=0.8,
                    color='#1f5fa8', ecolor='#8fb3dc', zorder=2)
        bad = ~ok & ~stuck & np.isfinite(p)
        if bad.any():
            ax.errorbar(ch[bad], np.clip(p[bad], lo, hi), yerr=None if noisy else s[bad], fmt='o', ms=3.5,
                        lw=0.8, color='#c0392b', ecolor='#e6a49c', zorder=3)
        if stuck.any():
            ax.plot(ch[stuck], np.clip(p[stuck], lo, hi), 'x', ms=6, mew=1.5, color='#c0392b', zorder=4,
                    clip_on=False)
        med = cs['pedestal_median_adc']
        ax.axhline(med, ls='--', lw=0.8, color='0.35', zorder=0)
        off = [x for x in ch if np.isfinite(p[x]) and (p[x] > hi or p[x] < lo)]
        for x in off:
            y = hi if p[x] > hi else lo
            if not stuck[x]:
                ax.plot(x, y, 'v' if p[x] > hi else '^', ms=6, color='#c0392b', zorder=4, clip_on=False)
        notes = ['ch%d %s%.0f' % (x, 'stuck ' if stuck[x] else '', p[x]) for x in off]
        notes += ['ch%d stuck at %.0f' % (x, p[x]) for x in ch[stuck] if x not in off]
        if noisy:
            notes.insert(0, 'NOISY CHIP: rms ~%.0f ADC, bars not drawn' % cs['rms_median_adc'])
        if len(notes) > MAX_NOTES + noisy:
            notes = notes[:MAX_NOTES + noisy] + ['+ %d more' % (len(notes) - MAX_NOTES - noisy)]
        if notes:
            ax.text(0.02, 0.03, '\n'.join(notes), transform=ax.transAxes, fontsize=6.5, color='#c0392b',
                    va='bottom', bbox=dict(fc='white', ec='none', alpha=0.8, pad=1))
        miss = int(np.isnan(p).sum())
        ax.set_title('%s  med %.1f, rms %.1f%s' % (chip_name(d, c), med, cs['rms_median_adc'],
                                                      ', %d missing' % miss if miss else ''), fontsize=8)
        ax.set_ylim(lo, hi)
        ax.set_xlim(-1, NCH)
        ax.grid(alpha=0.25, lw=0.5)
    for k in range(len(chips), nrow * ncol):
        axs[k // ncol][k % ncol].axis('off')
    for ax in axs[-1]:
        ax.set_xlabel('channel')
    for r in axs:
        r[0].set_ylabel('pedestal [ADC]')
    note = ('dot = pedestal, bar = noise rms, dashed = chip median, red = outlier channel, '
            'x = stuck channel (rms < %.1f), triangle = outside the drawn range' % STUCK_RMS)
    if ref is not None:
        note += ', grey = reference ' + ref['label']
    fig.suptitle('%s\n%s' % (title, note), fontsize=10)
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


def heat(plt, fig, ax, z, chips, d, cmap, vmin, vmax, cbar_label, annotate_over=False, fmt='%.0f'):
    m = np.ma.masked_invalid(z)
    cm = plt.get_cmap(cmap).copy()
    cm.set_bad('#d9d9d9')
    im = ax.imshow(m, aspect='auto', cmap=cm, vmin=vmin, vmax=vmax, interpolation='nearest')
    ax.set_yticks(range(len(chips)))
    ax.set_yticklabels(['%d (h%s v%s)' % (c, *d['hybvmm'].get(c, ('?', '?'))) for c in chips], fontsize=7)
    ax.set_xticks(range(0, NCH, 4))
    ax.set_xticklabels(range(0, NCH, 4), fontsize=7)
    ax.set_xlabel('channel')
    ax.set_ylabel('chip (hybrid, vmm)')
    for r in range(len(chips) + 1):
        if r % 2 == 0:
            ax.axhline(r - 0.5, color='white', lw=1.2)
    if annotate_over:
        for r in range(z.shape[0]):
            row = z[r]
            over = np.isfinite(row) & ((row > vmax) | (row < vmin))
            if over.sum() > NCH // 2:          # whole chip off range: one note instead of 64 numbers
                ax.text(NCH / 2, r, 'chip off scale: median %s, range %s..%s' % (fmt % np.nanmedian(row),
                        fmt % np.nanmin(row), fmt % np.nanmax(row)), ha='center', va='center', fontsize=7,
                        color='black', bbox=dict(fc='white', ec='none', alpha=0.85, pad=1))
                continue
            for c in np.where(over)[0]:
                v = row[c]
                rgb = cm(1.0 if v > vmax else 0.0)[:3]          # the cell is drawn in the end colour
                lum = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
                ax.text(c, r, fmt % v, ha='center', va='center', fontsize=5.5,
                        color='black' if lum > 0.5 else 'white')
    cb = fig.colorbar(im, ax=ax, pad=0.01, extend='both')
    cb.set_label(cbar_label, fontsize=8)
    return im


def plot_maps(plt, d, title, out):
    chips = d['chips']
    centre = float(np.nanmedian(d['ped']))
    ped_lo, ped_hi = np.floor(centre - 15), np.ceil(centre + 15)
    glob_rms = float(np.nanmedian(d['rms']))
    quiet = [i for i, c in enumerate(chips)
             if d['res']['chips'][str(c)]['rms_median_adc'] <= NOISY_CHIP * glob_rms]
    rms_hi = float(np.ceil(np.nanpercentile(d['rms'][quiet], 99.5) + 0.5)) if quiet else float(np.nanmax(d['rms']))
    fig, axs = plt.subplots(2, 1, figsize=(15, 0.33 * len(chips) * 2 + 2.2))
    heat(plt, fig, axs[0], d['ped'], chips, d, 'viridis', ped_lo, ped_hi, 'pedestal [ADC]', annotate_over=True)
    axs[0].set_title('pedestal (values outside %.0f..%.0f ADC written in the cell)' % (ped_lo, ped_hi), fontsize=9)
    heat(plt, fig, axs[1], d['rms'], chips, d, 'magma', 0, rms_hi, 'noise rms [ADC]', annotate_over=True)
    axs[1].set_title('noise rms (values above %.0f ADC written in the cell); grey = not measured' % rms_hi, fontsize=9)
    fig.suptitle(title, fontsize=10)
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


def compare(d, ref):
    """Per channel and per chip differences d - ref (chips and channels present in both)."""
    rows, chips = [], {}
    for c in d['chips']:
        if c not in ref['chips']:
            continue
        i, j = d['chips'].index(c), ref['chips'].index(c)
        dp = d['ped'][i] - ref['ped'][j]
        dr = d['rms'][i] - ref['rms'][j]
        for k in range(NCH):
            if np.isfinite(dp[k]):
                rows.append({'chip': c, 'ch': k, 'pedestal_adc': round(float(d['ped'][i, k]), 2),
                             'pedestal_ref_adc': round(float(ref['ped'][j, k]), 2), 'dped_adc': round(float(dp[k]), 2),
                             'rms_adc': round(float(d['rms'][i, k]), 2), 'rms_ref_adc': round(float(ref['rms'][j, k]), 2),
                             'drms_adc': round(float(dr[k]), 2)})
        ok = np.isfinite(dp)
        both = ok & (ref['rms'][j] >= STUCK_RMS)
        if ok.any():
            chips[c] = {'n': int(ok.sum()), 'dped_median': round(float(np.median(dp[ok])), 2),
                        'abs_dped_median': round(float(np.median(np.abs(dp[ok]))), 2),
                        'abs_dped_max': round(float(np.max(np.abs(dp[ok]))), 2),
                        'n_abs_dped_gt_2': int((np.abs(dp[ok]) > 2).sum()),
                        'drms_median': round(float(np.nanmedian(dr[ok])), 2),
                        'rms_ratio_median': round(float(np.median(d['rms'][i][both] / ref['rms'][j][both])), 3)
                        if both.any() else None}
    return rows, chips


def plot_diff(plt, d, ref, title, out):
    chips = [c for c in d['chips'] if c in ref['chips']]
    dp = np.array([d['ped'][d['chips'].index(c)] - ref['ped'][ref['chips'].index(c)] for c in chips])
    dr = np.array([d['rms'][d['chips'].index(c)] - ref['rms'][ref['chips'].index(c)] for c in chips])
    sub = dict(d, chips=chips)
    fig, axs = plt.subplots(2, 1, figsize=(15, 0.33 * len(chips) * 2 + 2.2))
    heat(plt, fig, axs[0], dp, chips, sub, 'RdBu_r', -DIFF_PED, DIFF_PED, 'pedestal difference [ADC]',
         annotate_over=True, fmt='%.1f')
    axs[0].set_title('pedestal minus reference (outside +-%.0f ADC: value written in the cell)' % DIFF_PED, fontsize=9)
    heat(plt, fig, axs[1], dr, chips, sub, 'PuOr_r', -DIFF_NOISE, DIFF_NOISE, 'noise rms difference [ADC]',
         annotate_over=True, fmt='%.1f')
    axs[1].set_title('noise rms minus reference (outside +-%.1f ADC: value written in the cell)' % DIFF_NOISE,
                     fontsize=9)
    fig.suptitle(title, fontsize=10)
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('summary', help='summary.json of pulser_pedestal.py summary')
    ap.add_argument('--ref', help='summary.json of a reference measurement to compare with')
    ap.add_argument('--label', help='name of the measurement in the titles (default: its folder name)')
    ap.add_argument('--ref-label', help='name of the reference (default: its folder name)')
    ap.add_argument('--out-dir', help='where to write the pictures (default: next to the summary)')
    a = ap.parse_args(argv)

    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    d = load(a.summary)
    d['label'] = label(a.summary, a.label)
    ref = None
    if a.ref:
        ref = load(a.ref)
        ref['label'] = label(a.ref, a.ref_label)
    out = a.out_dir or os.path.dirname(os.path.abspath(a.summary))
    os.makedirs(out, exist_ok=True)
    title = 'VMM pedestal and noise per channel: %s' % d['label']

    written = []
    f = os.path.join(out, 'pedestal_channels.png')
    plot_channels(plt, d, ref, title, f)
    written.append(f)
    f = os.path.join(out, 'pedestal_map.png')
    plot_maps(plt, d, title, f)
    written.append(f)
    if ref is not None:
        rows, chips = compare(d, ref)
        f = os.path.join(out, 'pedestal_diff.png')
        plot_diff(plt, d, ref, '%s  minus  %s' % (d['label'], ref['label']), f)
        written.append(f)
        f = os.path.join(out, 'pedestal_diff.csv')
        with open(f, 'w', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        written.append(f)
        lines = ['%s  minus  %s (reference)' % (d['label'], ref['label']), '',
                 'chip   n  dped median  |dped| median  |dped| max  ch |dped|>2  drms median  rms ratio']
        for c, s in chips.items():
            lines.append('%4d  %2d  %+10.2f  %13.2f  %10.2f  %10d  %+10.2f  %9s'
                         % (c, s['n'], s['dped_median'], s['abs_dped_median'], s['abs_dped_max'],
                            s['n_abs_dped_gt_2'], s['drms_median'],
                            '-' if s['rms_ratio_median'] is None else '%.3f' % s['rms_ratio_median']))
        lines.append('ADC counts; dped = pedestal - reference pedestal per channel; drms the same for the noise rms; '
                     'rms ratio = median of rms / reference rms')
        txt = '\n'.join(lines)
        f = os.path.join(out, 'pedestal_diff.txt')
        with open(f, 'w') as fh:
            fh.write(txt + '\n')
        written.append(f)
        print(txt)
    for f in written:
        print('wrote', f)


if __name__ == '__main__':
    main()
