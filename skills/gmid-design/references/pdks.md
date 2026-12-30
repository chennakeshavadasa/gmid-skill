# PDK notes: netlists, corners, op-point names

Syntax below was run in ngspice on 2026-12-20 (host ngspice-46 for IHP/SKY130, IIC-OSIC-TOOLS
ngspice-47 for GF180). `$PDK_ROOT` = folder holding `sky130A/`, `ihp-sg13g2/`, `gf180mcuD/`
(IIC-OSIC-TOOLS: `/foss/pdks`; ciel/volare default: `~/.ciel` or `~/.volare`).

Op-point capacitances reported by the models (`[cgg]`, `[cgs]`, `[cgd]`) leave out overlap/fringe
parts; the gm/ID tables' caps are total terminal caps from AC solves (match an AC gate/drain
excitation to < 0.5 %). Example, SKY130 nfet_01v8 W/L = 5/0.5, V_GS 0.75 V, V_DS 0.9 V: op `[cgg]`
13.1 fF vs AC 15.5 fF; op `[cgd]` 0.018 fF vs AC 1.21 fF. Never use op `[cgd]` for Miller estimates;
measure caps with AC (excite one terminal, read imag(I_gate)/ω) or use the tables.

## IHP SG13G2 (PSP 103.8 via OSDI)

```spice
* .spiceinit (needed once per run directory unless the PDK's own is used):
*   osdi '$PDK_ROOT/ihp-sg13g2/libs.tech/ngspice/osdi/psp103.osdi'
.lib $PDK_ROOT/ihp-sg13g2/libs.tech/ngspice/models/cornerMOSlv.lib mos_tt   ; LV devices
.lib $PDK_ROOT/ihp-sg13g2/libs.tech/ngspice/models/cornerMOShv.lib mos_tt   ; HV devices
XM1 d g s b sg13_lv_nmos w=5u l=0.5u ng=1 m=1        ; ng = number of gate fingers
XM2 d g s b sg13_lv_pmos w=5u l=0.5u ng=1 m=1
```
- Corners: `mos_tt mos_ss mos_ff mos_sf mos_fs`, Monte Carlo `mos_tt_stat`, mismatch only `mos_*_mismatch`.
- **Mismatch needs two things:** the section `mos_*_mismatch` *and* `mm_ok=1` on every transistor
  (`XM1 d g s b sg13_lv_nmos w=5u l=0.5u ng=1 m=1 mm_ok=1`). Without `mm_ok=1` the default is 0: all devices are alike
  and ngspice gives no warning (seen on 2026-12-30). So check that the spread of a Monte Carlo run is not zero. Set the
  seed with `setseed N` in `.spiceinit`; every instance in one netlist draws its own values, so N devices in one
  `.op` replace N runs.
- Op vectors: `@n.xm1.nsg13_lv_nmos[ids]` `[gm]` `[gds]` `[gmb]` `[vth]` `[vdss]` (PSP names: `ids`, `vdss`, `gmb`).
- Xschem symbols: `sg13g2_pr/sg13_lv_nmos.sym` etc.; parameters `w`, `l`, `ng`, `m`.
- Devices: LV (1.2 V nominal; thin oxide) L_min 0.13 µm; HV (3.3 V; thick oxide) NMOS L_min 0.45 µm,
  PMOS L_min 0.40 µm.
- LV PMOS has ~4× the gm/gds of LV NMOS at equal L and gm/ID: prefer PMOS where gain matters.

## SKY130A (BSIM4)

```spice
.lib $PDK_ROOT/sky130A/libs.tech/combined/sky130.lib.spice tt   ; xschem default = the tables' models
XM1 d g s b sky130_fd_pr__nfet_01v8 L=0.5 W=5 nf=1   ; W, L in um (the library sets scale=1u)
XM2 d g s b sky130_fd_pr__pfet_01v8 L=0.5 W=5 nf=1
```
- Corners: `tt ss ff sf fs` (the library also has `ll hh hl lh` and `*_mm` mismatch variants; `mc`).
- Op vectors: `@m.xm1.msky130_fd_pr__nfet_01v8[id]` `[gm]` `[gds]` `[gmbs]` `[vth]` `[vdsat]`.
- Xschem: `sky130_fd_pr/nfet_01v8.sym` (4 terminals) or `nfet3_01v8.sym` (bulk on a property);
  parameters `W`, `L`, `nf`, `mult`. The sky130A `xschemrc` sets `SKYWATER_MODELS` to
  `libs.tech/combined` (open_pdks installs both sets).
- Two model sets: `libs.tech/combined` = SkyWater's continuous models (default; the tables match it
  within 0.1 mV in tt/ss/ff) and `libs.tech/ngspice` = the older binned models. Binned vs tables: tt
  within ~1 % (ID/W, gm/ID 5–25; up to 2.5 % ID/W at V_GS = VDD); wider ss/ff: V_GS spread ss↔ff at
  1 µA/µm, L = 1 µm: nfet_01v8 46 mV (binned) vs 34 mV, pfet_01v8 76 mV vs 28 mV.
- Device ids in the tables drop the `sky130_fd_pr__` prefix (`nfet_01v8`, `pfet_01v8_lvt`, ...).

## GF180MCU-D (BSIM4, binned)

```spice
.include $PDK_ROOT/gf180mcuD/libs.tech/ngspice/design.ngspice
.lib $PDK_ROOT/gf180mcuD/libs.tech/ngspice/sm141064.ngspice typical
XM1 d g s b nfet_03v3 W=5u L=0.5u nf=1
XM2 d g s b pfet_03v3 W=5u L=0.5u nf=1
```
- Corners: `typical ff ss fs sf`, Monte Carlo `statistical`. The 5 V/6 V devices take their corner
  shift from `.param` lines in each corner section (their `.lib` calls name the `_t` models), so the
  corners do apply to them.
