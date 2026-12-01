"""Tests of the REF re-trim logic (no hardware)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'fastscan'))
import ref_retrim as RR  # noqa: E402

# a channel's measured curve: rate falls by x10 per 2 mV
PTS = [(10.0, 1000.0), (12.0, 100.0), (14.0, 10.0), (16.0, 1.0)]


def test_rate_at_interpolates_log_linear():
    assert abs(RR.rate_at(PTS, 13.0) - 31.62) < 0.1
    assert RR.rate_at(PTS, 9.0) == 1000.0                     # below the range: the lowest point's rate
    assert RR.rate_at(PTS, 18.0) <= 1.0                       # above the range: falls on, never above the top
    assert RR.rate_at([(10.0, 50.0), (12.0, 60.0)], 14.0) == 60.0   # not falling at the top: keep the last rate


def test_valid_points_drop_masked_tail():
    ch = {'points': [[5.0, 9e4], [10.0, 1e4], [15.0, 10.0]], 'masked_from_offset': -2}
    # d_map 15, 2.5 mV per sdt -> masked at offset -2 = d 10: the 5 mV point was taken while masked
    assert RR.valid_points(ch, 2.5, 15.0) == [(10.0, 1e4), (15.0, 10.0)]


def test_tune_channel_rules():
    assert RR.tune_channel(PTS, 15.0, 20, 1.1, 50.0, 1e4)[3] == 'ok'
    t, k, r, act = RR.tune_channel(PTS, 12.0, 20, 1.1, 50.0, 1e4)     # 100 Hz -> raise
    assert act == 'raised' and k == 1 and t == 19 and r <= 50.0
    assert RR.tune_channel([(10.0, 5e4), (16.0, 2e4)], 16.0, 20, 1.1, 50.0, 1e4)[3] == 'mask_burst'
    assert RR.tune_channel(PTS, 10.0, 1, 1.1, 50.0, 1e4)[3] == 'mask_floor'   # only one step of room left
