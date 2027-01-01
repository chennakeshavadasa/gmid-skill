# gm/ID methodology and sizing recipes

## Core relations (all per device; table quantities in brackets)

| Quantity | Relation |
|---|---|
| Transconductance efficiency | gm/ID [gm/ID]; V* = 2/(gm/ID) (≈ V_ov in square law) |
| Width | W = ID / (ID/W) [ID/W in µA/µm → W in µm] |
| Current | ID = gm / (gm/ID) |
| Output conductance | gds = gm / (gm/gds) [gm/gds]; ro = 1/gds; "Early voltage" VA = ID/gds = (gm/gds)/(gm/ID) |
| Transit frequency | fT = gm / (2π Cgg) [fT]; Cgg = (Cgg/W)·W |
| Gate caps | Cgs = (Cgs/Cgg)·Cgg, Cgd = (Cgd/Cgg)·Cgg (total terminal caps incl. overlap; Cgd is the Miller cap) |
| Body effect | gmb = (gmb/gm)·gm, at V_SB = 0 |
| Headroom | V_DS ≥ VDSsat + 50–100 mV margin for saturation |

Properties that hold for every device here (check with `sweep`/`gmid`):
- At fixed gm/ID, **ID/W, fT and Cgg/W depend on L but not on W** → the tables scale with W.
- gm/gds grows with L and is usually flat or peaks in moderate inversion (gm/ID ≈ 10–20).
- fT·(gm/ID) (speed × efficiency) peaks in moderate inversion, gm/ID ≈ 8–15: the usual sweet spot.
- gm/ID peak ≈ 1/(n·U_T): 25–31 V⁻¹ at 27 °C, lower when hot (U_T = kT/q = 25.9 mV at 27 °C).

## Generic flow (one device)

1. gm from the spec (below). 2. gm/ID from the role (SKILL.md table). 3. L from `choose`/`sweep`
(intrinsic gain needed, fT needed, area). 4. ID = gm/(gm/ID); W = ID/(ID/W). 5. Read V_GS, VDSsat,
caps. 6. Iterate with the parasitics. 7. Simulate.

**Budget for V_DS ≠ VDD/2.** gds in the tables is at |V_DS| = VDD/2. In a circuit, devices often sit
at lower V_DS (e.g. 0.3–0.5 V in a 1.2 V OTA), where gds is higher: the worked example below measured
+17 % (PMOS, 0.5 V vs 0.6 V) and +23 % (NMOS, 0.4 V vs 0.6 V). Size gain with 2–3 dB margin, or
choose longer L; confirm with `.op`.

## Single-stage blocks

**Common source** (gm, load RL): Av = −gm·(ro ∥ RL); intrinsic limit gm/gds.
Pole at output: 1/(2π (ro∥RL) C_out); C_out includes Cgd (+ Cdb).

**Cascode** (M1 input, M2 cascode): Rout ≈ gm2·ro2·ro1 (body effect lowers gm2 by gmb2); gain
≈ gm1·Rout ∥ R_load. Headroom: VDSsat1 + VDSsat2 + margins. The cascode's source is above bulk
(V_SB > 0) unless its well is tied to its source: expect higher V_GS than the table shows.

**Source follower:** Av = gm/(gm + gmb + gds + G_L) ≈ 1/(1 + gmb/gm) for an NMOS with bulk at ground;
Rout ≈ 1/(gm + gmb). Tables give gmb/gm at V_SB = 0; with V_SB > 0 gmb/gm falls slightly and V_GS
rises (Vth up) - simulate. A PMOS follower in its own n-well tied to the source has no body effect.

**Current mirror** (M1 diode, M2 output, same L): Iout/Iin = W2/W1; systematic error ≈ ΔV_DS/VA
(VA from tables). Random: σ(ΔI/I)² ≈ (gm/ID)²·σ(ΔVth)² + σ(Δβ/β)² → **low gm/ID (5–10) and large W·L**
for accurate mirrors. Output swing needs V_DS2 ≥ VDSsat2. Mirror pole gm1/(2π ΣCgg) - keep it ≫ the
signal band (long L lowers it).

