# Plan: the threshold calibration as its own package, `p2-vmm-threshold-calibration`

State: **1 Dec 2026, planned, nothing ported yet.** Asked by the user on 1 Dec 2026, to be worked on later.

## 1. Goal

The per-channel threshold calibration we built and used on the lab stand in Nov 2026 (global threshold `sdt` per chip +
per-channel trim `sd`) should become one method that can be run directly with one command, instead of a chain of
scripts with dated file names. It becomes its own package, next to the other P2 readout packages:

| package | repo | role |
|---|---|---|
| p2-decode | github.com/akallitss/p2-decode | raw SRS/VMM data → hits |
| p2-mapping | github.com/akallitss/p2-mapping | setup files, (fec, vmm, ch) → detector/pad |
| p2-monitor | github.com/akallitss/p2-monitor | counts, rates, QA plots |
| **p2-vmm-threshold-calibration** (new) | github.com/akallitss/p2-vmm-threshold-calibration | measure baselines and noise rates, write calibrated ext files |

## 2. What the method is today (code on `main`, `vmm_monitor_tool/`)

| step | today | what it does | time |
|---|---|---|---|
| 1 | `vmm_monitor_scan.py map` + `vmm_monitor` (C++) | baseline and threshold of every channel (monitor output + hybrid ADC) | ~9 min |
| 2 | `vmm_monitor_scan.py equalize` / `refine` (+ `vmm_trim.py`) | every channel at X0 mV above its own baseline, with trims | ~10–20 min |
| 3 | `fastscan/baseline_scan.py` (+ `fast_ratescan.py` helpers, `noise_probe.py`, `vmm_only_config.py`) | noise rate vs X: VMM-only writes, dumpcap captures, hot-channel masks, stall recovery, HV off or on | ~30–40 min |
| 4 | `fastscan/bscan_analyze.py` + `bscan_target.py` | per channel the threshold where its rate is R Hz (+ margin, floor 6 mV, burst masks) → ext file | seconds |
| 5 | `fastscan/cosmics_prep.py` | 60 s rate check (≤ 70 MB/min), extra masks → `_hvm` file | ~2 min per file |
| opt. | `rate_tune.py` | closed loop on the measured rate | ~5 min per pass |

Glued today by one-off scripts (`fastscan/gain_chain_20261118.sh`, `weekend_*`, `day_ladder_*`). About 1–1.5 h per
gain setting and HV condition. Results and history: `docs/PER_CHANNEL_THRESHOLDS.md`,
`docs/HANDOFF_FAST_RATESCAN.md` §9–12, `docs/HANDOFF_WEEKEND_RUNS_20261119.md` §3.

## 3. Requirements from the user (1 Dec 2026)

1. **The baseline read-back stays a separate, replaceable function.** `vmm_monitor` is our C++ wrapper around
   `MeasureVmmChannel`, which exists in `libp2b-sc` but has no command name (smx 0 = baseline, smx 1 = trimmed
   threshold). Later it will be replaced by a direct p2basket-sc command. So the calibration talks to one small
   interface only:

   ```
   read_levels(chips, channels, config) -> {chip: {ch: {baseline_mV, threshold_mV}}}
   ```

   - backend today: `VmmMonitorReader` (subprocess to the C++ binary, as `vmm_monitor_scan.py` does);
   - backend later: a p2basket-sc command, chosen by one setting; nothing else changes;
   - `check` compares the binary's `BUILT_AGAINST` with `p2basket-sc --version` and refuses on a mismatch
     (the library has no stable ABI: rebuild after every new `/local/p2/deploy/install_*`).
