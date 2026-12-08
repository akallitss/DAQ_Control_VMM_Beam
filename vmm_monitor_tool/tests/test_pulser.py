"""Pulser phase files and the pedestal/noise bookkeeping, without hardware."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import pulser_files as pf  # noqa: E402
import pulser_pedestal as pp  # noqa: E402
import vmm_trim as vt  # noqa: E402


def base_file(tmp_path):
    lines = ['# base']
    for chip in range(20):
        h, v = chip // 2, chip % 2
        lines.append('Sys 0 Bec 0 Hyb %d Vmm %d Reg bank1spi2   Field sng  0' % (h, v))
    lines.append('Sys 0 Bec 0 Hyb 1 Vmm 0 Reg channel[09] Field sm   1')
    lines.append('Sys 0 Bec 0 Hyb 1 Vmm 0 Reg channel[10] Field st   1')    # an old test-pulse line
    p = tmp_path / 'base.txt'
    p.write_text('\n'.join(lines) + '\n')
    return str(p)


def test_three_phases_cover_every_channel_as_L_and_U():
    seen = {ch: set() for ch in range(64)}
    for phase in (0, 1, 2):
        for ch, role in pp.roles(pf.pulsed_channels(phase)).items():
            seen[ch].add(role)
    for ch in range(64):
        assert 'P' in seen[ch]
        if ch > 0:
            assert 'U' in seen[ch], ch
        if ch < 63:
            assert 'L' in seen[ch], ch


def test_phase_file(tmp_path):
    ext, rep = pf.make(base_file(tmp_path), [2, 3], 0, 80, unmask=True)
    fin = ext.final()
    for c in (2, 3):
        assert fin[(c, 'bank1spi2', 'sng')] == 1
        assert fin[(c, 'bank1spi1', 'sdp10')] == 80
        assert sorted(ext.channel_bits('st')[c]) == list(range(0, 64, 3))
    assert fin[(4, 'bank1spi2', 'sng')] == 0                 # other chips untouched
    assert 9 not in ext.channel_bits('sm').get(2, [])        # unmasked
    assert rep[2]['unmasked'] == [9]
    assert 10 not in ext.channel_bits('st')[2]               # the old test-pulse line is gone


def test_hist_stats_gaussian():
    rng = np.random.default_rng(1)
    h = np.bincount(np.clip(np.round(rng.normal(45, 4.3, 200000)), 0, 1023).astype(int), minlength=1024)
    s = pp.hist_stats(h)
    assert abs(s['mean'] - 45) < 0.05 and abs(s['std'] - 4.33) < 0.1    # rounding adds 1/12
    assert s['median'] == 45


def test_merge_combines_L_and_U(tmp_path):
    def res(name, role, mean, std, n):
        return {'pcap': name, 'chips': {'2': {'channels': {'5': {'role': role, 'nb': {'n': n, 'mean': mean, 'std': std}}}}}}
    import json
    a, b = tmp_path / 'a.json', tmp_path / 'b.json'
    a.write_text(json.dumps(res('a', 'L', 40.0, 4.0, 1000)))
    b.write_text(json.dumps(res('b', 'U', 44.0, 4.0, 1000)))
    m = pp.merge([str(a), str(b)])
    c = m['chips']['2']['5']['combined']
    assert c['n'] == 2000 and c['mean'] == 42.0 and abs(c['std'] - (16 + 4) ** 0.5) < 0.01


def test_rate_fit_recovers_sigma():
    import math
    import noise_ratefit as nr
    sigma, f0, d0 = 3.2, 1.5e6, 1.0
    pts = []
    for d in [x * 1.5 for x in range(2, 16)]:
        r = f0 * math.exp(-(d - d0) ** 2 / (2 * sigma ** 2))
        pts.append((d, r, int(r * 30)))
    fit = nr.fit_channel(pts, 0.3, 30000)
    assert abs(fit['free']['sigma_mV'] - sigma) < 0.01
    assert abs(fit['free']['d0_mV'] - d0) < 0.05
    assert abs(math.log(fit['free']['f0_Hz'] / f0)) < 0.01


def _phase_result(amp, phase, ped, xtalk, sigma, n=1000, chip='2'):
    """A fake `analyse` result: every L/U channel of the phase reads ped + xtalk*amp with the given noise."""
    chans = {}
    for ch, role in pp.roles(pf.pulsed_channels(phase)).items():
        nb = {'n': n, 'mean': ped(ch) + xtalk * amp, 'std': sigma + 0.3, 'sigma_mad': sigma} if role in 'LU' else {'n': 0}
        chans[str(ch)] = {'role': role, 'nb': nb}
    return {'pcap': 'x', 'chips': {chip: {'channels': chans}}}


def test_summary_extrapolates_to_zero_amplitude(tmp_path):
    import json
    paths = []
    for amp in (80, 160):
        for phase in (0, 1, 2):
            p = tmp_path / ('scen_a%d_p%d.ped.json' % (amp, phase))
            p.write_text(json.dumps(_phase_result(amp, phase, lambda ch: 40.0 + (ch % 4), 0.02, 3.5)))
            paths.append(str(p))
    res = pp.summary(paths)
    by = {r['ch']: r for r in res['channels']}
    assert len(by) == 64                                     # every channel is L or U in some phase
    for ch, r in by.items():
        assert abs(r['pedestal_adc'] - (40.0 + ch % 4)) < 0.01, ch     # crosstalk removed
        assert abs(r['crosstalk_adc_per_dac'] - 0.02) < 1e-3 and r['extrapolated']
        assert r['sigma_adc'] == 3.5 and r['std_adc'] == 3.8
    s = res['chips'][2]
    assert s['channels_measured'] == 64 and s['outliers_pedestal'] == [] and s['outliers_sigma'] == []
    assert abs(s['pedestal_median_adc'] - 41.5) < 0.01 and s['rms_median_adc'] == 3.8


def test_summary_flags_outliers_and_skips_low_statistics(tmp_path):
    import json
    paths = []
    for phase in (0, 1, 2):
        r = _phase_result(80, phase, lambda ch: 200.0 if ch == 7 else 40.0 + (ch % 3), 0.0, 3.0)
        r['chips']['2']['channels']['20']['nb'] = {'n': 10, 'mean': 40.0, 'std': 3.0, 'sigma_mad': 3.0}   # too few
        if r['chips']['2']['channels']['30']['role'] in 'LU':
            r['chips']['2']['channels']['30']['nb']['sigma_mad'] = 9.0
        p = tmp_path / ('one_a80_p%d.ped.json' % phase)
        p.write_text(json.dumps(r))
        paths.append(str(p))
    res = pp.summary(paths)
    by = {r['ch']: r for r in res['channels']}
    assert not by[0]['extrapolated'] and by[0]['crosstalk_adc_per_dac'] is None   # one amplitude: plain mean
    s = res['chips'][2]
    assert 7 in s['outliers_pedestal'] and 30 in s['outliers_sigma']
    assert 20 not in by and 20 in s['channels_missing']       # below --nmin in every capture: not measured


def test_summary_needs_amplitude_in_name(tmp_path):
    import json
    import pytest
    p = tmp_path / 'noname.ped.json'
    p.write_text(json.dumps(_phase_result(80, 0, lambda ch: 40.0, 0.0, 3.0)))
    with pytest.raises(SystemExit):
        pp.summary([str(p)])
