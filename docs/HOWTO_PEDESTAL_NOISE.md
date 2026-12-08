# How to measure the pedestal and noise of the VMM channels on the cosmic bench

For colleagues who want to measure, on the lab cosmic stand at Saclay, the **pedestal** (baseline), the **noise (rms)**
and the **channel-to-channel spread** of every VMM channel, in different conditions ("scenarios": gain, peaking time,
thresholds, HV off or on...). Written 8 Dec 2026. Questions: Alexandra Kallitsopoulou.

## In short

- Use **the GUI** for everything you can see and switch: LV power, HV, which chip configuration is loaded, whether
  a run is going on.
- Use **one terminal command** for the measurement itself: `pedestal_measure.py`. The GUI has no pedestal function,
  and a GUI "run" would create a run number, start the processing chain and not give you pedestals.
- One scenario = one command = about 4 minutes. The command never switches HV or LV: you set them in the GUI before.

## Before you start (once)

1. **Your account** must be in two groups on the machine `dedippcy245`: `basketp2` (to read and write the
   configuration files) and `wireshark` (to record the data from the network card). Check with:

   ```bash
   id -nG
   ```

   Both words must appear. If one is missing, ask the machine administrator to add you (it takes effect at your
   next login).
2. **Tell the stand responsible** when you want to use the bench: only one person can use it at a time, and the
   cosmic data taking must be stopped.

## Step by step

### 1. Open a terminal and the GUI on the DAQ machine

- At the machine: open a terminal, and in a web browser open `http://localhost:5002` (the DAQ GUI).
- From your own PC on the CEA network (Kerberos login):

  ```bash
  ssh -L 15002:localhost:5002 dedippcy245.extra.cea.fr
  ```

  then open `http://localhost:15002` in your browser. (From outside CEA, go through the gateway:
  `ssh -J daplxa.extra.cea.fr -L 15002:localhost:5002 dedippcy245.extra.cea.fr`.)

If the GUI page does not open, the DAQ services are not running: do not start them yourself, ask the stand
responsible.

### 2. Check that nobody is taking data

In the GUI, the run status must say that no run is going on. In the terminal:

```bash
pgrep -a dumpcap || echo "no capture running"
```

must print `no capture running`.

### 3. Switch the low voltage (LV) on, in the GUI

GUI, **Power** panel, press **on**. Then **wait 5 minutes**: the front-end card (FEC) needs time to boot, and the
first chip configurations fail before that. Press **measure**: you should read about 12.0 V on the ALINX, 3.3 V and
2.2 V on the hybrids (2.2 V draws about 12-13 A before the chips are configured).

### 4. Set the high voltage (HV) for your scenario, in the GUI

- **HV off** (simplest, no gas needed): check in the GUI HV panel that all six channels are off and read below 5 V.
- **HV on**: only with gas flowing and with the agreement of the stand responsible. Use the GUI HV control (limits:
  drift at most 1000 V, mesh at most 500 V). Example used on 29 Nov: all six channels (mesh and drift) at 200 V =
  detectors biased, no gas gain, no muon signals.

The measurement command reads the HV at the start and at the end and writes it into the results, but never changes
it.

### 5. Choose the start file of your scenario

The chip settings come from an **exception file** in
`/local/p2/testbench/TestBenchCERN/config_ext/` (the same list as the GUI drop-down). Its name tells the gain (mV/fC)
and the peaking time (ns). List them:

```bash
ls /local/p2/testbench/TestBenchCERN/config_ext | grep gain4.5
```

See what a file sets, chip by chip (threshold `sdt`, gain code, peaking-time code, masked channels, trims):

```bash
python3 /local/p2/DAQ_Control_VMM_Beam/vmm_monitor_tool/vmm_trim.py summary \
    /local/p2/testbench/TestBenchCERN/config_ext/p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt
```

Files used on 29 Nov (known to work with this method):

| scenario | start file |
|---|---|
| gain 4.5 mV/fC, 200 ns (the cosmic data-taking setting) | `p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt` |
| gain 3 mV/fC, 200 ns | `p2b-config-cern-ext_gain3.0_peaktime200_opt_cosmic_gscan_hvon10_hvm.txt` |
| gain 6 mV/fC, 200 ns | `p2b-config-cern-ext_gain6.0_peaktime200_opt_cosmic_gscan_hvon10_hvm.txt` |

The command refuses a file that does not set the threshold (`sdt`) of every measured chip.

### 6. Dry run (no hardware, 10 seconds)

```bash
cd /local/p2/DAQ_Control_VMM_Beam/vmm_monitor_tool
python3 pedestal_measure.py --ext p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt \
    --name g45_hv0 --dry-run
```

