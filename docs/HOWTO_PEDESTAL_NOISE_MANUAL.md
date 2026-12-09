# Pedestal and noise of the VMM channels, every step by hand

This is the **manual version** of `HOWTO_PEDESTAL_NOISE.md`. It does exactly what the command `pedestal_measure.py`
does, but you type every step yourself, so you see and understand each one: power, warm reset, configuration of the
chips, acquisition, recording, analysis, putting the bench back. It takes longer (about 20-30 minutes the first time)
and you can make mistakes: that is fine, the "If it fails" lines tell you what went wrong. The result is the same
table as with the one-command version.

Read the golden rules, Part 0 and Part C (HV) of `HOWTO_PEDESTAL_NOISE.md` first; they are the same here.
**Most important rule: always finish with step 9 (clean up), even if something failed in between.** Otherwise the
chips stay in the measurement state and the next person or the next cosmic run takes wrong data.

All commands are typed in **one terminal on the DAQ machine** (`dedippcy245`), one after the other. Lines starting
with `#` are comments: you can paste them, they do nothing.

## Words you need

| word | meaning |
|---|---|
| VMM | the read-out chip, 64 channels. 20 VMMs on 10 hybrids, numbered 0-19 (VMM = 2 x hybrid + 0 or 1) |
| hybrid | small board with 2 VMMs. Hybrid 0 (VMMs 0-1) reads the trigger scintillators; hybrids 1-9 read the detectors |
| FEC | the front-end card: it collects the data of the 10 hybrids and sends it to this PC over the network |
| LV / HV | low voltage (powers the electronics) / high voltage (biases the detectors) |
| link status | each hybrid tells the FEC whether its data link is up: **4 = ready**, anything else = not ready |
| warm reset | the FEC restarts the links of all hybrids, without switching the power off. Needed before every configuration |
| base file | `config_base/p2b-config-cern-base.yaml`: the full default setting of the FEC, hybrids and chips |
| exception file (ext) | a text file in `config_ext/` listing only the settings that differ from the base file (gain, thresholds, masked channels, ...). One line per setting |
| configure | send base + exception file to the electronics. The VMM keeps its setting only until the next power-off |
| sdt | the threshold of a VMM (one per chip, in DAC counts); trims fine-tune it per channel |
| acquisition on / off | tell the FEC to start / stop sending hits to this PC |
| dumpcap | the program that records the network traffic (the hits) into a `.pcapng` file |

## The idea of the measurement (2 minutes of reading)

A VMM channel only sends data when its signal goes above the threshold, so with no signal you see nothing. Two
features of the chip get around that:

1. **Neighbour read-out** (setting `sng 1`): when a channel fires, its two neighbours are read out too, even if they
   are below threshold.
2. The **internal test pulser** (setting `st 1` on a channel) injects a small pulse into that channel, about 10 800
   times per second.

We pulse one channel in three (channels 0, 3, 6, ...). Their neighbours (1, 2, 4, 5, ...) are then read out at every
pulse, with no signal of their own: their amplitude is **pedestal + noise**. Three "phases" (pulsing 0,3,6..., then
1,4,7..., then 2,5,8...) make every channel a neighbour at least once. The chip thresholds are raised by 40 DAC
counts so that noise does not make channels fire by themselves. A little of the pulse leaks into the neighbours
(crosstalk), proportional to the pulse height; measuring with two pulse heights (80 and 160) and drawing a straight
line to zero pulse height removes it.

So you will make **6 measurement files** (2 pulse heights x 3 phases), and for each one: warm reset, configure,
acquisition on, record 2 s, acquisition off, analyse.

## Step 1. Power on, check nobody is using the bench

1. Browser on the DAQ machine: **http://localhost:5002** (the DAQ GUI). Check that no run is going on.
2. GUI **Power** panel: press **on**. **Wait 5 minutes** (the FEC has to boot).
3. HV: off for this first measurement (GUI HV panel: six channels below 5 V). For HV on, see Part C of
   `HOWTO_PEDESTAL_NOISE.md`, then continue here.

