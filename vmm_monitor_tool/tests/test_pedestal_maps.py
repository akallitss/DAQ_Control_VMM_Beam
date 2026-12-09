"""Pedestal maps from a summary.json, without hardware."""
import json
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import pedestal_maps as pm  # noqa: E402


def write_summary(path, shift=0.0, noisy_chip=None, stuck=None, missing=None):
    """A summary.json like pulser_pedestal.py summary writes: chips 2-5, 64 channels each."""
    rng = np.random.default_rng(1)
    rows, chips = [], {}
    for c in (2, 3, 4, 5):
        peds = []
        for k in range(64):
            if missing and (c, k) in missing:
                continue
            ped = 40.0 + c + rng.normal(0, 4) + shift
            rms = 90.0 if c == noisy_chip else 3.5 + rng.normal(0, 0.3)
            if stuck and (c, k) in stuck:
                ped, rms = 0.0, 0.0
            rows.append({'chip': c, 'hyb': c // 2, 'vmm': c % 2, 'ch': k, 'pedestal_adc': round(ped, 2),
                         'sigma_adc': 2.97, 'std_adc': round(rms, 2), 'crosstalk_adc_per_dac': 0.01,
                         'amplitudes': [80, 160], 'extrapolated': True, 'n': 80000})
            peds.append(ped)
        rc = [r for r in rows if r['chip'] == c]
        chips[str(c)] = {'pedestal_median_adc': float(np.median(peds)),
                         'rms_median_adc': float(np.median([r['std_adc'] for r in rc])),
                         'outliers_pedestal': [], 'outliers_sigma': []}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'chips': chips, 'channels': rows}))
    return str(path)


def test_load_puts_channels_in_a_chip_by_channel_grid(tmp_path):
    p = write_summary(tmp_path / 'a' / 'summary.json', missing={(3, 10)})
    d = pm.load(p)
    assert d['chips'] == [2, 3, 4, 5]
    assert d['ped'].shape == (4, 64)
    assert np.isnan(d['ped'][1, 10]) and np.isfinite(d['ped'][1, 11])
    assert d['hybvmm'][3] == (1, 1)


def test_compare_gives_the_shift_and_ignores_stuck_reference_channels(tmp_path):
    ref = pm.load(write_summary(tmp_path / 'r' / 'summary.json', stuck={(2, 59)}))
    d = pm.load(write_summary(tmp_path / 'a' / 'summary.json', shift=0.5, stuck={(2, 59)}))
    rows, chips = pm.compare(d, ref)
    assert len(rows) == 4 * 64
    for c in (2, 3, 4, 5):
        assert chips[c]['dped_median'] == pytest.approx(0.5, abs=0.01)
        assert chips[c]['n_abs_dped_gt_2'] == 0
        assert np.isfinite(chips[c]['rms_ratio_median'])     # the stuck channel (rms 0) does not divide by zero


def test_main_writes_the_pictures_and_the_difference_table(tmp_path):
    pytest.importorskip('matplotlib')
    ref = write_summary(tmp_path / 'ref' / 'summary.json')
    cur = write_summary(tmp_path / 'cur' / 'summary.json', shift=1.0, noisy_chip=4, stuck={(2, 59)},
                        missing={(5, 0)})
    pm.main([cur, '--ref', ref, '--label', 'test', '--ref-label', 'reference'])
    out = tmp_path / 'cur'
    for f in ('pedestal_channels.png', 'pedestal_map.png', 'pedestal_diff.png', 'pedestal_diff.csv',
              'pedestal_diff.txt'):
        assert (out / f).stat().st_size > 0, f
    txt = (out / 'pedestal_diff.txt').read_text()
    assert 'test  minus  reference' in txt


def test_main_without_reference_writes_only_the_maps(tmp_path):
    pytest.importorskip('matplotlib')
    cur = write_summary(tmp_path / 'cur' / 'summary.json')
    pm.main([cur, '--out-dir', str(tmp_path / 'pics')])
    assert sorted(os.listdir(tmp_path / 'pics')) == ['pedestal_channels.png', 'pedestal_map.png']


def test_pedestal_measure_picks_the_reference_of_the_gain(tmp_path, monkeypatch):
    import pedestal_measure as meas
    monkeypatch.setattr(meas, 'REF_ROOT', str(tmp_path))
    write_summary(tmp_path / 'g45_hv0' / 'summary.json')
    start = 'p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt'
    assert meas.reference_for(start, 'auto') == str(tmp_path / 'g45_hv0' / 'summary.json')
    write_summary(tmp_path / 'g3_hv0' / 'summary.json')
    assert meas.reference_for(start.replace('gain4.5', 'gain3.0'), 'auto') == str(tmp_path / 'g3_hv0' / 'summary.json')
    assert meas.reference_for(start.replace('gain4.5', 'gain9'), 'auto') is None    # no 29 Nov set at gain 9
    assert meas.reference_for('no_gain_in_name.txt', 'auto') is None
    assert meas.reference_for(start, 'none') is None
    assert meas.reference_for(str(tmp_path / 'x.json'), 'auto') is None
    assert meas.reference_for(start, str(tmp_path / 'other.json')) == str(tmp_path / 'other.json')