It checks everything, prints the LV and HV it reads, writes the measurement files into
`~/pedestal/<date>_<time>_g45_hv0/files/`, and stops. Nothing is sent to the chips. (Delete that folder afterwards,
or give the real measurement another `--name`.)

### 7. The measurement (about 4 minutes)

```bash
cd /local/p2/DAQ_Control_VMM_Beam/vmm_monitor_tool
python3 pedestal_measure.py --ext p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt \
    --name g45_hv0
```

What you will see: for each of the 6 measurement files, "Configure chip" (a warm reset and the configuration, about
20 s; it is retried automatically if the hybrids are not ready yet), a 2 s capture (about 150 MB), its analysis. At
the end, the table of step 8. Afterwards the chips are configured again with the file that was selected in the GUI
before, and the measurement files are removed from the GUI drop-down.

To stop it: `Ctrl+C`. It still cleans up (files removed, chips configured back).

### 8. Read the result

Everything is in `~/pedestal/<date>_<time>_<name>/`:

| file | contents |
|---|---|
| `summary.txt` | one line per chip (the table below) |
| `summary.csv` | one line per channel: chip, hybrid, vmm, channel, pedestal, noise, ... (for Excel, ROOT, pandas) |
| `summary.json` | the same, plus the per-chip numbers and the outlier lists |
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

**What to expect** (gain 4.5, 200 ns, HV off; measured on 29 Nov and again on 8 Dec 2026, reference results in
`/local/home/ak271430/pedestal/20261208_e2e_test/`): pedestals 38-53 ADC per chip, channel spread about 4-7 ADC,
noise rms about 3-5 ADC. Repeating the measurement gives the same pedestals to 0.1-0.3 ADC (never more than 1 ADC)
and the same noise. Two chips are known to look odd:

- **Chip 6 (hybrid 3, VMM 0)**: about 11 very noisy channels (noise rms near 90 ADC instead of about 4). Its
  pedestals are not reproducible (they moved by up to 69 ADC between the two dates): do not use the pedestal numbers
  of chip 6. This is a property of the chip, not of the method.
- **Chip 16 (hybrid 8, VMM 0), channels 33 and 53**: always flagged as pedestal outliers (channel 33 has a very high
  baseline, known since November).

Anything else far from these values is worth reporting.

### 9. Next scenario

Change what you want (HV in the GUI, another start file) and run step 7 again with another `--name`. Each scenario
gets its own folder. Compare `summary.txt` files, or the `summary.csv` files channel by channel.

### 10. When you are done (in this order)

1. **HV off first** (GUI HV panel), wait until all six channels read below 5 V.
2. **Then LV off** (GUI Power panel, **off**). Never LV off with HV on.
3. Tell the stand responsible that the bench is free.

## Options of `pedestal_measure.py`

| option | default | meaning |
|---|---|---|
| `--ext FILE` | (required) | start file (scenario), a name from config_ext |
| `--name LABEL` | (required) | your label for the scenario, letters/digits/`_`/`-` |
| `--chips 2-19` | 2-19 | VMMs to measure. 2-19 = the detector hybrids; 0-1 = the trigger hybrid H0 |
| `--amps 80,160` | 80,160 | test-pulse amplitudes. Two or more are needed to remove the crosstalk (see below) |
| `--seconds 2` | 2 | capture time per file (2 s gives a few thousand read-outs per channel) |
| `--sdt-up 40` | 40 | how much the chip thresholds are raised during the measurement (DAC counts) |
| `--out-dir DIR` | `~/pedestal/<date>_<time>_<name>` | where the results go |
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
| `a DAQ run or a capture is going on` | someone is taking data: wait, or ask the stand responsible |
| `the DAQ GUI does not answer` | the DAQ services are not running: ask the stand responsible |
| `LV is not on` | GUI Power **on**, wait 5 minutes, try again |
| `Configure chip failed 3 times` | LV was switched on less than 5 minutes ago, or a hybrid is not ready: wait, try again. If it keeps failing: LV off, wait 30 s, LV on, wait 5 minutes |
| `EMPTY capture` (once) | the read-out sent nothing; the command reconfigures and repeats by itself. Nothing to do |
| `capture still empty after a new configuration` | stop, tell the stand responsible (we are collecting these cases) |
| `already in config_ext` | an earlier measurement with the same `--name` was stopped hard: use another `--name` |
| `dumpcap: ... permission denied` | you are not in the `wireshark` group (see "Before you start") |
| `has no sdt line` | the start file does not set the thresholds: take one of the files of step 5 |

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