**Differential pair:** gm per side at ID = I_tail/2. Linear input range ≈ ±(1.4…2)/(gm/ID) (wider at
low gm/ID). Offset from Vth mismatch: σ(Vos) ≈ σ(ΔVth) directly (input pair) plus (gm_load/gm_in)·σ(ΔVth,load)
from the loads → loads with low gm/ID reduce offset and noise.

## Amplifiers

**5-transistor OTA** (input pair M1/M2, mirror M3/M4, tail M5), load C_L:
- gm1 = 2π·GBW·C_L (C_L includes Cgd2 + Cgd4 + junction caps at the output)
- A0 = gm1 / (gds2 + gds4) - pick L for this, with the V_DS margin above
- Slew rate SR = I_tail / C_L; I_tail = 2·gm1/(gm/ID)1 - take the larger of the SR and GBW currents
- Mirror pole p_m ≈ gm3 / (2π (Cgg3 + Cgg4 + Cdb1 + Cdb3)) with a zero at 2p_m; keep p_m ≥ 3·GBW
- Input common-mode range (NMOS input): V_GS1 + VDSsat5 ≤ V_CM ≤ VDD − V_SG3 + Vth1
  (PMOS input: mirror image). Output DC ≈ V_GS3 of the mirror (systematic). Output swing keeping
  M2 and M4 saturated: NMOS input, PMOS mirror: V_CM − Vth1 ≤ V_out ≤ VDD − VSDsat4;
  PMOS input, NMOS mirror: VDSsat4 ≤ V_out ≤ V_CM + |Vth1|
- Thermal noise (input-referred PSD): S_v ≈ (8kT·γ/gm1)·(1 + gm3/gm1)
- Choose the input polarity with the better intrinsic gain / lower 1/f noise for the PDK (IHP LV: PMOS
  has ~4× the gm/gds of NMOS at the same L and gm/ID; check with `compare`)

**Two-stage Miller OTA** (first stage gm1, second stage gm6 with load C_L, Miller cap Cc):
- GBW = gm1 / (2π·Cc)
- Non-dominant pole p2 ≈ gm6·Cc / (2π [C1·C_L + Cc(C1 + C_L)]) ≈ gm6/(2π C_L) when Cc ≫ C1
  (C1 = Cgg6 + Cdb2 + Cdb4 + Cgd at node 1)
- RHP zero z = gm6/(2π Cc): without a nulling resistor need gm6 ≥ 10·gm1 for z ≥ 10·GBW; with
  Rz ≥ 1/gm6 (in series with Cc) the zero moves to the LHP/infinity
- PM ≈ 60°: p2 ≥ 2.2·GBW (with z ≥ 10·GBW) → Cc ≥ 0.22·C_L, gm6 ≥ 2.2·gm1·C_L/Cc
- A0 = [gm1/(gds2 + gds4)]·[gm6/(gds6 + gds7)]
- SR = min(I_tail/Cc, I6/(Cc + C_L))
- Systematic offset: keep (W/L)6/(W/L)4 = 2·(W/L)7/(W/L)5 - with gm/ID design: same current density
  ratios so V_GS6 = V_GS4

**Folded cascode:** GBW = gm1/(2π C_L); A0 = gm1·R_out with R_out ≈ (gm_c·ro_c·ro_x) ∥ (gm_c'·ro_c'·ro_y);
non-dominant pole at the folding node ≈ gm_c/(2π C_fold) - give the cascode devices low Cgg (short L,
moderate gm/ID) and the current sources low gm/ID.

**Comparators / latches:** regeneration time constant τ ≈ C_node/gm; size for gm at the latch's
operating current (high gm/ID ~ 10–15 for low power, lower for speed); input pair offset as above.

### A load that amplifies too

In a differential stage the load transistors carry the same current as the input pair. With their gates on the input as well (NMOS
and PMOS pair on the same signal) the current is used twice: gm is the sum of both, and at equal current the input noise voltage
falls by about √2, more where the load's own noise counted before. What it costs: V_GS of an NMOS and a PMOS and both tails have to fit under the lowest supply, so it needs moderate or weak
inversion at 1.2 V and below; the input capacitance is that of both pairs; the output level needs a common-mode loop. Check
the voltage left at every device at the lowest supply, cold, in ss.

