# VMM3a registers: every acronym, what it does, what we measured

Written 18 Dec 2026. One place for all the VMM3a register names we meet in the base YAML and the
exception (ext) files, what each one does in the chip, and the numbers we measured on our chips.

**Where each piece of information comes from.** Every row is marked:

- **[DS]**: the meaning comes from the VMM3a datasheet (G. Iakovidis, *VMM3a, an ASIC for tracking
  detectors*), as recalled when this file was written. We have **no copy of the datasheet in the repo**, and
  the p2basket-sc headers on the box (`/local/p2/deploy/include/p2b/vmmdcs/vmm.h`) list the names
  only, with no descriptions. Check these rows against the datasheet before relying on them. Rows
  marked "?" are uncertain.
- **[M]**: measured by us on the lab stand (Nov–Dec 2026). The source document is given.
- **[SW]**: a property of the p2basket-sc software, not of the chip.

The register list itself is exact. It is copied from `docs/config_example/p2b-config-cern-base_10hyb.yaml`
(the same as `/local/p2/testbench/TestBenchCERN/config_base/p2b-config-cern-base.yaml`).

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
| `ADC` (PDO) | 10 | Pulse maximum held by the peak detector, digitised. Charge = (ADC − pedestal) / gain. For us roughly 0.8–0.94 mV per ADC count, not final [M, PLAN_PEDESTAL_NOISE.md]. |
| `BCID` | 12 | Value of the BC counter at the moment of the hit (Gray code). |
| `TDC` (TDO) | 8 | TAC ramp from the peak to the next BC edge. With `stc 0` the ramp is 60 ns long, so 1 count ≈ 0.23 ns. Large TDC = early in the BC tick. |
| `offset` | 5 | Added by the FEC, not the chip: number of BCID cycles since the last SRS marker. |

Time of a hit: `(BCID + 1) × 22.5 ns − TDC × 60 ns / 256` (see `analysis_notes/VMM3a_explained_personal_notes.pdf`).

---

## 2. Units and conversions we use

| Quantity | Formula | Numbers on our chips |
|---|---|---|
| Global threshold DAC | `sdt = 64 × (bank1spi2 sdt) + (bank1spi1 sdt)` (10 bits, 0–1023) | 0.73–0.81 mV per count [M, `vmm_monitor --measure thrdac`] |
| Channel trim | threshold of one channel = chip threshold − trim × step | 0.97–1.25 mV per step, linear, 31 steps ≈ 33 mV [M, PER_CHANNEL_THRESHOLDS.md]. 1 step ≈ 1.4 `sdt` counts. |
| Threshold in charge | Q_thr [fC] = (threshold − baseline) [mV] / gain [mV/fC] | e.g. 18 mV at 4.5 mV/fC = 4 fC ≈ 25 000 electrons (1 fC = 6242 e⁻) |
| Distance threshold − baseline | measured per channel with `smx 1` minus `smx 0` | 16–20 mV on normal chips at the Km18 settings. The spread between channels went from 3.8 mV rms to 0.7 mV rms after equalising the trims [M]. |
| Noise | σ of the baseline, from rate scans | 4.5 mV/fC: ~3.0–3.6 mV (~0.67 fC). 1 mV/fC: ~0.7 mV. 0.5 mV/fC: ~0.44 mV [M, HANDOFF_V3_TRIMS_LOWGAIN_20261216.md] |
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

| Field | Bits | Meaning | Base | What we know |
|---|---|---|---|---|
| `sm` | 1 | **Mask**: 1 = channel off | 0 | A masked channel shows no baseline on the monitor (reads ~45 mV) [M]. |
| `sd` | 5 | **Threshold trim**, 0–31: lowers this channel's threshold below the chip threshold | 0 | 0.97–1.25 mV/step [M]. **Bit order:** the 11-05 and 11-12 builds send the bits reversed, so our files hold `bit_reverse_5(trim)` (`vmm_trim.py`). The 12-08 build reverses by itself [SW]. `sd 32` is silently stored as 0 [SW]. |
| `smx` | 1 | Channel monitor source: 0 = analog output (baseline), 1 = trimmed threshold | 0 | Used by `vmm_monitor` to read baseline and threshold of each channel [M]. |
| `st` | 1 | Test capacitor on: the channel receives the internal test pulse | 0 | Used for pedestal/noise and pulser checks. |
| `sth` | 1 | Test capacitor × 10 (larger test charge) [DS] | 0 | Never used. |
| `sl` | 1 | Leakage-current compensation **disable** (0 = on) [DS] | 0 | `sl 1` cures the "blind blocks" on VMM 4/7/9 (baseline above threshold): test pulses 0 % → 100 %. Set on 114 channels in the trimmed_v1 file [M, PER_CHANNEL_THRESHOLDS.md]. |
| `sc` | 1 | Large-input-capacitance mode (for detectors above ~200 pF) [DS] | 0 | Never used. |
| `sz10b` | 5 | Zero offset of the 10-bit ADC (PDO) [DS] | 0 | Never used. |
| `sz08b` | 4 | Zero offset of the 8-bit ADC (TDO) [DS] | 0 | Never used. |
| `sz06b` | 3 | Zero offset of the 6-bit ADC [DS] | 0 | Never used. |

