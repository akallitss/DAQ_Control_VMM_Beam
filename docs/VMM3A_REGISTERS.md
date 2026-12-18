# VMM3a registers: every acronym, what it does, what we measured

Updated 18 December 2026. One place for all the VMM3a register names we meet in the base YAML and the
exception (ext) files, what each one does in the chip, and the numbers we measured on our chips.

**Where each piece of information comes from.** Every row is marked:

- **[SRC]**: the one-line comment for that field in the p2basket-sc source code (the slow-control
  software that writes the chip registers).
- **[DS]**: the meaning comes from the VMM3a datasheet (G. Iakovidis, *VMM3a, an ASIC for tracking
  detectors*), as recalled. Check these rows against the datasheet before relying on them.
- **[M]**: measured by us on the lab stand (Nov–Dec 2026).
- **[SW]**: a property of the p2basket-sc software, not of the chip.

**Bit positions.** Every register is one 32-bit word; bit 31 is the most significant bit. Fields are listed
from the highest bit down. Positions and base values come from the p2basket-sc source (December 2025
version). In that source the bits of `sd`, `sz10b`, `sz08b` and `sz06b` are reversed before sending
(see `sd` in section 4 for what the newer builds do). A 10-bit value is split as
`sdt = 64 × (bank1spi2 sdt) + (bank1spi1 sdt)`.

---

## 1. The signal path in one chip, and the words for it

Each VMM3a has 64 identical channels. A charge arriving on one channel goes through these stages:

```
pad/strip --> CSA (preamplifier) --> shaper --> discriminator --> peak detector --> ADCs --> hit word
              gain  sg               peaking    threshold         (finds the       10-bit PDO
              polarity sp            time st    sdt + trim sd     maximum)         8-bit TDO
```

| Term | Meaning |
|---|---|
| **CSA** | Charge-Sensitive Amplifier: turns the input charge (fC) into a voltage step. Its gain is set by `sg`. |
| **Shaper** | Filter that turns the step into a pulse of fixed shape. The time from start to maximum is the **peaking time** (`st`, global). |
| **Baseline** | The voltage at the shaper output with no signal. About 160 mV on our chips [M]. |
| **Discriminator / threshold** | Fires when the pulse goes above the threshold voltage. Threshold = global DAC `sdt` minus the channel trim `sd`. |
| **Peak detector** | Holds the pulse maximum. The **PDO** (Peak Detector Output) is that maximum, digitised by the 10-bit ADC. This is the "ADC" value in our data. |
| **TAC / TDO** | Time-to-Amplitude Converter: a ramp that starts at the peak (or at threshold, depending on settings) and stops at the next clock edge. The **TDO** (Time Detector Output) is that ramp voltage, digitised by the 8-bit ADC. This is the "TDC" value in our data. The ramp length is set by `stc`. |
| **BC / BCID** | Bunch-Crossing clock, 44.44 MHz on our FEC (22.5 ns per tick). The BCID is the 12-bit counter of this clock, sent in Gray code. |
| **DAC** | Digital-to-Analog Converter: a register number that sets a voltage inside the chip (threshold `sdt`, test pulse `sdp10`). |
| **Monitor (MO)** | One analog output pin per chip. Registers choose which internal voltage appears on it (`scmx`, `sm5_sm0`, `smx`). p2basket-sc reads it with the hybrid ADC: this is how `vmm_monitor` measures baselines and thresholds. |
| **ART** | Address in Real Time: a fast output that gives the address of the first channel above threshold, for triggering. Not used by us. |
| **L0** | Level-0 trigger mode (ATLAS NSW): hits are kept in a buffer and read out only on a trigger. We do not use it (`sL0ena 0`): the chip runs in **continuous mode**, and every hit is sent. |
| **Neighbour logic** | With `sng 1`, a channel next to a channel above threshold is also read out, even if it is below threshold itself. |

### How the hit word fields are made (continuous mode)

| Field | Bits | How the chip makes it |
|---|---|---|
| `channel` | 6 | Number of the channel (0–63) that fired. |
| threshold flag (`T`) | 1 | 1 = this channel itself crossed the threshold. 0 = it was read out only through the neighbour logic (`sng 1`) [DS]. (This is not a "second, higher threshold": there is only one threshold per channel.) |
| `ADC` (PDO) | 10 | Pulse maximum held by the peak detector, digitised. Charge = (ADC − pedestal) / gain. For us roughly 0.8–0.94 mV per ADC count, not final [M]. |
| `BCID` | 12 | Value of the BC counter at the moment of the hit (Gray code). |
| `TDC` (TDO) | 8 | TAC ramp from the peak to the next BC edge. With `stc 0` the ramp is 60 ns long, so 1 count ≈ 0.23 ns. Large TDC = early in the BC tick. |
| `offset` | 5 | Added by the FEC, not the chip: number of BCID cycles since the last SRS marker. |

