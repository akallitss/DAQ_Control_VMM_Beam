# How to measure the pedestal and noise of the VMM channels on the cosmic bench

For colleagues who want to measure, on the lab cosmic stand at Saclay, the **pedestal** (baseline), the **noise (rms)**
and the **channel-to-channel spread** of every VMM channel, in different conditions: hardware stages (VMM only, with
cables, with the detector), HV off or on, other chip settings. No VMM experience needed. Written 8 Dec 2026
(contact: Alexandra Kallitsopoulou).

How it works in one sentence: the **DAQ GUI** (a web page) switches the power and the HV, and **one terminal
command** does the measurement (about 2 minutes) and prints the result. The command never touches HV or LV.
To learn what happens, read "What happens inside the command" below; to do every step by hand instead (longer, but
you see everything), follow `HOWTO_PEDESTAL_NOISE_MANUAL.md`.

**Golden rules**

- One person at a time on the bench, and no cosmic data taking going on.
- **HV is switched off before LV**, always. Never switch LV off while HV is on.
- Change **one thing** between two measurements, keep the same chip-settings file (`--ext`), and give every
  measurement its own `--name`.
- If something looks wrong: **HV Control -> ALL OFF**, wait until the six channels read below 5 V, then **Power -> off**.

## Part 0. Once, before the first time

In a terminal on the DAQ machine (`dedippcy245`), type:

```bash
id -nG
```

Both `basketp2` and `wireshark` must appear in the answer. If one is missing, ask the machine administrator to add
you; it works after you log out and in again.

## Part A. One measurement (the same for every scenario)