---

## 5. `bank1spi2`: gain, timing, polarity, monitor

| Field | Bits | Meaning | Base | What we know |
|---|---|---|---|---|
| `sg` | 3 | **Gain**: 0–7 = 0.5 / 1 / 3 / 4.5 / 6 / 9 / 12 / 16 mV/fC | 2 (3 mV/fC) | We run 3 = 4.5 mV/fC. 12 and 16 mV/fC are unusable on our chips (oscillation, clipping, baseline shifts up to +180 mV). Raising the gain to 6 or 9 does not raise the muon efficiency [M, gain scan 18 Nov]. |
| `st` | 2 | **Peaking time**: 0–3 = 200 / 100 / 50 / 25 ns | 0 (200 ns) | We run 200 ns. |
| `sp` | 1 | Input polarity: 0 = negative charge, 1 = positive | 0 | Our chambers give negative signals. |
| `sdt` | 4 | High 4 bits of the threshold DAC (× 64) | 4 | See section 2. |
| `sng` | 1 | **Neighbour logic** on | 0 | Used only during pulser pedestal measurements. |
| `sfm` | 1 | Full-mirror input stage, for AC-coupled inputs / higher leakage current [DS] | 0 | Set per chip in our ext files. Chips with `sfm 1` (4, 7, 9) show the blind blocks; `sfm 0` brings the baseline back but floods with noise unless re-tuned [M]. |
| `stc` | 2 | TAC ramp length: 0–3 = 60 / 100 / 350 / 650 ns [DS] | 0 (60 ns) | 60 ns is the value our time formula assumes. |
| `stot` | 1 | Timing mode of the direct outputs, together with `stpp`: TtP / ToT / PtP / PtT [DS] | 0 | Affects the direct timing outputs, not our continuous read-out. |
| `sttt` | 1 | Enables the direct timing outputs [DS] | 0 | Not used. |
| `ssh` | 1 | Sub-hysteresis discrimination (fires on smaller pulses) [DS] | 0 | Not used. |
| `sfa` | 1 | ART enable [DS] | 0 | Not used. |
| `sfam` | 1 | ART mode: 0 = at threshold, 1 = at peak [DS] | 0 | Not used. |
| `scmx` | 1 | Monitor type: 1 = one channel (chosen by `sm5_sm0`, source by its `smx`), 0 = a common chip voltage [DS] | 0 | Changed by every `vmm_monitor` measurement, so the chips must be configured again afterwards [M]. |
| `sm5_sm0` | 6 | Monitor selector. With `scmx 1`: channel number 0–63. With `scmx 0`: 1 = test-pulse DAC, 2 = threshold DAC, 3 = band-gap reference, 4 = temperature sensor [DS] | 4 | These four match the p2basket-sc commands `MeasurePulserDac`, `MeasureThresholdDac`, `MeasureBandgapReference`, `MeasureTemperature` [SW]. |
| `slg` | 1 | Global leakage-current compensation **disable** (0 = on) [DS] | 0 | `slg 1` also removes the blind blocks [M]. |
| `sbmx` | 1 | Routes the monitor to the PDO output pin [DS] | 0 | Not used. |
| `sbfm` | 1 | Monitor (MO) output buffer on [DS] | 1 | Needed for every monitor measurement. |
| `sbfp` | 1 | PDO output buffer on [DS] | 0 | Not used. |
| `sbft` | 1 | TDO output buffer on [DS] | 0 | Not used. |
| `sdp` | 1 | Disable-at-peak [DS] | 0 | Not used. |

---

## 6. `bank1spi1`: threshold low bits, test pulse, ADCs

| Field | Bits | Meaning | Base | What we know |
|---|---|---|---|---|
| `sdt` | 6 | Low 6 bits of the threshold DAC | 44 | Base threshold = 4 × 64 + 44 = 300. |
| `sdp10` | 10 | **Test-pulse amplitude DAC** (0–1023) | 300 | ~1.1 ADC per count [M]. |
| `s10b` | 1 | 10-bit ADC (PDO) on [DS] | 1 | Must stay on: it gives the ADC value. |
| `s8b` | 1 | 8-bit ADC (TDO) on [DS] | 1 | Must stay on: it gives the TDC value. |
| `s6b` | 1 | 6-bit fast ADC on (direct-output mode) [DS] | 0 | Not used. |
| `sc10b` | 2 | Conversion-time setting of the 10-bit ADC [DS] | 3 | Not changed. |
| `sc8b` | 2 | Conversion-time setting of the 8-bit ADC [DS] | 3 | Not changed. |
| `sc6b` | 3 | Conversion-time setting of the 6-bit ADC [DS] | 0 | Not used. |
| `sdcks` | 1 | Data serialisation on both clock edges [DS] | 0 | Not changed. |
| `sdcka` | 1 | ART serialisation on both clock edges [DS] | 0 | Not used. |
| `sdck6b` | 1 | 6-bit ADC on both clock edges [DS] | 0 | Not used. |
| `sdrv` | 1 | Analog output drive (tristate with the token) [DS] | 0 | Not changed. |
| `stpp` | 1 | Timing mode, together with `stot` (section 5) [DS] | 0 | Not changed. |

