# Handoff: recalibration of the VMM stand with det4 at P2_IN (written 17 Dec 2026, 15:15)

For the next session on the Saclay VMM cosmic stand. Read this first, then `HANDOFF_V3_TRIMS_LOWGAIN_20261216.md`.

## 1. Short version

- det4 replaced det3 at P2_IN on 15 Dec. It holds 430 V mesh / 730 V drift with no trip, mesh current 0.000 uA.
- An unattended chain is running on the DAQ box since 17 Dec 12:24. It makes a new trim file (v4) and takes muon runs
  (run_495 and later) until **18 Dec 08:00**, then switches HV off, then LV off.
- When this was written the 200 V scan was going on. Everything after it (v4, noise check, runs) has to be checked.

## 2. Check first

On the box (`ssh vmm-DAQ-daplxa`), folder `~/trim_work/out/det4_20261217/`:

| File | Meaning |
|---|---|
| `supervisor.log` | all steps; a normal end is the line `ENDDONE` |
| `HEARTBEAT` | time and name of the current step |
| `ALERT*` | written only if something went wrong (`ALERT_END`: HV not off, LV left on - look at once) |
| `runs.csv` | the muon runs with times |
| `newtrim/ref_retrim.out` | the v4 trims per chip |
| `ped_det4_g45_hv0/`, `ped_det4_g45_hv200/` | pedestal results and comparison with 29 Nov |

To stop early: `touch ~/trim_work/out/det4_20261217/STOP`. The current run finishes, then HV off, then LV off.

## 3. Setup

| Position | Detector | Hybrids | VMM | Mesh / drift |
|---|---|---|---|---|
| P2_IN | det4 (connectors c3, c4, c5 only) | H1-H3 | 2-7 | 430 / 730 V |
| P2_MID | det2 | H4-H6 | 8-13 | 430 / 730 V |
| P2_OUT | det1 | H7-H9 | 14-19 | 430 / 730 V |

- Checked by the user on 17 Dec: cards and HV connections on all detectors, gas flowing through all three. The cards of det1
  and det2 were touched during this check.
- det4 connectors c2 and c7 drew high current on the DREAM bench: leave them unplugged.
- The layout file on the box has a new entry valid from 15 Dec 15:00 (commit 2f92dbb, exists only on the box).
- `hv_lab.py` still has 420/720 V built in for P2_IN. With det4, set this before every `hv_lab.py` command:
  `export HV_LAB_TARGETS='{"P2_IN_Mesh": 430, "P2_IN_Drift": 730}'`

## 4. Results so far

- **Pedestals, HV off and 200 V:** chip medians within 0.5 ADC (HV off) and 1.0 ADC (200 V) of the 29 Nov reference, except
  chip 6.
- **Noise at 200 V against 29 Nov:** chip 3 +27 %, chip 14 +24 %, chip 2 +17 %; chip 4 -26 %, chips 5 and 18 -19 %. On chips
  2-19 the detector differs from 29 Nov (det3 / det1 / det5 then), so this is not a like-for-like comparison.
- **Chip 6 (H3, connector c5)** is as noisy as with det3 (~94-101 ADC against 3-6 on the others), so the chip or hybrid is the
  more likely cause, not the detector.

## 5. What to do next

1. Confirm the normal end (section 2), and that HV and LV are off.
2. Compare v4 with v3 per chip (`newtrim/ref_retrim.out`, 60 s check in `supervisor.log`).
3. Run the muon analysis on the new runs. It is **not** started automatically. Last one: `/local/p2/data/analysis_v3test_20261214/`.
   To answer: how many muons leave no hit in det4 (det3: 10.4 %); is det1 still at ~45 % after its cards were checked; does det2
   still get worse with time (~12 to ~20 % in 24 h).
4. Back up: the backup disk was not connected on 17 Dec 12:22, so runs 466 and later may exist only on the box.
   Plug it in, then `sudo mount /mnt/p2backup`.
5. User decision still open: which trim file becomes the default in the GUI (still v1_hvm).
