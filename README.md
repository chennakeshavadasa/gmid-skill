# gm/ID design skill for open-source PDKs

An [Agent Skill](https://agentskills.io) that lets an AI agent size MOSFETs with the gm/ID method in
**IHP SG13G2**, **SKY130A** and **GF180MCU-D**. It is built from pre-simulated lookup tables and a small Python tool. Works with
any agent that loads `SKILL.md` skills (Claude Code, Gemini CLI and others), and with any other agent
that can read a file and run Python.

The tables are the data behind the interactive **[gm/ID Explorer](https://nithinpuru.github.io/gmid/)**:
21 devices, each simulated at 27 process / supply / temperature conditions.

```text
$ python3 skills/gmid-design/scripts/gmid.py op ihp lv_nmos --L 0.5 --gmid 15 --id 20u
# IHP SG13G2 sg13_lv_nmos (LV NMOS, LV core, 1.2 V)  corner tt  VDD 1.2 V (nom)  T 27 C  |VDS| 0.6 V ...
  id_w_uA_um     3.2545
  gm_gds         26.442
  ft_Hz          2.18GHz
  VGS            0.34213
  VDSsat         0.1386
  W_um           6.1454
  gm_S           300uS
  ro_ohm         88.1kohm
  Cgg_F          21.9fF
  ...
```

## Install

The skill is the folder [`skills/gmid-design/`](skills/gmid-design). It needs Python 3.8+ and numpy.

| Agent | Command |
|---|---|
| Gemini CLI | `gemini skills install https://github.com/chennakeshavadasa/gmid-skill.git --path skills/gmid-design` |
| Claude Code | `git clone https://github.com/chennakeshavadasa/gmid-skill.git && cp -r gmid-skill/skills/gmid-design ~/.claude/skills/` |
| Tools that read `~/.agents/skills/` | `git clone https://github.com/chennakeshavadasa/gmid-skill.git && cp -r gmid-skill/skills/gmid-design ~/.agents/skills/` |
| Many agents at once | `npx skills add chennakeshavadasa/gmid-skill` ([skills CLI](https://github.com/vercel-labs/skills)) |
| Project-scoped (shared with a team) | copy the folder to `.agents/skills/` (or `.claude/skills/`, `.gemini/skills/`) in your repo |
| Agents without skill support (API agents, cloud sandboxes) | clone the repo and tell the agent: *"Before sizing transistors, read `skills/gmid-design/SKILL.md` and follow it."* [`AGENTS.md`](AGENTS.md) says the same for agents that read it. |

Then ask the agent for a design, for example *"Size a 5-transistor OTA in IHP SG13G2: GBW 20 MHz into
1 pF, gain above 30 dB, 1.2 V supply."*

## What the agent gets

- **`SKILL.md`**: what the tables contain and under which conditions, the commands, an 8-step sizing
  procedure, starting gm/ID per device role, the limits of the data, and how to report results.
- **`scripts/gmid.py`**: a command-line tool and Python library that interpolates the tables. It covers operating
  points at a gm/ID, L sweeps, choosing L for gain and fT, sizing from ID or gm, all 27 PVT conditions
  for a fixed design, bias-voltage lookups, device comparison and datasheet figures. Add `--json` for
  machine-readable output.
- **`references/methodology.md`**: sizing recipes (5T OTA, Miller two-stage, folded cascode,
  mirrors, followers, noise, mismatch), a search over all sizes at once, and a worked example checked in simulation.
- **`references/pdks.md`**: netlist syntax, corner names and op-point vector names for ngspice and
  xschem in each PDK, so the agent can verify its design in simulation; ngspice settings for transient
  runs that report false currents or stop with "timestep too small".
- **`data/`**: the tables (14 MB). **`scripts/update_data.py`** refreshes them from the site;
  **`scripts/selftest.py`** checks the decoding.

## Conditions and accuracy

Each table holds one transistor: W = 5 µm, nf = 1, V_SB = 0, |V_DS| = VDD/2, with V_GS swept from 0 to VDD.
That gives corners tt/ss/ff × supply 0.9/1.0/1.1 × VDD × −40/27/125 °C. Capacitances are total terminal
capacitances from AC solves, including overlap.

| Check | Result |
|---|---|
| Tables vs the site's unquantised datasheet figures (`selftest.py`, 1260 figures) | all within 0.6 % |
| IHP and GF180 tables vs ngspice on the PDK model libraries | within 0.03 % DC, ~1 mV in tt/ss/ff |
| SKY130 tables vs the continuous models (`libs.tech/combined`, xschem's default) | within 0.1 mV in tt/ss/ff |
| Cgg and Cgd vs AC simulation, all three PDKs | within 0.3 % |
| IHP 5T OTA sized with the skill, then simulated | gm within 3 %; gain 29.9 dB vs 32.0 dB predicted |
| `point.py` (ngspice at one bias point) vs the tables, 4 IHP devices × 3 corners | within 0.2 % |

The OTA gain was 2 dB short because output conductance is only tabulated at V_DS = VDD/2, so the skill
tells the agent to keep 2–3 dB of gain margin, or to simulate the two output devices at their real V_DS with
`scripts/point.py` (30.1 dB predicted then). That script also gives switch resistance, noise, mismatch, the corners sf and fs,
body effect and Cdb for IHP SG13G2; it needs ngspice and the PDK. The other limits are also listed in `SKILL.md` and labelled there as
"table prediction until simulated": body effect, other V_DS values, layout effects, noise and mismatch, and the wider
corner spread of SKY130's older binned library.

## Source of the data

The tables are generated by `gmid/characterise.py` in
[NithinPuru/nithinpuru.github.io](https://github.com/NithinPuru/nithinpuru.github.io) and served at
`https://nithinpuru.github.io/gmid/data/`. To update, run
`python3 skills/gmid-design/scripts/update_data.py` and then `python3 skills/gmid-design/scripts/selftest.py`.

Older gm/ID repositories (`gmid-hub`, `gmid_SKY130`, `gmid_IHP130`, `gmid_GF180MCUD`) hold an earlier
dataset with known errors and are superseded by this data. See `references/pdks.md`.

## License

[Apache-2.0](LICENSE)
