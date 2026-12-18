# How our calibration code uses p2basket-sc (`vmm_monitor` and the tools around it)

Written 18 Dec 2026 for the p2basket-sc developer. This explains how our wrapper
reads per-channel baselines and thresholds from the VMM3a chips through your library,
and how we write the new per-channel trims. It also lists what we found in the library on the way.

Everything here is **outside** your installation. We only *link* to `/local/p2/deploy`
and call its classes. We never changed or rebuilt anything of yours.

## 1. The files

| File | Language | What it does |
|---|---|---|
| `vmm_monitor.cpp` | C++23 | The wrapper itself (186 lines). It loads the base YAML, applies exception files, and runs the `sc::cmd::Measure*` commands that are compiled into `libp2b-sc.so` but have no CLI name. Output: one JSON line per measurement. |
| `build.sh` | bash | Builds it against `/local/p2/deploy` (or `$P2B_DEPLOY`) and writes the library version into `BUILT_AGAINST`. |
| `vmm_monitor_scan.py` | Python 3 (stdlib only) | Runs `vmm_monitor` to make a baseline+threshold map of all 20 chips x 64 channels, the trim curve (threshold vs `sd`), the sdt DAC calibration, and computes equalising trims. |
| `vmm_trim.py` | Python 3 (stdlib only) | Reads and writes the trim lines (`sd`) of exception files. It never talks to hardware. |
| `vmm_only_config.py` | p2basket-python | A copy of TestBenchCERN `p2basket_sc_config.py` that writes only the VMM registers: no FEC or hybrid registers, no warm reset. We used it for fast threshold scans (3.8 s instead of 12 s). |
| `tests/test_vmm_trim.py` | pytest | Unit tests of the trim file tool. |

Version used in production: **`2026-11-10T132520Z-ed5edae-main`** (`install_2026-11-12T08h46m27sZ`).

## 2. How `vmm_monitor` calls your library

This is the whole call path, in the order of `main()` in `vmm_monitor.cpp`:

```cpp
#include "run/P2bScCli.h"
#include "sc/cmd/MeasureVmmI2C.h"

run::P2bScCli::configLogger("ConsolePrompt");
run::P2bScCli cli;
cli.dryRun(dryRun); cli.logDatagrams(log); cli.pingTest(ping);

// 1. register model = base YAML, exactly as `p2basket-sc config-file`
cli.cmdExec(cli.configQuery("config-file"), base);
auto& backend = cli.scBackend();

// 2. exception files on top, same positional grammar as p2basket_sc_config.py:
//    Sys s Bec f Hyb h Vmm v Reg <alias> Field <name> <value>
backend.subsys(s).fec(f).hybrid(h).vmm(v).reg(alias).field(name).setValue(value);
//    then we read the value back: if getValue() != value the file is rejected
//    (setValue(32) on the 5-bit `sd` is silently accepted and wraps to 0)

// 3. connect, and for every active FEC run the measurement commands
auto& connector = cli.scConnector(log, ping, false);
for (auto& [subId, fecs] : connector.activeSubsMap())
  for (auto& [fecId, active] : fecs) {
    auto& subHub = *active.first;
    auto& fecConnect = const_cast<hw::Fec::Connect&>(active.second);
    sc::cmd::MeasureVmmChannel cmd(fecConnect, subHub, channel);   // or another Measure* class
    cmd.logDatagram(log);
    sc::cmd::Command::ExecResults res = cmd.run(dryRun);           // map: alias -> 32-bit value
  }
```

Measurements available with `--measure`:

| `--measure` | Class | Per channel? |
|---|---|---|
| `chan` | `MeasureVmmChannel(fec, hub, ch)` | yes |
| `chthr` | `MeasureChannelThreshold(fec, hub, ch)` | yes (returns 0: see section 4) |
| `thrdac` | `MeasureThresholdDac` | no |
| `pulser` | `MeasurePulserDac` | no |
| `bandgap` | `MeasureBandgapReference` | no |
| `temp` | `MeasureTemperature` | no |
| `adc` | `ReadVmmAdc(fec, hub, adcChannel)` | no (raw ADC channel, default 2) |

One output line looks like this. Every key is one VMM; the value is given both as the raw 32-bit word and as signed:

```json
{"what":"chan","channel":5,"sub":0,"fec":0,"tag":"","results":{"...hybrid[3].vmm[1].<qty>":[162,162], ...}}
```

## 3. How we get baseline and threshold of every channel

`MeasureVmmChannel` reads whatever the channel's monitor bit `smx` selects. So we
run it twice, with an extra exception file (an "overlay") written for each pass:

1. **Baseline**: overlay sets `smx 0` on all 64 channels of all 20 chips, then `--measure chan --channels 0-63`.
2. **Threshold** (with the trim applied): overlay sets `smx 1` everywhere, same command.
3. Distance above baseline = threshold − baseline, per channel, in mV.

Order of the ext files on the command line: base YAML, then the run's exception file (the
one with the real thresholds and trims), then the overlay. Later lines win.