Time of a hit: `(BCID + 1) × 22.5 ns − TDC × 60 ns / 256`.

---

## 2. Units and conversions we use

| Quantity | Formula | Numbers on our chips |
|---|---|---|
| Global threshold DAC | `sdt = 64 × (bank1spi2 sdt) + (bank1spi1 sdt)` (10 bits, 0–1023) | 0.73–0.81 mV per count [M, `vmm_monitor --measure thrdac`] |
| Channel trim | threshold of one channel = chip threshold − trim × step | 0.97–1.25 mV per step, linear, 31 steps ≈ 33 mV [M]. 1 step ≈ 1.4 `sdt` counts. |
| Threshold in charge | Q_thr [fC] = (threshold − baseline) [mV] / gain [mV/fC] | e.g. 18 mV at 4.5 mV/fC = 4 fC ≈ 25 000 electrons (1 fC = 6242 e⁻) |
| Distance threshold − baseline | measured per channel with `smx 1` minus `smx 0` | 16–20 mV on normal chips at the Km18 settings. The spread between channels went from 3.8 mV rms to 0.7 mV rms after equalising the trims [M]. |
| Noise | σ of the baseline, from rate scans | 4.5 mV/fC: ~3.0–3.6 mV (~0.67 fC). 1 mV/fC: ~0.7 mV. 0.5 mV/fC: ~0.44 mV [M] |
| Test pulse | amplitude DAC `sdp10`, injected through the test capacitor | ~1.1 ADC per `sdp10` count at 4.5 mV/fC (chips 2 and 3) [M]. `sdp10` 25–40 gives 100 % pulses at the normal thresholds. |
| Test pulse rate | FEC register `tp_number` × 10.85 kHz (one pulse every 4096 BC) | 10.85 kHz is the minimum. Only the base YAML can set it (FEC register) [M, SW]. |

---

## 3. Where the registers are

Each VMM has 70 register words. p2basket-sc always sends **all 70 together** (`config-vmm-regs`): there
is no single-channel write [SW].

| id | alias | content |
|---|---|---|
| 0–2 | `bank0spi0`, `bank0spi1`, `bank0spi2` | L0 trigger mode (unused by us) |
| 3–66 | `channel[00]` … `channel[63]` | per-channel bits (section 4) |
| 67 | `bank1spi0` | shaping options, LVDS outputs, resets |
| 68 | `bank1spi1` | low 6 bits of the threshold, test-pulse DAC, ADC settings |
| 69 | `bank1spi2` | gain, peaking time, polarity, monitor selection, high 4 bits of the threshold |

Watch out for two names used twice:
- **`st`**: in `bank1spi2` it is the **peaking time**. In `channel[NN]` it is the **test-pulse enable** of that channel.
- **`sdt`**: in both `bank1spi1` (low 6 bits) and `bank1spi2` (high 4 bits). Always write both lines.

---

## 4. Per-channel register `channel[NN]` (64 per chip)

| Field | Width | Bit(s) | Meaning | Base | What we know |
|---|---|---|---|---|---|
| `sc` | 1 | 23 | Large-input-capacitance mode (for detectors above ~200 pF) [DS] | 0 | Never used. |
| `sl` | 1 | 22 | Leakage-current compensation **disable** (0 = on) [DS] | 0 | `sl 1` cures the "blind blocks" on VMM 4/7/9 (baseline above threshold): test pulses 0 % → 100 %. Set on 114 channels [M]. |
| `st` | 1 | 21 | Test capacitor on: the channel receives the internal test pulse | 0 | Used for pedestal/noise and pulser checks. |
| `sth` | 1 | 20 | Test capacitor × 10 (larger test charge) [DS] | 0 | Never used. |
| `sm` | 1 | 19 | **Mask**: 1 = channel off | 0 | A masked channel shows no baseline on the monitor (reads ~45 mV) [M]. |
| `smx` | 1 | 18 | Channel monitor source: 0 = analog output (baseline), 1 = trimmed threshold | 0 | Used by `vmm_monitor` to read baseline and threshold of each channel [M]. |
| `sd` | 5 | 13–17 | **Threshold trim**, 0–31: lowers this channel's threshold below the chip threshold | 0 | 0.97–1.25 mV/step [M]. **Bit order:** the 11-05 and 11-12 builds send the bits reversed, so our files hold `bit_reverse_5(trim)`. The 12-08 build reverses by itself [SW]. `sd 32` is silently stored as 0 [SW]. |
| `sz10b` | 5 | 8–12 | Zero offset of the 10-bit ADC (PDO) [DS] | 0 | Never used. |
| `sz08b` | 4 | 4–7 | Zero offset of the 8-bit ADC (TDO) [DS] | 0 | Never used. |
| `sz06b` | 3 | 1–3 | Zero offset of the 6-bit ADC [DS] | 0 | Never used. |