---

## 7. `bank1spi0`: shaping options, outputs, resets

| Field | Meaning | Base | What we know |
|---|---|---|---|
| `sbip` | Bipolar pulse shape (undershoot after the pulse) [DS] | **1** | On in the base. Never changed. |
| `stlc` | Mild tail cancellation; when on it overrides `sbip` [DS] | 0 | Never changed. |
| `srec` | Fast recovery after a large charge [DS] | 0 | Some ext files set it. |
| `srat` | TAC ramp starts at threshold instead of at peak [DS] | 0 | Not changed: our TDC is "peak to next BC". |
| `stcr` | Auto-reset at the end of the ramp if no stop came [DS] | 0 | Not changed. |
| `ssart` | ART flag synchronisation [DS] | 0 | Not used. |
| `sfrst` | Fast reset after the 6-bit conversion [DS] | 0 | Not used. |
| `s32` | 32-channel mode: skips channels 16–47 [DS] | 0 | Must stay 0. |
| `slvs` | Direct output pins enabled [DS] | 0 | Not used. |
| `slvsbc`, `slvstp`, `slvstk`, `slvsdt`, `slvsart`, `slvstki`, `slvsena`, `slvs6b` | Use LVDS levels on the BC, test-pulse, token, data, ART, token-in, enable and 6-bit lines [DS] | 0 | Firmware matter, not changed. |
| `sL0enaV` | Alternative L0 enable [DS?] | 0 | Not used. |
| `slh`, `slxh` | Leakage / input-current options [DS?] — exact meaning not checked | 0 | Not changed. |
| `stgc` | sTGC-specific option [DS?] — exact meaning not checked | 0 | Not changed. |
| `reset1`, `reset2` | Chip reset bits (both set = hard reset) [DS] | 0 | Resets go through the warm-reset script, not these. |

---

## 8. `bank0spi0..2`: L0 trigger mode (unused)

All 0 in the base, because L0 mode is off (`sL0ena 0`). For reference [DS]:

| Field | Meaning |
|---|---|
| `sL0ena` | Enable L0 (triggered) mode. 0 = continuous mode (ours). |
| `sL0ckinv`, `sL0dckinv`, `sL0cktest` | Clock options of the L0 logic. |
| `window` | Width of the L0 matching window (in BC). |
| `offset`, `l0offset` | Latency between a hit and its L0 trigger (in BC). |
| `rollover` | Value at which the L0 BC counter wraps. |
| `truncate`, `nskip`, `nskipm_i` | Limits on how many hits are sent per trigger, and how many triggers to skip. |

---

## 9. Hybrid and FEC registers (not VMM, but in the same YAML)

| Register | Where | Meaning |
|---|---|---|
| `TP_skew`, `TP_width`, `TP_pol`, `TP_disable` | hybrid | Timing, width and polarity of the test-pulse signal the hybrid sends to its two VMMs. |
| `link_status` | hybrid | Link state: 4 = ready. The warm-reset script counts hybrids below 4 as failed [SW]. |
| `firmware_version`, `hybrid_id_0..3` | hybrid | Read-only identification. |
| `tp_number` | FEC | Test pulses per 4096-BC frame: rate = `tp_number` × 10.85 kHz [M]. |

Ext files can set **only** VMM registers (lines with `Vmm`). Hybrid and FEC registers must be changed in the
base YAML [SW].

---

## 10. What the chip cannot tell us

- The VMM configuration is **write-only**. "What is in the chip" = base YAML + the last ext file applied [SW].
- A monitor measurement rewrites all 70 words (to select the source), so run "Configure chip" before
  taking data again [SW].
- `MeasureChannelThreshold` returns 0 in every build. We read the threshold with `MeasureVmmChannel`
  and `smx 1` instead [SW].

See also: `docs/CODE_MAP.md` (§3.2, bit positions), `docs/config_example/README.md` (ext-file grammar),
`docs/PER_CHANNEL_THRESHOLDS.md` (trims, blind blocks), `docs/PLAN_PEDESTAL_NOISE.md` (test pulse),
`docs/VMM_MONITOR_FOR_P2BASKET_SC_DEVELOPER.md` (how the monitor is read).