Speed: about 4 s per channel for all 20 chips in parallel, so a full 64-channel map
(baseline + threshold) takes about 9 minutes. A masked channel (`sm 1`) shows no
baseline (reads ~45 mV), so for maps we also set `sm 0` in the overlay (`--unmask`).

The same mechanism gives:
- **Trim curve**: threshold at `sd` = 0..31. Result: 0.97–1.25 mV per trim step, linear, ~33 mV full range.
- **sdt calibration**: `thrdac` at several sdt values (sdt = 64 × `bank1spi2.sdt` + `bank1spi1.sdt`): 0.73–0.81 mV per count.

**Writing the new trims** is not done by `vmm_monitor`. `vmm_trim.py` writes ordinary
exception-file lines, for example

```
Sys 0 Bec 0 Hyb 3 Vmm 1 Reg channel[05] Field sd 18   # effective trim 9
```

and these are applied with the normal GUI "Configure chip" (TestBenchCERN
`p2basket_sc_config.py`, through your Python binding), like any other setting.

## 4. What we found in the library

1. **`MeasureChannelThreshold` returns 0** on every chip, in the 11-12 build and in the 12-08 build
   (`read-channel-threshold`). We use `MeasureVmmChannel` twice instead (section 3).
2. **`MeasureVmmChannel` works.** In the 12-08 build your new `read-vmm-channel` gave the same values as
   our `vmm_monitor` within 1 mV on all 20 chips (channel 0, 8 Dec). Same for `read-threshold-dac`.
3. **Bit order of `sd`.** In the 11-05/11-12 builds the value written to `sd` reaches the chip with its
   5 bits reversed: writing 1 acts like trim 16. We measured this with the trim curve, so our files contain
   `bit_reverse_5(trim)` (`vmm_trim.py`, `SD_BIT_REVERSED = True`). The 12-08 build reverses `sd` itself
   (872/872 differing words in a dry run). Each way is fine on its own, but our files and the library must
   agree. Confirmed on chips: new build + real trim = old build + reversed file (±1 mV).
4. **A measurement rewrites all VMM registers**, because it has to select the monitor source. After a
   measurement the chips hold base + ext + the overlay, so we always run a normal "Configure chip" afterwards
   before taking data. `config-vmm-regs` sends all 70 words of a VMM in one frame, so there is no
   single-channel write.
5. **`setValue` does not range-check**: `sd` = 32 is accepted and becomes 0. We check it ourselves.
6. **The VMM configuration is write-only.** We cannot read back what is in the chip. `to-yaml-file` hangs
   when called from Python.
7. **12-08 build**: the `read-*` commands take no channel or source argument and read channel 0 only.
   The Python binding API also changed (`field.set_value(reg, v)`, `field.value(reg)`,
   `qualified_alias(int)`), so the current TestBenchCERN `p2basket_sc_config.py` stops with a TypeError on
   the first ext line. Because of this we went back to the 11-12 build on 8 Dec. The 12-08 install is
   still on disk, untouched.
8. **VMM-only writes** (`config-vmm-regs` without warm reset or FEC/hybrid writes): in the fast scans,
   6 of ~116 captures were empty (0 packets), always the first capture after such a write. A full
   configure with warm reset always brought it back. Which step fixes it is not tested yet.

## 5. What would help us (wish list)

- A channel argument for `read-vmm-channel` (and the other per-channel reads), or better one command
  that reads all 64 channels of all chips, with a choice of source (baseline / threshold).
- A fix for `MeasureChannelThreshold`, or a note saying it should not be used.
- The `sd` bit order written down in the release notes, since files made for one build give wrong trims
  on the other.
- A range check in `setValue` (error instead of wrap-around).
- If possible, a stable or versioned Python binding API, so the group's scripts do not break with a new
  install.

## 6. Build and run

On the DAQ machine (needs g++ 13, boost, yaml-cpp; all present on dedippcy245):

```bash
./build.sh ~/vmm_monitor_build                 # makes vmm_monitor + BUILT_AGAINST
B=/local/p2/testbench/TestBenchCERN
# baseline of channels 0-63, all chips (smx 0 overlay file made by vmm_monitor_scan.py, or by hand)
~/vmm_monitor_build/vmm_monitor --base $B/config_base/p2b-config-cern-base.yaml \
    --ext $B/config_ext/<run file>.txt --ext overlay_smx0.txt \
    --measure chan --channels 0-63 --out baseline.jsonl
# only show the datagrams, send nothing
~/vmm_monitor_build/vmm_monitor --base ... --measure thrdac --dry-run --log-datagrams
```

The whole map in one command: `python3 vmm_monitor_scan.py map --unmask --ext <run file> --out map.json`.
It refuses to start while a capture (dumpcap/tcpdump) is running, and asks the DAQ GUI to
"Configure chip" again at the end.

Rebuild after every new install in `/local/p2/deploy`: the library has no stable ABI.