---

## 5. `bank1spi2`: gain, timing, polarity, monitor

| Field | Width | Bit(s) | Meaning | Base | What we know |
|---|---|---|---|---|---|
| `sp` | 1 | 31 | Input polarity: 0 = negative charge, 1 = positive | 0 | Our chambers give negative signals. |
| `sdp` | 1 | 30 | Disable-at-peak [DS] | 0 | Not used. |
| `sbmx` | 1 | 29 | Routes the monitor to the PDO output pin [DS] | 0 | Not used. |
| `sbft` | 1 | 28 | TDO output buffer on [DS] | 0 | Not used. |
| `sbfp` | 1 | 27 | PDO output buffer on [DS] | 0 | Not used. |
| `sbfm` | 1 | 26 | Monitor (MO) output buffer on [DS] | 1 | Needed for every monitor measurement. |
| `slg` | 1 | 25 | Global leakage-current compensation **disable** (0 = on) [DS] | 0 | `slg 1` also removes the blind blocks [M]. |
| `sm5_sm0` | 6 | 19–24 | Monitor selector. With `scmx 1`: channel number 0–63. With `scmx 0`: 1 = test-pulse DAC, 2 = threshold DAC, 3 = band-gap reference, 4 = temperature sensor [DS] | 4 | These four match the p2basket-sc commands `MeasurePulserDac`, `MeasureThresholdDac`, `MeasureBandgapReference`, `MeasureTemperature` [SW]. |
| `scmx` | 1 | 18 | Monitor type: 1 = one channel (chosen by `sm5_sm0`, source by its `smx`), 0 = a common chip voltage [DS] | 0 | Changed by every `vmm_monitor` measurement, so the chips must be configured again afterwards [M]. |
| `sfa` | 1 | 17 | ART enable [DS] | 0 | Not used. |
| `sfam` | 1 | 16 | ART mode: 0 = at threshold, 1 = at peak [DS] | 0 | Not used. |
| `st` | 2 | 14–15 | **Peaking time**: 0–3 = 200 / 100 / 50 / 25 ns | 0 (200 ns) | We run 200 ns. |
| `sfm` | 1 | 13 | Doubles the leakage current [SRC]; full-mirror input stage for AC-coupled inputs [DS] | 0 | Set per chip in our ext files. Chips with `sfm 1` (4, 7, 9) show the blind blocks; `sfm 0` brings the baseline back but floods with noise unless re-tuned [M]. |
| `sg` | 3 | 10–12 | **Gain**: 0–7 = 0.5 / 1 / 3 / 4.5 / 6 / 9 / 12 / 16 mV/fC | 2 (3 mV/fC) | We run 3 = 4.5 mV/fC. 12 and 16 mV/fC are unusable on our chips (oscillation, clipping, baseline shifts up to +180 mV). Raising the gain to 6 or 9 does not raise the muon efficiency [M, gain scan 18 Nov]. |
| `sng` | 1 | 9 | **Neighbour logic** on | 0 | Used only during pulser pedestal measurements. |
| `stot` | 1 | 8 | Timing mode of the direct outputs, together with `stpp`: TtP / ToT / PtP / PtT [DS] | 0 | Affects the direct timing outputs, not our continuous read-out. |
| `sttt` | 1 | 7 | Enables the direct timing outputs [DS] | 0 | Not used. |
| `ssh` | 1 | 6 | Sub-hysteresis discrimination (fires on smaller pulses) [DS] | 0 | Not used. |
| `stc` | 2 | 4–5 | TAC ramp length: 0–3 = 60 / 100 / 350 / 650 ns [DS] | 0 (60 ns) | 60 ns is the value our time formula assumes. |
| `sdt` | 4 | 0–3 | High 4 bits of the threshold DAC (× 64) | 4 | See section 2. |

---

## 6. `bank1spi1`: threshold low bits, test pulse, ADCs