1. Open a web browser on the DAQ machine at **http://localhost:5002** (the DAQ GUI).
   (From your own PC on the CEA network instead: `ssh -L 15002:localhost:5002 dedippcy245.extra.cea.fr`, then open
   http://localhost:15002.)
2. In the GUI, check that **no run** is going on.
3. **Power** panel: press **on**, then **wait 5 minutes** (the electronics need that time to start). If the power was
   already on for more than 5 minutes, skip the waiting.
4. Open a terminal and copy-paste these two lines; replace `NAME` by your label for this measurement (letters,
   digits, `_`; a new one every time):

   ```bash
   cd /local/p2/DAQ_Control_VMM_Beam/vmm_monitor_tool
   python3 pedestal_measure.py --ext p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt --name NAME
   ```

   It takes about 2 minutes and ends with a table and the word `DONE`. While it runs it explains each step in plain
   words (STEP 1 to 4, see "What happens inside" below). **Keep the GUI open next to the terminal**: its **VMM Chip
   Config** panel shows each of the 6 configurations live ("Configuring...", then "chip configured ✓" with the file
   name, or "hybrid(s) NOT ready" if a warm reset failed).

   **Where the results are saved.** Without anything more, in your own home folder:
   `~/pedestal/<date>_<time>_NAME/` (only you see it). To save them somewhere else, add `--out-dir` and the
   folder at the end of the command. Recommended: the shared folder of the bench, so that everybody finds all the
   measurements in one place (big disk, 350 GB free, writable by the whole basketp2 group, not touched by the
   cosmic data taking or its automatic clean-up):

   ```bash
   python3 pedestal_measure.py --ext p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt --name NAME --out-dir /local/p2/data/pedestal_tests/NAME
   ```

   - The folder is created by the command; it must not exist yet (a new `NAME` every time avoids that).
   - Good habit: start NAME with the date and your initials, for example `20261209_ab_stage1_vmm_only`.
   - One measurement takes about 0.9 GB, almost all of it the raw data (`*.pcapng`). If you do not need the raw
     data, add `--delete-pcap` to the command: the results then take a few MB.
   - To copy results to your PC (from your PC, on the CEA network):
     `scp -r dedippcy245.extra.cea.fr:/local/p2/data/pedestal_tests/NAME .`

5. To see the result again later:

   ```bash
   cat ~/pedestal/*_NAME/summary.txt                      # if saved in your home folder
   cat /local/p2/data/pedestal_tests/NAME/summary.txt     # if saved in the shared folder
   ls /local/p2/data/pedestal_tests                       # all the measurements in the shared folder
   ```

   One line per chip: pedestal, spread between its 64 channels, noise; all in ADC counts. The same per channel is in
   `summary.csv` in the same folder (opens in Excel). **Ignore chip 6** (very noisy channels, see "What to expect").

6. Look at the pictures in the same folder (see "Reading the result"): `pedestal_channels.png` (one panel per
   chip), `pedestal_map.png` (all channels of all chips as colour maps) and `pedestal_diff.png` (your measurement
   minus the reference of 29 Nov). To open them on the DAQ PC screen: `xdg-open pedestal_channels.png`; from your
   PC, copy the folder with `scp -r` as in step 4.

## Part B. Hardware stages (VMM only, + cables, + detector)

Each stage is one measurement of Part A with its own name, for example:

| stage | `--name` |
|---|---|
| VMM only | `stage1_vmm_only` |
| VMM + cables | `stage2_cables` |
| VMM + cables + detector, HV off | `stage3_detector_hv0` |
| VMM + cables + detector, HV 200 V (Part C) | `stage4_detector_hv200` |

Between two stages:

1. HV must be off (GUI HV panel: all six channels below 5 V; see Part C to switch it off).
2. **Power** panel: press **off**.
3. Change the connections **on the detector side only**. Never unplug the cables between the hybrids and the FEC
   (the read-out card): a hybrid that is not connected to the FEC cannot be configured and the measurement stops.
4. **Power** panel: press **on**, wait 5 minutes, run Part A with the next name.

Which chips belong to which detector (to read the tables):

| chips (VMM) | hybrids | detector |
|---|---|---|
| 0-1 | 0 | trigger (scintillators), not measured |
| 2-7 | 1-3 | P2_IN |
| 8-13 | 4-6 | P2_OUT |
| 14-19 | 7-9 | P2_MID |

## Part C. HV on and off (GUI tab "HV Control")

This guide uses **200 V on all six channels** (mesh and drift): the detectors are biased but there is no
amplification, so no muon signals and no discharges disturb the measurement. Other voltages are outside this guide.

**Before switching HV on:** the gas must be flowing through the detectors, and the LV is on (Part A, step 3).

The HV password is in a file on the DAQ machine (readable only by the `basketp2` group; never copy it into a
document, an e-mail or git):

```bash
cat /local/p2/setup/hv_control_password.txt
```

**Switch on at 200 V**

1. GUI, tab **HV Control**. Type the password in the box at the top right, press **Unlock control**.
2. If a yellow message says a module "front panel is on LOCAL", that module (CAEN N1471) must be set to REMOTE on its
   front panel first.
3. For each of the six channels (P2_IN_Drift, P2_IN_Mesh, P2_OUT_Drift, P2_OUT_Mesh, P2_MID_Mesh, P2_MID_Drift):
   press **Edit**, put **200** in **Vset**, press **Apply changes**, confirm with **OK**.
4. For each of the six channels press **ON** and confirm. The voltage ramps up slowly (a few V per second).
5. Wait until all six show **Vmon** = 200 V (within a few V) and a current near 0 µA. Then run Part A with a name
   that says it, for example `--name stage4_detector_hv200`. The command records the HV it reads at the start and
   at the end.

   **Add the HV reference to the command**, so that your result is compared with the 29 Nov measurement at
   200 V and not with the HV-off one:

   ```bash
   python3 pedestal_measure.py --ext p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt --name NAME --out-dir /local/p2/data/pedestal_tests/NAME --ref /local/p2/data/pedestal_tests/reference_20261129/g45_hv200/summary.json
   ```

   Without `--ref`, the command compares with the HV-off reference: `pedestal_diff.png` then shows the noise
   increase that HV itself causes (3-30 %, most on chips 4, 5, 8, 9), not a problem. The 200 V reference exists
   only at gain 4.5.

**Switch off and put the settings back** (always, when you are done with HV)

1. **HV Control** tab: press **ALL OFF** and confirm. Wait until the six **Vmon** read below 5 V (about a minute).
2. Put back the normal setpoints, so the next cosmic data taking starts from the right values: for each channel
   **Edit -> Vset -> Apply changes**, with these values:

   | channel | Vset |
   |---|---|
   | P2_IN_Drift | 720 |
   | P2_IN_Mesh | 420 |
   | P2_OUT_Drift | 730 |
   | P2_OUT_Mesh | 430 |
   | P2_MID_Mesh | 430 |
   | P2_MID_Drift | 730 |

   (Changing Vset of a channel that is off does not switch it on.)
3. Press **Lock**.

## Part D. When you are done

1. HV off (Part C, "Switch off"), all six below 5 V.
2. **Power** panel: press **off**.
3. Leave the GUI open as it is; do not stop any program on the machine.

## What happens inside the command

You do not have to do any of this yourself; it is here so you know what the command does (and what you see in the
terminal and in the GUI). To do every step by hand instead, follow `HOWTO_PEDESTAL_NOISE_MANUAL.md`.

**STEP 1, checks.** No run and no recording going on; the GUI answers; the LV reads nominal (12 V, 3.3 V, 2.2 V).
It reads the six HV channels and writes them into `meta.json`, but never changes them.

**STEP 2, measurement files.** A VMM channel only sends data when its signal goes above the threshold. To see the
pedestal (the level with no signal) the command makes 6 copies of your start file (`--ext`) with three changes:

- the chip thresholds are raised by 40 DAC counts, so noise alone no longer fires the channels;
- **neighbour read-out** on: when a channel fires, its two neighbours are read too, below threshold;
- the **internal test pulser** on for one channel in three (0, 3, 6, ... then 1, 4, 7, ... then 2, 5, 8, ...: the
  3 "phases"), at 2 pulse heights. The neighbours of a pulsed channel are read at every pulse with no signal of
  their own: their amplitude is pedestal + noise.

The 6 files are put in `config_ext` (the GUI drop-down) only for the time of the measurement.

**STEP 3, six measurements.** For each file:

1. **Warm reset**: the FEC (the card that collects the data of the 10 hybrids) restarts the data link of every hybrid,
   without switching the power off. Each hybrid then reports its link status; 4 = ready. A configuration is only
   sent when all 10 are ready (the command retries up to 3 times, 20 s apart: right after power-on it can take a few
   minutes).
2. **Configure**: the base configuration plus the measurement file is sent to the FEC, the hybrids and every VMM
   register. A VMM forgets its configuration at every power-off, so this is always needed.

   Steps 1 and 2 are exactly what the GUI button **Configure chip** does; the command presses it for you, which is
   why you see it in the GUI panel.
3. **Acquisition on**: the FEC starts sending the hits of all chips to the PC over the network.
4. **Recording**: 2 s of network traffic are saved with `dumpcap` into a `.pcapng` file (about 150 MB).
5. **Acquisition off**.
6. **Analysis** of the recording: for every channel, the amplitudes read when it was a neighbour (a few thousand per
   channel).

If a recording comes back empty (it happens rarely: the read-out sends nothing), the command configures again and
repeats it once.

**STEP 4, cleaning up.** The 6 files are removed from `config_ext` (copies stay in your results folder), and the
command presses **Configure chip** again with the file that was selected in the GUI before you started, so the
thresholds and the pulser are back to normal for the next user or the next cosmic run. This also happens if you
stop the command with `Ctrl+C`.

**RESULT.** A little of each pulse leaks into the neighbours (crosstalk, proportional to the pulse height): with the
2 pulse heights the command draws a straight line and takes the value at zero pulse height = the **pedestal**. The
**noise** is the spread of the neighbour amplitudes around it.

## Reading the result (details)

Everything is in the results folder (`/local/p2/data/pedestal_tests/NAME/` with `--out-dir`, otherwise `~/pedestal/<date>_<time>_NAME/`):

| file | contents |
|---|---|
| `summary.txt` | one line per chip (the table below) |
| `summary.csv` | one line per channel: chip, hybrid, vmm, channel, pedestal, noise, ... (for Excel, ROOT, pandas) |
| `summary.json` | the same, plus the per-chip numbers and the outlier lists |
| `pedestal_channels.png` | one panel per chip: pedestal of each channel (dot) with its noise rms as bar, chip median dashed; red = outlier, x = stuck channel (always the same ADC value), triangle = off the drawn range; grey dots = the reference |
| `pedestal_map.png` | chip x channel colour maps: pedestal (top) and noise rms (bottom); values off the colour range are written in the cell |
| `pedestal_diff.png`, `.txt`, `.csv` | your measurement **minus the reference**, per channel (maps, ±3 ADC pedestal, ±1.5 ADC noise) and per chip (`.txt`). Made when a reference exists for the gain of your start file (see below) |
| `meta.json`, `log.txt` | who, when, start file, HV and LV readings, everything the command did |
| `*.pcapng`, `*.ped.json` | raw captures and per-capture analysis (keep them, or use `--delete-pcap` next time) |

The table:

```
chip hyb vmm  channels  pedestal   spread rms (robust)   noise rms median (min..max)   robust sigma   outliers
   2   1   0     64/64      38.4    6.38 ( 4.28)          ...
```

- **pedestal**: median over the 64 channels of the channel pedestals.
- **spread rms (robust)**: channel-to-channel spread of the pedestals (standard deviation; in brackets a version
  that ignores a few extreme channels).
- **noise rms**: per channel, the standard deviation of the ADC around its pedestal; median, minimum and maximum
  over the chip.
- **robust sigma**: the same noise from the median absolute deviation (in steps of 0.74 ADC because the ADC is an
  integer; the numbers of 29 Nov were quoted with it).
- **outliers**: channels whose pedestal is far from the others of the chip, or whose noise is more than twice the
  chip median.

All numbers are in **ADC counts** of the 10-bit amplitude (pdo). A rough conversion measured on two chips in
November is 0.8-0.9 mV per ADC count; it is not a calibration.

**The reference** is the measurement of 29 Nov 2026 in `/local/p2/data/pedestal_tests/reference_20261129/`
(read its `README.txt`): one folder per setting, `g3_hv0`, `g45_hv0`, `g6_hv0` (gain 3, 4.5, 6; HV off) and
`g45_hv200` (gain 4.5, all HV at 200 V), each with the same files and pictures as your own results. The command
compares your result with the folder of the gain written in your start file name, HV off (`--ref` to choose another,
for example `--ref /local/p2/data/pedestal_tests/reference_20261129/g45_hv200/summary.json` when you measured with
HV at 200 V; `--ref none` for no comparison).

**What to expect** (gain 4.5, 200 ns, HV off; measured on 29 Nov and again on 8 Dec 2026): pedestals 38-53 ADC per
chip, channel spread about 4-7 ADC, noise rms about 3-5 ADC. Repeating the measurement gives the same pedestals to
0.1-0.3 ADC (never more than 1 ADC) and the same noise, so `pedestal_diff.png` should be nearly white except chip 6.
The pedestal hardly changes with the gain; the noise grows with it (about 2-3 ADC at gain 3, 5-8 at gain 6). HV at
200 V leaves the pedestal alone and raises the noise by 3-30 % (most on chips 4, 5, 8, 9). Known odd channels:

- **Chip 6 (hybrid 3, VMM 0)**: about 11 very noisy channels (noise rms near 90 ADC instead of about 4). Its
  pedestals are not reproducible (they moved by up to 69 ADC between the two dates): do not use the pedestal numbers
  of chip 6. This is a property of the chip, not of the method.
- **Chip 16 (hybrid 8, VMM 0), channels 33 and 53**: always flagged as pedestal outliers (channel 33 has a very high
  baseline, ~670 ADC, known since November).
- **Stuck channels**: chip 2 channel 59 always gives ADC 0 and chip 10 channel 59 always ADC 16 (noise exactly 0);
  they show as x in `pedestal_channels.png`.

Anything else far from these values is worth reporting.

## Other chip settings (optional)

All measurements above use the normal setting (gain 4.5 mV/fC, peaking time 200 ns). To measure another setting,
run Part A with another `--ext` file and a new `--name`. Files tested with this method:

| setting | `--ext` file |
|---|---|
| gain 4.5 mV/fC, 200 ns (normal) | `p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt` |
| gain 3 mV/fC, 200 ns | `p2b-config-cern-ext_gain3.0_peaktime200_opt_cosmic_gscan_hvon10_hvm.txt` |
| gain 6 mV/fC, 200 ns | `p2b-config-cern-ext_gain6.0_peaktime200_opt_cosmic_gscan_hvon10_hvm.txt` |

All files: `ls /local/p2/testbench/TestBenchCERN/config_ext`. What a file sets, chip by chip:
`python3 /local/p2/DAQ_Control_VMM_Beam/vmm_monitor_tool/vmm_trim.py summary /local/p2/testbench/TestBenchCERN/config_ext/FILE`.
A dry run (checks and files only, nothing sent to the chips, 10 s): add `--dry-run` to the command of Part A.

## Options of `pedestal_measure.py`

| option | default | meaning |
|---|---|---|
| `--ext FILE` | (required) | start file (scenario), a name from config_ext |
| `--name LABEL` | (required) | your label for the scenario, letters/digits/`_`/`-` |
| `--chips 2-19` | 2-19 | VMMs to measure. 2-19 = the detector hybrids; 0-1 = the trigger hybrid H0 |
| `--amps 80,160` | 80,160 | test-pulse amplitudes. Two or more are needed to remove the crosstalk (see below) |
| `--seconds 2` | 2 | capture time per file (2 s gives a few thousand read-outs per channel) |
| `--sdt-up 40` | 40 | how much the chip thresholds are raised during the measurement (DAC counts) |
| `--out-dir DIR` | `~/pedestal/<date>_<time>_<name>` | where the results go; shared folder of the bench: `/local/p2/data/pedestal_tests/<name>` |
| `--ref FILE` | auto | summary.json to compare with; `auto` = the 29 Nov reference of your gain, HV off; `none` = no comparison |
| `--delete-pcap` | off | delete the raw captures once analysed (saves about 0.9 GB per scenario) |
| `--no-restore` | off | do not configure the chips back at the end |
| `--dry-run` | off | checks and files only |

## How the method works (for the curious)

The VMM measures the amplitude of a signal only when the channel goes above its threshold. To see the pedestal
(the amplitude with no signal), we use two features of the chip:

1. **Neighbour read-out** (`sng 1`): when a channel fires, its two neighbours are read out too, even below
   threshold.
2. The **internal test pulser** (`st 1`) injects a pulse into every third channel, at a fixed rate.

So the neighbours of a pulsed channel are read out at the pulse time without any signal of their own: their ADC
value is pedestal + noise. The thresholds are raised by 40 DAC counts so that noise does not fire channels by itself.
Three phases (pulsed channels 0,3,6... then 1,4,7... then 2,5,8...) make every channel a neighbour at least once.
A small part of the pulse leaks into the neighbours (crosstalk, a few ADC counts), proportional to the pulse
height: with two pulse heights (80 and 160) the command draws a straight line and takes the value at zero pulse
height = the pedestal. Method by I. Mandjavidze ("On software utilities for P2/Basket health evaluation",
3 Aug 2026), used on this stand on 16 and 29 Nov 2026; the summary of this command reproduces the 29 Nov
reference analysis to 0.005 ADC.

## Another measurement: the analog baseline in mV (about 9 minutes, LV on)

The chip can also send the analog level of each channel (baseline, and the threshold above it) to the ADC of the
hybrid, through its "monitor" output. This gives the baseline in mV, not in ADC counts of the amplitude:

```bash
cd /local/p2/DAQ_Control_VMM_Beam/vmm_monitor_tool
python3 vmm_monitor_scan.py map --unmask \
    --ext /local/p2/testbench/TestBenchCERN/config_ext/p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt \
    --bin /local/home/ak271430/vmm_monitor_build/vmm_monitor --out ~/pedestal/map_g45.json
python3 vmm_monitor_scan.py report ~/pedestal/map_g45.json
```

It configures the chips again through the GUI at the end. It does not give the noise.

## If something goes wrong

| message | what to do |
|---|---|
| `a DAQ run or a capture is going on` | someone is taking data: wait until it is finished |
| `the DAQ GUI does not answer` | the DAQ programs are not running on the machine: they must be started by the person in charge of the DAQ; do not start them yourself |
| `LV is not on` | GUI Power **on**, wait 5 minutes, try again |
| `Configure chip failed 3 times` | LV was switched on less than 5 minutes ago, or a hybrid is not ready: wait, try again. If it keeps failing: LV off, wait 30 s, LV on, wait 5 minutes |
| `EMPTY capture` (once) | the read-out sent nothing; the command reconfigures and repeats by itself. Nothing to do |
| `capture still empty after a new configuration` | Power off, wait 30 s, Power on, wait 5 minutes, run again. Please note the date and time: we collect these cases |
| `already in config_ext` | an earlier measurement with the same `--name` was stopped hard: use another `--name` |
| `dumpcap: ... permission denied` | you are not in the `wireshark` group (see Part 0) |
| `has no sdt line` | the start file does not set the thresholds: take one of the files listed under "Other chip settings" |
| HV Control: `refused` / a channel does not switch on | wrong password, Vset above the limit (mesh 500 V, drift 1000 V), or the module is on LOCAL: see Part C |

## Words

- **VMM**: the front-end chip, 64 channels. 20 VMMs on 10 hybrids, numbered 0-19 (VMM = 2 x hybrid + 0 or 1).
- **Hybrid**: the small board carrying 2 VMMs. Hybrid 0 (VMMs 0-1) = trigger (scintillators); hybrids 1-9 read the
  three detectors.
- **FEC**: the front-end card collecting the hybrids and sending the data on the network.
- **Pedestal / baseline**: the output level of a channel with no signal.
- **Noise rms**: the spread of that level from one read-out to the next.
- **ADC counts (pdo)**: the 10-bit amplitude value the VMM sends for each hit.
- **Exception file (ext file)**: text file with the chip settings that differ from the base configuration.
- **sdt**: the threshold DAC of a chip (one per chip; per-channel trims fine-tune it).
- **Configure chip**: GUI button = warm reset of the hybrids, then send the selected exception file to the chips.
- **LV / HV**: low voltage (powers the electronics) / high voltage (biases the detectors).