## Noise

- Channel thermal noise: S_id = 4kT·γ·gm (A²/Hz). Input-referred S_v = 4kTγ/gm.
  γ ≈ 2/3 (long-channel strong inversion), ≈ n/2 ≈ 0.6–0.7 (weak inversion), 1–2 for short L.
  kT = 4.14×10⁻²¹ J at 300 K; e.g. gm = 1 mS, γ = 1 → 4.07 nV/√Hz.
- Thermal noise per current is lowest at high gm/ID: S_v·ID = 4kTγ/(gm/ID).
- Flicker noise is not in the tables: S_v ≈ K_f/(C_ox·W·L·f). It falls with gate area; PMOS is often
  lower. `point.py op` prints the noise at 1 kHz and 1 MHz (IHP); elsewhere use `.noise` in the PDK models.
- Sampling: kT/C, v_rms = √(kT/C) (1 pF → 64 µV).

## Switches

- Size by the resistance at the **worst signal level**, not at 0 or VDD: `point.py ron`. IHP LV, 2/0.13 NMOS with 4/0.13
  PMOS, both on: 2.35 kΩ at worst (level 0.60 V) at tt, 27 °C, 1.2 V, but 48 kΩ (level 0.54 V) at ss, −40 °C,
  1.08 V. A signal near VDD/2 at a low supply is the deciding case.
- A single NMOS or PMOS conducts only up to about VDD − V_th or down to |V_th|. Use both where the level is not known.
- Leakage off is largest hot at ff with the whole supply across the switch. Two switches in series with the middle node
  tied to a fixed level (T switch) take it away from the sensitive net.
- **Gate edges push small nodes beyond the supplies.** A fast edge on a gate couples through Cgd/Cgs into the node
  behind it; the smaller that node's capacitance, the larger the step. A node inside a series or T switch that
  is held at a supply is then pushed past it for a moment. This shows only in a transient run with every state change, read at
  every inner node, not in `.op`. What helps: slow the gate lines (a real resistor and a small MOS capacitor in the cell;
  a weak transistor as the resistor makes it worse, its channel charge couples too), and do not hold an inner node
  hard at the supply when the outer net may reach the other one.
- Check |V_GS|, |V_GD| and |V_DS| of every switch transistor during each change of state against the PDK's limits,
  at the highest supply, cold and hot, in ff, sf and fs.

## Mismatch

Pelgrom: σ(ΔVth) = A_VT/√(W·L), σ(Δβ/β) = A_β/√(W·L). The tables hold no mismatch data: take A_VT,
A_β from the PDK documentation or run Monte Carlo with the PDK's mismatch/statistical sections
(IHP `mos_tt_mismatch` / `mos_tt_stat`, SKY130 MC switches, GF180 `statistical`). For thin-oxide
130–180 nm devices A_VT is a few mV·µm; thick-oxide devices are worse.

`point.py mm` does this for one device (IHP). Its numbers, tt, 27 °C, 1000 random devices (sigma known to ±2 %):
lv_nmos 2/0.5 at 2 µA: 3.74 mV and 7.9 %; 8/0.5 at 8 µA: 1.99 mV and 4.3 %. Four times the area at one gm/ID halves both.

Current-mode accuracy (mirrors, DAC cells) favours low gm/ID; voltage-mode offset (input pairs) favours
high gm/ID (σ(Vos) from β mismatch ∝ (A_β/√WL)/(gm/ID)).

**Spread is not in the corners.** Cells that are equal within a thousandth at every corner can still differ by several per
cent from one to the next on a random chip. This hits circuits that turn a small device's V_th into a time or a level:
for a node that ramps through a threshold, σ(t)/t = σ(V_th)/ΔV, with ΔV the ramp from start to threshold. 5 mV over 0.4 V is
1.3 % for each cell, and errors of cells in a row add up. So run random devices as soon as the circuit works, before the corners
cost hours. What helps, in this order: let the same device do the work again instead of a row of equal ones (then its error is
common and one calibration takes it out), a larger ΔV, a larger area (four times the area for half the error).