In the terminal, check that nobody is recording:

```bash
pgrep -a dumpcap || echo "no capture running"
```

It must print `no capture running`.

## Step 2. Set your names (shortcuts for the next steps)

Copy-paste this block. Change only `NAME` (start it with the date and your initials; a new one for every
measurement). The other lines are shortcuts so you do not have to type long paths.

```bash
NAME=20261209_ab_manual1
T=/local/p2/testbench/TestBenchCERN
TOOLS=/local/p2/DAQ_Control_VMM_Beam/vmm_monitor_tool
SC=/local/p2/deploy/bin/p2basket-sc
PY=/local/p2/p2-readout/venv/bin/python
BASE=config_base/p2b-config-cern-base.yaml
START=p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm
W=/local/p2/data/pedestal_tests/$NAME
mkdir -p $W/files
cd $T
echo "results will go to $W"
```

- `START` is the chip setting you measure (here the normal one: gain 4.5 mV/fC, peaking time 200 ns), without
  `.txt`.
- `W` is your results folder in the shared folder of the bench.
- `cd $T` puts you in the folder of the P2 slow-control scripts; the next commands are run from there.

If you open a new terminal later, paste this block again (with the same `NAME`).

## Step 3. Is the electronics alive? (link status)

```bash
$SC --read-link-status $BASE
```

Look at the lines `hybrid[00]` to `hybrid[09]`: the last number of each must be **4** (ready). Lines `hybrid[10]` to
`hybrid[15]` are 0: those slots are empty, ignore them.

- If it fails with `Fec does not respond to ping`: the LV is off or was switched on less than a minute ago.
- If some of hybrids 0-9 are not 4: that is normal right after power on; the warm reset of step 4 fixes it.

## Step 4. Warm reset (by hand once, to see it)

```bash
./p2basket_sc_warm_reset.py -c $T -b $BASE -W -w 3
echo "hybrids not ready: $?"
```

- `-W` = do a warm reset; `-w 3` = if a hybrid is still not ready, try up to 3 more times.
- The script prints the software version, `Pinged: ... 192.168.0.12` (the FEC answered), then
  `0 failed hybrids`. The `echo` line prints the number of hybrids that are not ready: it must be **0**.
- If it is not 0: wait one minute and run the two lines again. Still not 0 after 5 minutes: LV off, wait 30 s,
  LV on, wait 5 minutes, start again from step 3.

## Step 5. Look at the setting you are going to measure

```bash
python3 $TOOLS/vmm_trim.py summary config_ext/$START.txt
```

One line per VMM: `sdt` (threshold), `gain` and `peak` (codes of gain and peaking time), `masked` (number of switched-off
channels), and the trims. Chips 0-1 are the trigger hybrid; we measure chips 2-19.

## Step 6. Make the measurement files

6a. A copy of your setting with the thresholds raised by 40 DAC counts, in your folder:

```bash
python3 $TOOLS/vmm_trim.py sdt config_ext/$START.txt --out $W/files/start_sdt_plus40.txt --chips 2-19 --by 40
```

It prints, chip by chip, `sdt OLD -> NEW`.

6b. From it, the 6 measurement files (2 pulse heights x 3 phases). They go into `config_ext/`, the folder of all
chip settings (the GUI drop-down shows it too), with your `NAME` in the file name:

```bash
python3 $TOOLS/pulser_files.py $W/files/start_sdt_plus40.txt --out-prefix config_ext/${START}_man_${NAME}_a80 --chips 2-19 --sdp10 80 --all-phases --unmask
python3 $TOOLS/pulser_files.py $W/files/start_sdt_plus40.txt --out-prefix config_ext/${START}_man_${NAME}_a160 --chips 2-19 --sdp10 160 --all-phases --unmask
ls config_ext/ | grep _man_$NAME
```