2. **Compatible with p2-decode / p2-mapping / p2-monitor**, same conventions:
   - dist name `p2-vmm-threshold-calibration`, import `p2_vmm_threshold_calibration`, `src/` layout,
     `pyproject.toml` with the version from `__version__`, git tags `vX.Y.Z`, CLI entry e.g. `p2-vmm-thrcal`;
   - deployed like the others: one more line in `p2_readout_versions.txt`, installed by
     `bash_scripts/p2_readout.sh deploy`;
   - uses **p2-decode** to count hits per channel at each scan point (today already, via
     `quick_scripts/adaptive_thr_scan.py _count`);
   - uses **p2-mapping** for chip → detector (HV-on scans, layout recorded with each calibration) instead of
     hard-coded chip lists (2–7 / 8–13 / 14–19, already stale after the 24 Nov swap);
   - may use **p2-monitor**'s per-chip counts instead of its own counting (optional).

## 4. Package layout (proposal)

```
p2-vmm-threshold-calibration/
  src/p2_vmm_threshold_calibration/
    extfile.py      ext-file read/write, trims (bit-reversed sd), masks, sdt   <- vmm_trim.py
    curves.py       rate-vs-threshold curves, Gaussian core fit, crossings     <- noise_ratefit.py, bscan_analyze.py
    equalize.py     equalise / refine to X0 above baseline                      <- vmm_monitor_scan.py
    target.py       per-channel threshold at rate R, margin, floor, bursts      <- bscan_target.py, vmm_monitor_scan.target
    readers/        baseline readers: vmm_monitor.py (today), p2basket_sc.py (later)
    hardware.py     chip write (full apply via GUI or script / VMM-only), capture (dumpcap + acq-on/off), links, HV check
    scan.py         the threshold-above-baseline sweep (resume, STOP flag, stall recovery, masks)  <- baseline_scan.py
    recipe.py       one recipe file per calibration (gain, start file, X0, points, R list, margin, HV mode, restore)
    store.py        calibration folder + manifest.json (inputs, git hash, deploy install, HV state, layout)
    cli.py          p2-vmm-thrcal check | map | equalize | scan | target | ratecheck | restore | all
  native/vmm_monitor/   vmm_monitor.cpp + build.sh (or kept in DAQ_Control_VMM_Beam; to decide)
  tests/
```

- Logic modules (extfile, curves, equalize, target) need no hardware: testable anywhere, also on lxplus.
- Site paths (testbench, config_ext, network interface, deploy, GUI URL, binary) come from ONE site settings file,
  not constants copied between scripts (today the binary path differs between files, see §6).
- **HV:** the package only checks the HV state and refuses if it is not what the recipe says. Ramping stays with
  `vmm_monitor_tool/hv_lab.py` / the DAQ. (Rule: never take data without checking HV.)
- **Chip key:** use `(fec, hybrid, vmm, ch)` from the start. Today the calibration uses chip = 2·hybrid + vmm (one
  FEC) and p2-monitor uses fec·32 + vmm; the experiment has 180 hybrids and 12+ FECs.
- Stays outside the package (called as subprocesses with paths from the site settings): `vmm_only_config.py`
  (copy of the P2 group's `p2basket_sc_config.py`, runs under `p2basket-python`), the TestBenchCERN ext-file folder,
  dumpcap.

## 5. Things to generalise while porting

- `baseline_scan.py`: `--map-start` default = 16 Nov map; `START`, `RESTORE`, `PFX` fixed to the gain-4.5 Km18
  files; `DEFAULT_POINTS` fixed → all from the recipe.
- `bscan_target.py`: `--scan2/--chips2/--index2` = one-off P2_OUT patch of 17 Nov → drop; `SDTCAL`/`TRIMCURVE`
  in `~/trim_work/out/` → a `calib` step that measures them and stores them dated, latest picked automatically.
- `fast_ratescan.py` is used as a library (`vmm_write`, `links`, `probe`, `decide`, `point_file`) → `hardware.py`
  / `scan.py`.
- Burst-channel list hard-coded from 17 Nov (`2:33,3:14,4:46,8:26,10:22,10:45,13:25,17:32`) → measured by the scan
  (> 10 kHz) or a maintained file.
- Safety gaps: no tool takes `session_lock`; the apply has no retry for "warm reset before apply failed (hybrid
  not ready)", seen for 1–5 min after LV-on on 29 Nov (retry up to 3 times, 20 s apart).