## All sizes together: a search with simulated limits

Sized one device at a time, every device gets its own reserve, and the current pays for all of them. Once a block works, let a
program change all its sizes together. This way worked well for amplifiers of ten to twenty devices:

1. **Variables:** logarithms of every W, L, resistor and bias current that may move, matched devices as one variable. A step is then a
   per cent, for a wide device as for a narrow one.
2. **Numbers from simulation only.** For each variable one run a little off, at each condition: that gives the slope of the current and of
   every limit. Then a linear programme: least current, every limit held, no size by more than 10 to 20 % in one step. Simulate the
   result, and take new slopes there. Four or five steps are usually enough.
3. **One limit for each device,** not "the smallest V_DS − V_DSsat of all": the smallest of many jumps from device to device, and the
   search then stands still.
4. **The worst corners belong into the search.** A handful of corners chosen by feeling holds every limit there and can miss at others. So
   run the full set of conditions once with the start sizes, take the worst two of each limit into the search, search, run the full
   set again, and repeat until it brings nothing new.
5. **What a search with `.op` and AC does not see** has to be asked separately, or it gets worse unseen: damping and settling of a
   common-mode loop, supply rejection with mismatch, start-up. Put them in as limits if they can be simulated quickly; otherwise check them
   after each search.
6. **Matching costs area, not current.** Give every matched pair its offset as a limit, or the search shrinks it.
7. **Begin near a working point.** From far off every step repairs instead of saving.
8. **Read the prices.** The linear programme also says what each limit costs: per cent of current for one per cent of the limit. A dear
   limit that protects little is a question for whoever owns the specification.
9. Round the sizes at the end and simulate once more: rounding can cost a limit a per cent or two.

## Clocked comparators: the tie, the charge, the change of mode

- **Time of the answer.** A latch with the time constant tau answers after t0 + tau ln(V / |x|), x being the distance of the input from the tie. Every factor of 10 closer costs 2.3 tau more, so the peak is high and very narrow.
  A sweep with equal steps walks over it and reports a slowest answer that is several tau too short. Search it: sweep coarsely, sweep again round the slowest input with a quarter of the step, and go on until the slowest
  answer grows as the formula says. Then give the width of the inputs that need more time than there is; that width over the range of the input is the chance of no decision. Do it in the slowest corner, cold and at the lowest supply.
- **A time limit that pulls one side** has a tie of its own, where pull and input cancel, and it moves the decision, the more the earlier it comes (about the pull over gm, times exp(-t / tau)). At a tie either answer is right. What does harm is
  only that two users of the answer take it differently, for example the capacitors of a converter and its output. One latch, taken at the clock edge, for all of them costs less than a faster limit.
- **Charge.** A clocked comparator moves charge at its inputs when it starts and the opposite charge when it is reset. On a small sampling capacitor that is some mV. It cancels only if the same capacitor sees both.
  Where capacitors or comparators take turns, write down for every phase which capacitor is connected when each comparator starts and ends, and measure the input in mV at the moment of the decision against the same input in a quiet cycle.
  Look above all at the first cycle behind a change of mode: the line that chooses the timing of the new mode often comes after that cycle has begun.

## One run read, before many are counted

1. Read one run line by line: every node in every phase against what it should be. 2. Find the worst state by reasoning and list all states (sign, mode, which element has its turn, what came before); a fault that sits in one state is missed by
every corner that runs another one. 3. Then the corners that can hurt this state. 4. Random chips only for a spread that the block alone cannot give: n chips know a standard deviation to about 1 / sqrt(2 (n - 1)), 12 chips to 21 %, 50 to 10 %.

- Report margins and not yes or no: mV at each decision, ns from the latest answer to its deadline. A table of yes hides a circuit that is about to fail.
- A check looks to the end of the run, and everything that nobody sent is a fault. A check that ends where the expected part ends passes the unexpected.
- The first cycles of a bench are not at rest. Take the reference from a cycle that does not change any more when the quiet time in front is doubled.
- Two results for the same chip and input are not scatter: the decision was a tie, or one of the two benches looks at another moment than the circuit does.
- Before a long list, time one run with other settings side by side and compare every saved node. What costs time is the number of steps and of model evaluations, so the largest step; fewer saved signals usually save nothing.