- `--sdp10` = pulse height, `--all-phases` = make the 3 phase files `_p0`, `_p1`, `_p2`, `--unmask` = switch on the
  channels the start file had masked (a masked channel gives no data).
- The `ls` must list 6 files, ending in `_a80_p0.txt` ... `_a160_p2.txt`.
- Curious? Look at the end of one file: `tail -30 config_ext/${START}_man_${NAME}_a80_p0.txt`. You see the lines
  that switch on the neighbour read-out (`sng 1`), set the pulse height (`sdp10 80`) and pulse channels 0, 3, 6, ...
  (`st 1`).

## Step 7. The 6 measurements

Do the block below once for each file. The first time, run the lines **one by one** and read what each prints.
Only the first line changes from one file to the next.

```bash
F=${START}_man_${NAME}_a80_p0

# 7.1 warm reset (as in step 4): the hybrids restart their links before a new configuration
./p2basket_sc_warm_reset.py -c $T -b $BASE -W -w 3; echo "hybrids not ready: $?"

# 7.2 configure: send the base file + your measurement file to the FEC, the hybrids and all VMMs
./p2basket_sc_config.py -c $T -b $BASE -e config_ext/$F.txt

# 7.3 acquisition on: the FEC starts sending hits to this PC
$SC --config-file $BASE --acq-on

# 7.4 record 2 seconds from the data network card (enp2s0)
dumpcap -q -i enp2s0 -a duration:2 -a filesize:400000 -w $W/$F.pcapng

# 7.5 acquisition off
$SC --config-file $BASE --acq-off

# 7.6 how much did we record? (about 150 MB is normal)
ls -lh $W/$F.pcapng

# 7.7 analyse it: pedestal and noise of every channel of this file (a long table; q to quit)
systemd-run --user --scope -q -p MemoryMax=4G $PY $TOOLS/pulser_pedestal.py analyse $W/$F.pcapng --ext config_ext/$F.txt --chips 2-19 --mb 300 --out $W/$F.ped.json | less
```

What to look for:

- 7.1 must end with `hybrids not ready: 0`.
- 7.2 prints `Applying configuration to Fec registers`, `... Hybrid registers`, `... VMM registers`, with the name of
  your file. An error here usually means the file name is wrong (check with the `ls` of step 6b).
- 7.6: a file of only a few hundred bytes means **nothing was received**. Do 7.1 to 7.6 again. If it is empty again:
  go to step 9, then LV off, wait 30 s, LV on, wait 5 minutes, start again from step 3 (and note the date and time:
  we collect these cases).
- 7.7 shows, for each chip, one line per channel. Column `role`: `P` = pulsed channel, `L` / `U` = lower / upper
  neighbour of a pulsed one. For `L` and `U` channels, `mean` is the pedestal (+ a little crosstalk) and `std` /
  `sig_mad` the noise, in ADC counts. `*` marks channels that the start file had masked.

Then the other 5 files: change the first line to each of these and run the block again:

```
F=${START}_man_${NAME}_a80_p1
F=${START}_man_${NAME}_a80_p2
F=${START}_man_${NAME}_a160_p0
F=${START}_man_${NAME}_a160_p1
F=${START}_man_${NAME}_a160_p2
```

(Once you have understood it, the same 6 measurements in one go:

```bash
for F in ${START}_man_${NAME}_a{80,160}_p{0,1,2}; do
  echo "=== $F"
  ./p2basket_sc_warm_reset.py -c $T -b $BASE -W -w 3; echo "hybrids not ready: $?"
  ./p2basket_sc_config.py -c $T -b $BASE -e config_ext/$F.txt > /dev/null
  $SC --config-file $BASE --acq-on > /dev/null
  dumpcap -q -i enp2s0 -a duration:2 -a filesize:400000 -w $W/$F.pcapng
  $SC --config-file $BASE --acq-off > /dev/null
  ls -lh $W/$F.pcapng
  systemd-run --user --scope -q -p MemoryMax=4G $PY $TOOLS/pulser_pedestal.py analyse $W/$F.pcapng --ext config_ext/$F.txt --chips 2-19 --mb 300 --out $W/$F.ped.json --quiet
done
```
)

