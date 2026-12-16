# Handoff: v3 trims, low-gain noise and the P2_OUT problem (written 16 Dec 2026)

For the next session on the Saclay VMM cosmic stand. Covers 14-16 Dec 2026.

## 1. Short version

- **Trim files:** v3 sees muons as well as v1 and has far less noise. Recommended as the default, **not switched: the user
  has not decided**. The GUI still selects v1_hvm.
- **P2_OUT (det1) is bad:** ~45 % of muons leave no hit, against 8.5 % on 19-22 Nov. Same with v1 and v3, so not the trims.
- **P2_MID (det2) got worse during the test:** ~12 % to ~20 % silent in 24 h, with both files. Cause unknown.
- **Electronics gain 1 and 0.5 mV/fC:** no sign of a lower threshold in charge (preliminary).
- **Data of 14-15 Dec may have only one copy**, on the DAQ box: the backup disk is not attached.

## 2. State of the stand (read 16 Dec 17:20)

| Item | State |
|---|---|
| HV, six channels | off, at most 0.5 V |
| LV, three supplies | off, below 1 mV |
| Chip configuration selected in the GUI | `p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt` |
| Last run | run_494; nothing queued, no supervisor or analysis loop running |
| Suspend on the box | masked (it stopped the first attempt on 14 Dec) |
| Detectors | **unknown**: on 15 Dec the user went to the lab to disconnect "the detector"; which one was not said |

The layout file (`/local/p2/p2-setups/lab_saclay_2026.yaml`, entry of 14 Dec) still says IN = det3 (VMM 2-7), MID = det2
(VMM 8-13, hybrids H4-H6), OUT = det1 (VMM 14-19, H7-H9). Correct it before the next run if the cabling changed.

Access: `ssh vmm-DAQ-daplxa`, DAQ code in `/local/p2/DAQ_Control_VMM_Beam`. Rules: gas before HV; HV off before LV; check HV
before any run; calibrate at HV 200 V; cap the memory of every test.

## 3. v1 against v3 (runs 466-494)

14 Dec 11:46 to 15 Dec 11:47, 14 runs with v1 and 15 with v3 in alternating order, mesh/drift 420/720 V (IN) and 430/730 V
(MID, OUT). v3 was built from a noise scan at HV 200 V on 14 Dec, in the layout above.

| Chamber | Silent v1 | Silent v3 | Found v1 | Found v3 | Silent 19-22 Nov (v1) |
|---|---|---|---|---|---|
| P2_IN det3 | 10.4 +- 0.4 % | 10.4 +- 0.4 % | 81.8 % | 83.2 % | 9.5 % |
| P2_MID det2 | 16.9 +- 0.4 % | 16.5 +- 0.4 % | 72.8 % | 76.2 % | 13.2 % |
| P2_OUT det1 | 44.1 +- 0.6 % | 45.1 +- 0.5 % | 49.8 % | 50.4 % | 8.5 % |

Silent = no hit near the expected muon position. Found = hit where expected, same denominator. Errors are statistical only.

- A v3 run is ~0.45 GB, a v1 run ~12 GB. Total noise in a 60 s check at working HV: 9.8 kHz with v3, 651 kHz with v1.
- **P2_OUT** was bad from the first run and stayed at 41-49 %. Silent share per chip (v1 / v3): 14: 11/9, 15: 33/29,
  **16: 57/63**, 17: 39/38, **18: 62/66**, 19: 26/28 %. Not yet separated: cable or hybrid seating, gas, HV contact, det1 itself.
- **P2_MID** rise: 10.6-14 % in the first runs, 19-23 % in the last ones. P2_IN stayed flat.

## 4. Low-gain noise scans (15 Dec, HV off, detector cables plugged)

Purpose: open point 1 of the 14 Dec VMM calibration deck (is the ~3 mV noise the chip and cable, or the chamber and pickup?).

