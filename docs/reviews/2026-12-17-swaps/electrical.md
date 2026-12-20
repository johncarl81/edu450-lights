# U2 and D8 stock swaps: independent review, 2026-12-17

**Verdict: ORDER.**

## U2: LMR36520FADDAR (C1858395) to LMR36520ADDAR (C2879422)

- A drop-in. SNVSBF0C §4 and Table 7-1 show the two differ only in forced PWM. Package, pinout (Table 5-1) and the
  5 V / 400 kHz parts (Table 8-1; TI's Design 1, §8.2.1, uses the auto-mode part) are the same, and the board's
  L2, C36/C37, R24/R25, C31–C35 match them.
- At idle the rail carries only D5 (~3 mA) while POWER1 has priority. In PFM it bursts at ~8 kHz with ~3–5 mV ripple:
  about 50× fewer edges than forced PWM, so less broadband noise near the GPS and XBee. With no forced-PWM reverse
  current, +5V_CUBE can't pull back into VIN_BKP.
- PFM regulation is −1.5/+2.5 % (§6.8): worst case ~5.40 V with 1 % resistors, under POWER2's 5.7 V.
- **Takeover dip:** the 75–110 mV analysis assumed the step starts in PWM. It now starts from PFM, so VALIDATION
  step 9 runs from idle at 18 V and 25.2 V and scopes +5V_CUBE ≥ 4.9 V.
- t_ON-MIN 92 ns (§6.6) against ~513 ns at 25.2 V; dropout, foldback and PG unchanged.
- verify_jlc_cpl: U2 Bottom rot 180, worst 0.22 / 0.32 mm on POWERPAD-SO-8, the same EasyEDA package as C1858395.

## D8: B5819W to 1N4148W (C81598)

- The WS2812C-2020-V6 datasheet gives VIH = 0.55 × VDD and VDD 3.3–5.3 V; the docs' 0.7 × VDD (from WS2812B sheets)
  is kept as margin.
- D6's VDD is ~4.1–4.5 V idle and ~3.8–4.2 V at all-on white: in range. The worst case for data is 4.55 V
  (idle, hot): 0.55 × VDD = 2.5 V, and even 0.7 × VDD = 3.19 V is under the RP2040's 3.23 V minimum high. The old
  Schottky (~4.8 V, 3.36 V threshold) would have failed the 0.7 rule.
- USB-only from a weak port (4.4 V), cold, all-on white could take D6 to ~3.1 V. Status LED only, and the firmware
  never drives it full white. No fix.
- 12 mW against 400 mW. Orientation: anode on +5V_MCU, cathode on STATUS_VDD (Device:D pin 1 = K); JLC C81598 pad 1
  = K; verify_jlc_cpl D8 Top rot 0, worst 0.08 / 0.40 mm.

## Gates on the swapped files

ERC 0; netlist matches design.py (76 nets, 139 parts); DRC as make_fab.sh runs it 0 / 0 / 0 parity; warning-level
items identical to the committed board; verify_jlc_cpl 120 / 120. The schematic diff is the embedded Device:D symbol
plus field edits; the board diff is Value / LCSC / MPN fields only, so the Gerbers are unchanged.