## Step 8. The result: one table for the 6 files together

```bash
$PY $TOOLS/pulser_pedestal.py summary $W/*_a*_p*.ped.json --out $W/summary.json | tee $W/summary.txt
chmod g+r $W/*.pcapng 2>/dev/null   # let the colleagues read your raw data too
```

It combines the 6 analyses: per channel, the neighbour amplitude at pulse height 80 and 160, the straight line to
pulse height 0 = **the pedestal**, and the noise. One line per chip: median pedestal, channel-to-channel spread,
noise, outlier channels. All in ADC counts. Per channel: `$W/summary.csv` (opens in Excel). The meaning of each
column and the values to expect are in `HOWTO_PEDESTAL_NOISE.md`, "Reading the result". Ignore chip 6.

Then the pictures, compared with the reference of 29 Nov (gain 4.5, HV off; for another gain or HV take the
matching folder of `/local/p2/data/pedestal_tests/reference_20261129/`, see its `README.txt`):

```bash
REF=/local/p2/data/pedestal_tests/reference_20261129/g45_hv0/summary.json
$PY $TOOLS/pedestal_maps.py $W/summary.json --ref $REF --label "$NAME" --ref-label "29 Nov reference"
ls $W/*.png
```

`pedestal_channels.png` = one panel per chip (pedestal per channel, noise as bar, grey = reference),
`pedestal_map.png` = colour maps of all channels, `pedestal_diff.png` = your result minus the reference (nearly
white = the same), `pedestal_diff.txt` = the same per chip. Open a picture with `xdg-open $W/pedestal_map.png`.

## Step 9. Clean up (ALWAYS, also after a failure)

9a. Remove your measurement files from `config_ext` (your copies stay in `$W/files`... and the measurement files
can always be made again with step 6):

```bash
cp config_ext/${START}_man_${NAME}_*.txt $W/files/ 2>/dev/null
rm -f config_ext/${START}_man_${NAME}_*.txt
ls config_ext/ | grep -c _man_$NAME
```

The last line must print `0`.

9b. Put the chips back to the normal setting. **In the GUI**, panel **VMM Chip Config**: choose the normal file
(`p2b-config-cern-ext_gain4.5_peaktime200_opt_cosmic_trimmed_Km18_v1_hvm.txt`, or the one that was selected when you
arrived) and press **Configure chip**. It does a warm reset and the configuration (what you did in 7.1 and 7.2) and
shows `chip configured ✓` when done. Use the GUI here, not the terminal: the GUI also notes that the chips are ready
for the next cosmic run.

9c. When you are completely done: HV off (if it was on, Part C of `HOWTO_PEDESTAL_NOISE.md`), then GUI **Power** ->
**off**.

## If it fails

| what you see | why | what to do |
|---|---|---|
| `NAME: command not found` or empty paths | the shortcuts of step 2 are not set in this terminal | paste the block of step 2 again |
| `Fec does not respond to ping` | LV off, or just switched on | GUI Power on, wait 5 minutes |
| `hybrids not ready: 1` (or more) | a hybrid did not restart its link | run the warm reset again; see step 4 |
| `Error opening session file` / `session ... locked` | someone else (or the GUI) is talking to the electronics at the same moment | wait 30 s and repeat the line |
| `No such file or directory` with `config_ext/...` | the file name in `F` is wrong | `ls config_ext/ \| grep _man_$NAME` and copy the exact name |
| `dumpcap: ... permission denied` | you are not in the `wireshark` group | Part 0 of `HOWTO_PEDESTAL_NOISE.md` |
| `.pcapng` of a few hundred bytes | the FEC sent nothing | step 7, "What to look for" |
| `summary: name must end in _a<amplitude>_p<phase>` | a `.ped.json` with another name is in `$W` | move it away, run step 8 again |

Whatever happened: **step 9** before you leave.