## Corners and temperature (`pvt`)

At constant bias current (mirror-biased devices), from cold to hot: gm/ID falls (U_T rises), Vth falls
(≈ 0.7–1 mV/K in these tables), mobility falls. Net V_GS change depends on the inversion level: it
falls with temperature at gm/ID ≳ 8, rises at gm/ID ≲ 5, and is flat near the zero-TC point
(SKY130 nfet_01v8, L = 1 µm: gm/ID ≈ 6, ~0.05 mV/K). gm/gds and fT change a few % to tens of %. Use the worst corner for each spec:
headroom/V_GS at ss/lo/−40 °C, gm and GBW at hot (and ss for fT), leakage at ff/125 °C. SKY130 corner
tables understate the binned-library spread (see SKILL.md).

## Worked example (verified in ngspice, 2026-12-20)

**Spec:** IHP SG13G2 LV, VDD 1.2 V, 5T OTA, C_L = 1 pF, GBW = 20 MHz, A0 ≥ 30 dB.

1. gm1 = 2π·20 MHz·1 pF = 126 µS.
2. `gmid.py sweep ihp lv_nmos --gmid 15 --gm 126u`: NMOS input gm/gds only 26 at L = 0.5, 33 at L = 1
   → A0 would stay below 30 dB. `sweep ihp lv_pmos --gmid 15`: PMOS gm/gds = 118 at L = 0.5
   → **PMOS input pair**, NMOS mirror.
3. Input pair: `op ihp lv_pmos --L 0.5 --gmid 15 --gm 126u` → W = 9.10 µm, ID = 8.4 µA,
   gds = 1.07 µS, |V_GS| = 0.448 V, Cgg = 36 fF.
4. Mirror: `op ihp lv_nmos --L 2 --gmid 10 --id 8.4u` → W = 3.025 µm, gds = 2.10 µS, V_GS = 0.387 V.
5. Tail: `op ihp lv_pmos --L 1 --gmid 10 --id 16.8u` → W = 12.395 µm, VDSsat = 0.185 V.
6. Prediction: A0 = 126/(1.07 + 2.10) = 39.7 (32.0 dB); GBW = 20.0 MHz (C_L only).
   Input pair bulk tied to the tail node (own n-well) so V_SB = 0 as in the tables.

**Simulation (IHP models, tt, 27 °C, V_CM = 0.45 V):**

| | Table | ngspice | Note |
|---|---|---|---|
| ID per side | 8.40 µA | 8.17 µA | tail mirror V_SD 0.30 V vs 0.52 V in the diode |
| gm1 | 126 µS | 122.4 µS | follows ID; gm/ID on target |
| gds2 | 1.07 µS | 1.25 µS | V_SD = 0.50 V (table 0.6 V) |
| gds4 | 2.10 µS | 2.59 µS | V_DS = 0.40 V (table 0.6 V) |
| A0 | 32.0 dB | 29.9 dB | from the gds increase |
| GBW | 20.0 MHz | 18.7 MHz | lower gm + ~35 fF output parasitics |
| PM | ~85° | 87.3° | mirror pole far above GBW |

The gds can be had right before the circuit is built (`point.py`, 2026-12-30): `op lv_pmos --W 9.1 --L 0.5 --id 8.17u
--vds 0.5` gives 1.256 µS, `op lv_nmos --W 3.025 --L 2 --id 8.17u --vds 0.4` gives 2.585 µS and gm1 = 122.5 µS,
so A0 = 122.5/(1.256 + 2.585) = 31.9 = 30.1 dB, against 29.9 dB simulated and 32.0 dB from the tables alone.

Lesson: gm/ID-based gm and currents land within ~3 %; gds at V_DS below VDD/2 costs ~2 dB here.
Fix: L = 1 µm input or a longer mirror for gain margin, and gm1 ≈ 5–10 % above the GBW target to
cover output parasitics; then re-simulate.