- Each ext file written gets a header saying how it was made (calibration folder, recipe, date).

## 6. State on the new DAQ box dedippcy245 (1 Dec 2026)

- **Built:** `~/vmm_monitor_build/vmm_monitor`, from `/local/p2/DAQ_Control_VMM_Beam/vmm_monitor_tool/build.sh`,
  against p2basket-sc `2026-11-10T132520Z-ed5edae-main` (`install_2026-11-12T08h46m27sZ`); libraries resolve.
  Dry run (`--dry-run`, base + `…_trimmed_Km18_v1_hvm.txt`, channel 5): 1386 settings parsed, session lock taken
  and released, nothing sent.
- **Path bug (not fixed):** `fastscan/fast_ratescan.py` `MONITOR_BIN = ~/trim_work/build/vmm_monitor` (old box) →
  `baseline_scan.py` maps fail on the new box. `vmm_monitor_scan.py` uses `~/vmm_monitor_build` (exists).
  One-line fix if the old scripts are needed before the package exists.
- **Missing:** `~/trim_work/out/sdtcal.json`, `~/trim_work/out/trimcurve_ch5_40.json` → re-measure
  (`vmm_monitor_scan.py sdtcal` / `trimcurve`, minutes) or fetch from the 23 Nov EOS machine backup.
- **Parallel work on 1 Dec (another session, commits b253741..e93b010):** `fast_ratescan.py` got `--hv` (calibration
  with the detectors biased, default 200 V on all six channels, ramped via hv_lab, checked at every point, `--hv 0` =
  HV-off scan) and `fastscan/compare_fits.py` (fit-vs-fit comparison per chip, layout before/after 24 Nov). The port
  must include these; `MONITOR_BIN` there is still the old `~/trim_work/build` path.
- Chip ↔ detector since 24 Nov: VMM 2–7 = P2_IN, 8–13 = P2_OUT, 14–19 = P2_MID. HV-on calibrations made before
  that do not carry over.

## 7. Steps

0. ~~Build `vmm_monitor` on dedippcy245, dry run~~ (done 1 Dec).
1. Create the repo, port the logic modules with their tests (the 7 test files of `vmm_monitor_tool/tests`).
2. **Offline validation, no hardware:** regenerate existing ext files from stored scan outputs (e.g. the 18 Nov
   gain-6 HV-on scan → `…_gain6.0_…_gscan_hvon10.txt`; scan data in `~/trim_work/out/` of the old box / EOS backup)
   and diff them against the originals (same approach as the p2-decode port: identical before switching).
3. Hardware adapters, runner, recipes (gains 3 / 4.5 / 6 / 9 from the chain scripts), `--dry-run`.
4. Deploy on the box (`p2_readout_versions.txt` + `p2_readout.sh deploy`), `p2-vmm-thrcal check`, dry run.
5. One attended HV-off calibration at gain 4.5 (~1.5 h); pass = per-channel thresholds within ~1 mV of the
   existing file (the monitor's 1 mV step).
6. HV-on calibration, only with the user's go.
7. DAQ_Control_VMM_Beam: GUI tab "Calibrate thresholds" (optional); the old `vmm_monitor_tool` scripts removed once
   the package is validated (as with the old processor engine).

## 8. Open decisions (user)

1. Scope: only the rate-scan chain (steps 1–5 of §2), or also `rate_tune` and the internal-pulser pedestal method
   (`pulser_*.py`, on the back burner since 16 Nov)?
2. Repo public on GitHub like the other three?
3. Command line first, GUI tab later?
4. Where `vmm_monitor.cpp` lives: in the new package (`native/`) or stays in DAQ_Control_VMM_Beam.