| Field | Width | Bit(s) | Meaning | Base | What we know |
|---|---|---|---|---|---|
| `sdt` | 6 | 26–31 | Low 6 bits of the threshold DAC | 44 | Base threshold = 4 × 64 + 44 = 300. |
| `sdp10` | 10 | 16–25 | **Test-pulse amplitude DAC** (0–1023) | 300 | ~1.1 ADC per count [M]. |
| `sc10b` | 2 | 14–15 | Conversion-time setting of the 10-bit ADC [DS] | 3 | Not changed. |
| `sc8b` | 2 | 12–13 | Conversion-time setting of the 8-bit ADC [DS] | 3 | Not changed. |
| `sc6b` | 3 | 9–11 | Conversion-time setting of the 6-bit ADC [DS] | 0 | Not used. |
| `s8b` | 1 | 8 | 8-bit ADC (TDO) on [DS] | 1 | Must stay on: it gives the TDC value. |
| `s6b` | 1 | 7 | 6-bit fast ADC on (direct-output mode) [DS] | 0 | Not used. |
| `s10b` | 1 | 6 | 10-bit ADC (PDO) on [DS] | 1 | Must stay on: it gives the ADC value. |
| `sdcks` | 1 | 5 | Data serialisation on both clock edges [DS] | 0 | Not changed. |
| `sdcka` | 1 | 4 | ART serialisation on both clock edges [DS] | 0 | Not used. |
| `sdck6b` | 1 | 3 | 6-bit ADC on both clock edges [DS] | 0 | Not used. |
| `sdrv` | 1 | 2 | Analog output drive (tristate with the token) [DS] | 0 | Not changed. |
| `stpp` | 1 | 1 | Timing mode, together with `stot` (section 5) [DS] | 0 | Not changed. |

---

## 7. `bank1spi0`: shaping options, outputs, resets

| Field | Width | Bit(s) | Meaning | Base | What we know |
|---|---|---|---|---|---|
| `reserved` | 4 | 28–31 | — | 0 | |
| `slvs` | 1 | 27 | Direct output pins enabled [SRC] | 0 | Not used. |
| `s32` | 1 | 26 | 32-channel mode: skips channels 16–47 [SRC] | 0 | Must stay 0. |
| `stcr` | 1 | 25 | Auto-reset at the end of the ramp if no stop came [SRC] | 0 | Not changed. |
| `ssart` | 1 | 24 | ART flag synchronisation [SRC] | 0 | Not used. |
| `srec` | 1 | 23 | Fast recovery after a large charge [SRC] | 0 | Some ext files set it. |
| `stlc` | 1 | 22 | Mild tail cancellation; when on it overrides `sbip` [SRC, DS] | 0 | Never changed. |
| `sbip` | 1 | 21 | Bipolar pulse shape (undershoot after the pulse) [SRC] | **1** | On in the base. Never changed. |
| `srat` | 1 | 20 | TAC ramp starts at threshold instead of at peak [SRC] | 0 | Not changed: our TDC is "peak to next BC". |
| `sfrst` | 1 | 19 | Fast reset after the 6-bit conversion [SRC] | 0 | Not used. |
| `slvsbc` | 1 | 18 | 100 Ω termination on the BC clock line (ckbc) [SRC] | 0 | Firmware matter, not changed. |
| `slvstp` | 1 | 17 | 100 Ω termination on the test-pulse clock line (cktp) [SRC] | 0 | Not changed. |
| `slvstk` | 1 | 16 | 100 Ω termination on the token line (cktk) [SRC] | 0 | Not changed. |
| `slvsdt` | 1 | 15 | 100 Ω termination on the data clock line (ckdt) [SRC] | 0 | Not changed. |
| `slvsart` | 1 | 14 | 100 Ω termination on the ART clock line (ckart) [SRC] | 0 | Not changed. |
| `slvstki` | 1 | 13 | 100 Ω termination on the token-in line (cktki) [SRC] | 0 | Not changed. |
| `slvsena` | 1 | 12 | 100 Ω termination on the enable line (ckena) [SRC] | 0 | Not changed. |
| `slvs6b` | 1 | 11 | 100 Ω termination on the 6-bit clock line (ck6b) [SRC] | 0 | Not changed. |
| `sL0enaV` | 1 | 10 | "Mixed signal functions" (L0-related) [SRC] | 0 | Not used. |
| `slh` | 1 | 9 | Feedback currents × 10 [SRC] | 0 | Not changed. |
| `slxh` | 1 | 8 | Feedback currents × 100 [SRC] | 0 | Not changed. |
| `stgc` | 1 | 7 | Compensation for extreme charges [SRC] | 0 | Not changed. |
| `unused` | 5 | 2–6 | — | 0 | |
| `reset1` | 1 | 1 | Reset signal 1 (both reset bits set = hard reset) [SRC, DS] | 0 | Resets go through the warm-reset script, not these. |
| `reset2` | 1 | 0 | Reset signal 2 [SRC] | 0 | |