| Electronics gain | Noise sigma, median | In charge | Channels measured |
|---|---|---|---|
| 4.5 mV/fC (16 Nov, earlier layout) | ~3.0 mV | ~0.67 fC | most |
| 1 mV/fC | ~0.7 mV | ~0.7 fC | 323 of 1140 |
| 0.5 mV/fC | ~0.44 mV | ~0.9 fC | 77 of 1140 |

- The noise roughly follows the gain, which points to the input side (chip input, pad, cable or pickup).
- Weak points: each sigma uses two points, assumes the peak noise rate of 4.5 mV/fC, and the threshold step (~0.8 mV) is as
  wide as the noise.
- Most channels never reached 1 kHz, even ~7 mV below baseline. Not explained; a comparator that ignores small noise is a
  guess, not tested.
- Not done: any scan with the cable unplugged, and the same-day 4.5 mV/fC scan with the cable plugged.

## 5. What to do next

**Needs an answer from the user**
1. Which detector was disconnected, and what did the H7-H9 connectors, the gas line and the HV cables of det1 look like?
2. Make v3_hvm the default? If yes: select it in the GUI, then replace the v1_hvm name in `docs/HOWTO_PEDESTAL_NOISE.md`
   (`--ext` lines) and `docs/HOWTO_PEDESTAL_NOISE_MANUAL.md` (`START=`).
3. Is the cable-unplugged noise scan still wanted? If yes: 4.5 mV/fC, HV off, once plugged and once unplugged, ~35 min each.

**Can be done without the stand**
4. P2_OUT: compare the det1 signal size in runs 466-494 with the 19-22 Nov weekend (small signals = gas or HV; normal signals
   with dead regions = connection), and map the silent muons in x-y.
5. P2_MID: look at gas flow and at det2's HV current against time over the 24 h.

**Needs hands or other people**
6. **Back up runs 466-494 first.** The Intenso disk is not seen by the box since the 14 Dec reboot: plug it in, then
   `sudo mount /mnt/p2backup`; the mirror job runs every 15 min. Check that the runs arrive.
7. EOS backup: the box gets "connection refused" to every CERN port tried (88, 22, 443, 1094). Needs CEA IT, then `kinit`.

**Small leftovers**
- The layout commit 03610a0 in `/local/p2/p2-setups` exists only on the box.
- The box has no route to GitHub: bring commits over with a git bundle.
- Optional: `sudo loginctl enable-linger ak271430`. The online QA watcher is not running, so the GUI shows "0 hits in the QA".

## 6. Where things are

On the box:

| What | Path |
|---|---|
| Raw runs | `/local/p2/data/cosmics_3det_202610/runs/run_466` ... `run_494` |
| v1/v3 test: log, run list (`runs.csv`), 200 V scan | `~/trim_work/out/v3test_20261214b/` |
| Low-gain scans | `~/trim_work/out/noise_lowgain_20261215/` |
| Analysis | `/local/p2/data/analysis_v3test_20261214/`: table in `analysis/v3_status.txt`, per run `analysis/muon_funnel_physical/runNNN.json` |
| Chip files v3, v3_hvm, gain 1.0 and 0.5 | `/local/p2/testbench/TestBenchCERN/config_ext/` |

In this repository, `vmm_monitor_tool/fastscan/`:
- `v3test_20261214b.sh`: the supervisor of the v1/v3 test (HV, LV, recovery, end sequence). A good template for long tests.
- `noise_lowgain_20261215.sh`: low-gain scans. `noise_lowgain_cont2_20261215.sh`: the below-baseline points.
- `lowgain_fit.py`: the rough sigma of section 4.
- `baseline_scan.py`: `--hv off` fixed (2362d1d); before, it insisted on 200 V.

These scripts have fixed dates and paths: read and edit before reusing.

Analysis memory: decoding a v1 piece needs ~7 GB, a v1 run ~8 GB in the muon step. Use `all_v1.sh` in the analysis folder
(4 at a time, 12 GB cap each); the old loop's 6 GB cap kills v1 runs. Restarting `loop_v3.sh` first needs its `STOP` file removed.