- Op vectors: `@m.xm1.m0[id]` `[gm]` `[gds]` `[gmbs]` `[vth]` `[vdsat]`.
- Xschem: `symbols/nfet_03v3.sym`, `pfet_03v3.sym`, `nfet_06v0.sym`, `*_dss.sym`; parameters `W`, `L`, `nf`, `m`.
- DSS (drain-silicide-blocked, ESD/HV-robust) devices: tables include the SAB series resistors
  (gm, gds, gmb referred to the external terminals; VDSsat includes the I·R drop).
- Tnom 25 °C in the models (tables still at −40/27/125 °C).

## Transient runs in ngspice: false currents and stops

Run in ngspice-47 with the IHP models on 2026-12-30; the settings are the simulator's, so they hold for every PDK.

**`method=trap` can report currents that do not exist.** After a step, the current of a capacitance keeps changing its
sign at every time step and never dies out. Voltages and charge stay right, so nothing looks wrong until a current is
read at one point in time. `sg13_lv_nmos` 10/10 as a gate capacitance, step 0.3 V to 0.9 V in 0.1 ns, read 1 µs later:

| `.options` | last point | point before | charge |
|---|---|---|---|
| `method=trap` | −509 µA | +509 µA | 0.675 pC |
| `method=trap xmu=0.49` | −41 µA | +43 µA | 0.689 pC |
| `method=trap xmu=0.45` | 6.1 nA | 9.8 nA | 0.676 pC |
| `method=gear` | 7.8 nA | 7.8 nA | 0.678 pC (true value: 7.8 nA of gate leakage) |

So: `method=gear` for supply currents, leakage and power; or `trap` with `xmu=0.45`; or an average over whole periods.
Test: read the last two points. If they have opposite signs, it is this.

**"Timestep too small" at a circuit that snaps** (start circuit of a self-biased reference, Schmitt trigger, latch at its
switching point). The device that the message names is often not the cause: it is only the one that failed the last test.
In the order in which it is worth trying:

1. Take blocks out that the question does not need, and give the snapping circuit a run of its own.
2. `method=trap xmu=0.45 trtol=1 itl4=400 abstol=1e-13 cshunt=2e-16`. Measured on a self-biased reference that stops and
   is started again by its start circuit: 10 of 12 runs over six corners went through at the first try, where `gear` had
   stopped at both corners tried, with `cshunt` too. `cshunt` puts 0.2 fF from every node to ground: small against any
   real wire, but check it against your smallest node.
3. Add a largest step to `tran` (`tran 1n 400u 0 0.2u`) together with `klu`. In a slow stretch the solver lets its step
   grow to microseconds and then meets the snap with it; short steps from the start avoid that. On the corners that had
   stopped with every setting of step 2, 9 of 10 runs went through this way.
4. If one corner still stops, change `cshunt` (none, 1e-16, 5e-16, 1e-15) and the largest step (0.1u). Which pair works is
   luck, so let the program hold them as a list, try them in turn, and print which one it took.

Did not help there: `klu` alone, larger `gmin`, `itl4` alone, looser `abstol`. `trtol=1` alone went through but took many
times longer. Compare one corner that passes with both methods before you trust the new setting.

**`klu` or the default solver?** In the same circuit (some hundred transistors) `klu` was about 5 times faster in the runs
that snap, yet a long run of milliseconds with many blocks stood still at its first microseconds with it and went through
with the default solver. So choose per kind of run, not once for the project, and watch the simulated time, not only that
the process is alive.

## Manufacturing grid

5 nm in all three (tech LEF `MANUFACTURINGGRID 0.005` in IHP, SKY130 and GF180MCU-D). Round W and L to multiples of 0.005 µm; with nf fingers, W/nf must also be on grid.

## Running the checks

- Any ngspice ≥ 42 with the PDK installed (open_pdks via `ciel`/`volare`, default `~/.ciel` or
  `~/.volare`). IHP needs the PSP OSDI module: `.spiceinit` line `osdi <PDK_ROOT>/ihp-sg13g2/libs.tech/ngspice/osdi/psp103.osdi`.
- All three PDKs ship in the IIC-OSIC-TOOLS container (`/foss/pdks`); batch run:
  `docker run --rm -v $PWD:/w -w /w hpretl/iic-osic-tools:latest --skip bash -c 'ngspice -b tb.sp'`
  (podman: add `--userns=keep-id` and `:Z` on the volume).
- Single-device checks take seconds on one core; keep `set num_threads=1` in `.spiceinit` when running
  many in parallel.

## Older gm/ID data repositories - do not use for sizing

`chennakeshavadasa/gmid-hub` (now redirects to the gm/ID Explorer), `gmid_SKY130`, `gmid_IHP130` and
`Low-Power-Circuits-IoT-Systems-Group/gmid_GF180MCUD` hold an earlier dataset (W = 2-3 µm, tt only,
op-point caps without overlap, so fT is overstated and Cgd understated). Known data errors (checked
2026-12-20; benches fixed and READMEs warn, data not regenerated):
- SKY130: all data at the **ff** corner (nfet_01v8 2/1 µm, 2 µA: V_GS 0.6375 V = ff; tt 0.6566 V).
- IHP: HV files 01/02 at L = 0.13/0.25 µm, below HV L_min (0.45/0.40 µm); LV run at V_DS 0.825 V.
- GF180: PMOS 6 V data is an NMOS (wrong symbol in the bench); `nfet_06v0_dss` at V_DS 1.65 V.
