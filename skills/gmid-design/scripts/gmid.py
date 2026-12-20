#!/usr/bin/env python3
"""gm/ID lookup and sizing for the open PDKs of the gm/ID Explorer
(https://nithinpuru.github.io/gmid/): IHP SG13G2, SKY130A, GF180MCU-D.

Data: ../data (a copy of https://nithinpuru.github.io/gmid/data/, refreshed by
update_data.py). Each table is one device at one PVT condition, simulated with
ngspice: one transistor, W = 5 um, nf = 1, V_SB = 0, V_DS = VDD/2,
V_GS swept 0..VDD in VDD_nom/150 steps. PMOS values are magnitudes.

Use as a CLI (python3 gmid.py -h) or import it (from gmid import *).

Units used everywhere in this file
  L, W          um            ID/W         uA/um  (= A/m)
  gm/ID         1/V           Cgg/W        fF/um
  fT            Hz (CLI shows GHz)           voltages V (magnitudes for PMOS)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("GMID_DATA", os.path.join(os.path.dirname(HERE), "data"))
SITE = "https://nithinpuru.github.io/gmid/"
TWO_PI = 2 * math.pi

PDK_ALIASES = {
    "ihp": "ihp-sg13g2", "sg13g2": "ihp-sg13g2", "ihp130": "ihp-sg13g2", "ihp-sg13g2": "ihp-sg13g2",
    "sky130": "sky130a", "sky130a": "sky130a", "sky": "sky130a",
    "gf180": "gf180mcu-d", "gf180mcu": "gf180mcu-d", "gf180mcud": "gf180mcu-d", "gf180mcu-d": "gf180mcu-d",
    "gf": "gf180mcu-d",
}
SUPPLY_ALIASES = {"lo": "lo", "low": "lo", "0.9": "lo", "nom": "nom", "1.0": "nom", "1": "nom",
                  "hi": "hi", "high": "hi", "1.1": "hi"}


class GmidError(ValueError):
    pass


# ── manifest and device lookup ───────────────────────────────────────────────
@lru_cache(maxsize=None)
def manifest() -> dict:
    p = os.path.join(DATA, "manifest.json")
    if not os.path.isfile(p):
        raise GmidError("no data at %s; run scripts/update_data.py" % DATA)
    with open(p) as f:
        return json.load(f)


def norm_pdk(pdk: str) -> str:
    k = pdk.strip().lower().replace("_", "-")
    if k in PDK_ALIASES:
        return PDK_ALIASES[k]
    k2 = k.replace("-", "")
    for a, v in PDK_ALIASES.items():
        if a.replace("-", "") == k2:
            return v
    raise GmidError("unknown PDK %r; choose from %s" % (pdk, ", ".join(manifest()["pdks"])))


def devices(pdk: str) -> list[dict]:
    return manifest()["pdks"][norm_pdk(pdk)]["devices"]


def device(pdk: str, dev: str) -> dict:
    """Find a device by id; accepts full model names (sky130_fd_pr__nfet_01v8) and
    unique fragments (lv_nmos, hv_pmos, nfet_03v3_dss)."""
    pid = norm_pdk(pdk)
    devs = devices(pid)
    k = dev.strip().lower().replace("sky130_fd_pr__", "")
    for d in devs:
        if d["id"] == k:
            return d
    hits = [d for d in devs if k in d["id"]]
    if len(hits) == 1:
        return hits[0]
    # 'nfet_03v3' is a substring of 'nfet_03v3_dss': prefer the exact-prefix non-dss one
    exact = [d for d in hits if d["id"].startswith(k) and not d["dss"]]
    if len(exact) == 1 and not k.endswith("dss"):
        return exact[0]
    raise GmidError("device %r %s in %s; devices: %s" % (
        dev, "is ambiguous" if hits else "not found", pid, ", ".join(d["id"] for d in devs)))


def norm_supply(s) -> str:
    k = str(s).strip().lower()
    if k not in SUPPLY_ALIASES:
        raise GmidError("supply must be lo / nom / hi (0.9 / 1.0 / 1.1 x VDD_nom)")
    return SUPPLY_ALIASES[k]


def norm_temp(t) -> int:
    t = int(round(float(t)))
    if t not in manifest()["temps"]:
        raise GmidError("temperature must be one of %s C (no interpolation in T)" % manifest()["temps"])
    return t


def temp_tag(t: int) -> str:
    return ("m%d" % -t) if t < 0 else str(t)


# ── one table: device at one PVT condition ───────────────────────────────────
QNAMES = ("lidw", "gmid", "lgain", "lcgg", "cgdr", "cgsr", "vdsat", "gmbr")
LOGQ = {"lidw", "lgain", "lcgg"}       # stored as log10


@dataclass
class Table:
    pdk: str
    dev: dict
    corner: str
    supply: str
    temp: int
    L: np.ndarray                  # (nL,) um
    vgs: np.ndarray                # (n,)  V, |V_GS|
    q: dict                        # name -> (nL, n) stored domain, NaN where invalid
    vth: np.ndarray                # (nL,) V, |V_th| at the bias point
    step: float = 0.0
    vdd: float = 0.0               # actual supply of this condition
    vds: float = 0.0               # |V_DS| used = vdd / 2

    @property
    def label(self) -> str:
        return "%s %s %s/%s/%dC" % (self.pdk, self.dev["id"], self.corner, self.supply, self.temp)


@lru_cache(maxsize=256)
def load(pdk: str, dev: str, corner: str = "tt", supply: str = "nom", temp=27) -> Table:
    pid = norm_pdk(pdk)
    d = device(pid, dev)
    corner = corner.lower()
    if corner not in manifest()["corners"]:
        raise GmidError("corner must be one of %s" % manifest()["corners"])
    supply, temp = norm_supply(supply), norm_temp(temp)
    fac = dict(manifest()["supplies"])[supply]
    n = int(round(manifest()["method"]["steps_nom"] * fac)) + 1
    nL = len(d["L"])
    path = os.path.join(DATA, pid, d["id"], "%s-%s-%s.bin" % (corner, supply, temp_tag(temp)))
    raw = open(path, "rb").read()
    nq = len(manifest()["quant"])
    exp = nL * nq * n * 2 + nL * 4
    if len(raw) != exp:
        raise GmidError("%s: %d bytes, expected %d" % (path, len(raw), exp))
    u = np.frombuffer(raw, dtype="<u2", count=nL * nq * n).reshape(nL, nq, n)
    vth = np.frombuffer(raw, dtype="<f4", offset=nL * nq * n * 2, count=nL).astype(float)
    q = {}
    for j, (name, lo, hi) in enumerate(manifest()["quant"]):
        v = lo + u[:, j, :].astype(float) / 65534.0 * (hi - lo)
        v[u[:, j, :] == 65535] = np.nan
        q[name] = v
    step = d["step"]
    vdd = (n - 1) * step
    return Table(pid, d, corner, supply, temp, np.array(d["L"], float), np.arange(n) * step, q, vth,
                 step=step, vdd=vdd, vds=vdd / 2)


# ── operating point ──────────────────────────────────────────────────────────
@dataclass
class OP:
    """One bias point per unit width, optionally scaled to a width W."""
    table: Table
    L: float
    gmid: float          # 1/V
    idw: float           # uA/um
    gain: float          # gm/gds
    cggw: float          # fF/um
    cgdr: float
    cgsr: float
    vdsat: float         # V
    gmbr: float
    vgs: float           # V
    vth: float           # V
    interpolated_L: bool = False
    W: float | None = None
    notes: list = field(default_factory=list)

    # derived, per um of width
    @property
    def gmw(self):  return self.gmid * self.idw          # uS/um
    @property
    def gdsw(self): return self.gmw / self.gain           # uS/um
    @property
    def ft(self):   return self.gmw * 1e-6 / (TWO_PI * self.cggw * 1e-15)   # Hz
    @property
    def vov(self):  return self.vgs - self.vth
    @property
    def va(self):   return self.gain / self.gmid           # ID/gds, V
    @property
    def vstar(self): return 2.0 / self.gmid               # "V*" = 2 ID/gm

    def sized(self, W: float) -> "OP":
        o = OP(**{k: getattr(self, k) for k in self.__dataclass_fields__})
        o.W = W
        o.notes = list(self.notes)
        return o

    def as_dict(self) -> dict:
        t = self.table
        r = dict(pdk=t.pdk, device=t.dev["id"], pol=t.dev["pol"], corner=t.corner, supply=t.supply,
                 temp_C=t.temp, VDD=round(t.vdd, 4), VDS=round(t.vds, 4), L_um=self.L,
                 L_interpolated=self.interpolated_L,
                 gm_id=self.gmid, id_w_uA_um=self.idw, gm_gds=self.gain, ft_Hz=self.ft,
                 cgg_w_fF_um=self.cggw, cgs_cgg=self.cgsr, cgd_cgg=self.cgdr,
                 VGS=self.vgs, Vth=self.vth, Vov=self.vov, VDSsat=self.vdsat, gmb_gm=self.gmbr,
                 VA_V=self.va, Vstar=self.vstar)
        if self.W is not None:
            W = self.W
            r.update(W_um=W, ID_A=self.idw * W * 1e-6, gm_S=self.gmw * W * 1e-6,
                     gds_S=self.gdsw * W * 1e-6, ro_ohm=1.0 / (self.gdsw * W * 1e-6),
                     gmb_S=self.gmbr * self.gmw * W * 1e-6,
                     Cgg_F=self.cggw * W * 1e-15, Cgs_F=self.cgsr * self.cggw * W * 1e-15,
                     Cgd_F=self.cgdr * self.cggw * W * 1e-15)
        if self.notes:
            r["notes"] = self.notes
        return r


def _vec_at(t: Table, i: int, x: float) -> dict:
    """Stored-domain quantities of length index i at fractional sweep index x."""
    k = int(math.floor(x))
    k = min(max(k, 0), len(t.vgs) - 2)
    f = x - k
    out = {}
    for name in QNAMES:
        a, b = t.q[name][i, k], t.q[name][i, k + 1]
        out[name] = a * (1 - f) + b * f
    out["vgs"] = x * t.step
    out["vth"] = t.vth[i]
    return out


def _x_at_gmid(t: Table, i: int, target: float) -> float:
    """Fractional index where gm/ID = target on the strong-inversion branch
    (from the gm/ID peak up to VDD)."""
    g = t.q["gmid"][i]
    ok = np.isfinite(g)
    if not ok.any():
        raise GmidError("%s L=%g: no valid data" % (t.label, t.L[i]))
    k0 = int(np.nanargmax(np.where(ok, g, -1)))
    peak = g[k0]
    if target > peak:
        raise GmidError("gm/ID = %.3g is above the peak %.3g of %s at L=%g um (weak-inversion limit)"
                        % (target, peak, t.label, t.L[i]))
    gg = g[k0:]
    idx = np.arange(k0, len(g))
    m = np.isfinite(gg)
    gg, idx = gg[m], idx[m]
    if target < gg.min():
        raise GmidError("gm/ID = %.3g is below the minimum %.3g of %s at L=%g um (V_GS would exceed VDD=%.3g V)"
                        % (target, gg.min(), t.label, t.L[i], t.vdd))
    j = int(np.where(gg <= target)[0][0])
    if j == 0:
        return float(idx[0])
    a, b = gg[j - 1], gg[j]
    return float(idx[j - 1] + (a - target) / (a - b) * (idx[j] - idx[j - 1]))


def _x_at(t: Table, i: int, name: str, target: float) -> float:
    """Fractional index where stored quantity `name` (monotonic rising with V_GS,
    e.g. lidw) first reaches target."""
    v = t.q[name][i]
    idx = np.where(np.isfinite(v))[0]
    vv = v[idx]
    if not len(vv) or target < vv[0] or target > np.nanmax(vv):
        lo = vv[0] if len(vv) else float("nan")
        raise GmidError("%s L=%g: %s=%.4g outside the table range [%.4g, %.4g]" % (
            t.label, t.L[i], name, target, lo, np.nanmax(vv) if len(vv) else float("nan")))
    j = int(np.where(vv >= target)[0][0])
    if j == 0:
        return float(idx[0])
    a, b = vv[j - 1], vv[j]
    return float(idx[j - 1] + (target - a) / (b - a) * (idx[j] - idx[j - 1]))


def _op_from_vec(t: Table, L: float, v: dict, interp: bool) -> OP:
    o = OP(t, L, gmid=v["gmid"], idw=10 ** v["lidw"], gain=10 ** v["lgain"], cggw=10 ** v["lcgg"],
           cgdr=v["cgdr"], cgsr=v["cgsr"], vdsat=v["vdsat"], gmbr=v["gmbr"], vgs=v["vgs"],
           vth=v["vth"], interpolated_L=interp)
    if any(not np.isfinite(x) for x in (o.gmid, o.idw, o.gain, o.cggw)):
        raise GmidError("%s L=%g: no valid data at this bias" % (t.label, L))
    return o


def resolve_L(t: Table, L) -> float:
    if isinstance(L, str):
        s = L.strip().lower().rstrip("u").rstrip("µ")
        if s in ("min", "lmin"):
            return float(t.L[0])
        if s == "max":
            return float(t.L[-1])
        L = float(s)
    L = float(L)
    if L < t.L[0] * (1 - 1e-9) or L > t.L[-1] * (1 + 1e-9):
        raise GmidError("L=%g um outside the table (%g..%g um) of %s" % (L, t.L[0], t.L[-1], t.dev["id"]))
    return L


def _bracket(t: Table, L: float):
    """(i, j, w): grid indices and log-L weight of j; i == j when L is on the grid."""
    hit = np.where(np.isclose(t.L, L, rtol=1e-6))[0]
    if len(hit):
        return int(hit[0]), int(hit[0]), 0.0
    j = int(np.searchsorted(t.L, L))
    i = j - 1
    w = (math.log(L) - math.log(t.L[i])) / (math.log(t.L[j]) - math.log(t.L[i]))
    return i, j, w


def _blend(va: dict, vb: dict, w: float) -> dict:
    return {k: va[k] * (1 - w) + vb[k] * w for k in va}


def at_gmid(t: Table, L, gmid: float) -> OP:
    """Operating point at a target gm/ID (strong-inversion side of the peak).
    Between grid lengths, the quantities at that gm/ID are interpolated in log(L)."""
    L = resolve_L(t, L)
    i, j, w = _bracket(t, L)
    va = _vec_at(t, i, _x_at_gmid(t, i, gmid))
    if i == j:
        return _finish(_op_from_vec(t, L, va, False), t, i)
    vb = _vec_at(t, j, _x_at_gmid(t, j, gmid))
    o = _op_from_vec(t, L, _blend(va, vb, w), True)
    o.gmid = gmid
    o.notes.append("L between grid points %g and %g um: log-L interpolation, re-check in simulation"
                   % (t.L[i], t.L[j]))
    return _finish(o, t, i)


def at_vgs(t: Table, L, vgs: float) -> OP:
    L = resolve_L(t, L)
    if not 0 <= vgs <= t.vgs[-1]:
        raise GmidError("|V_GS|=%g outside 0..%g V" % (vgs, t.vgs[-1]))
    x = vgs / t.step
    i, j, w = _bracket(t, L)
    va = _vec_at(t, i, x)
    if i == j:
        return _finish(_op_from_vec(t, L, va, False), t, i)
    o = _op_from_vec(t, L, _blend(va, _vec_at(t, j, x), w), True)
    o.notes.append("L interpolated in log(L) between %g and %g um" % (t.L[i], t.L[j]))
    return _finish(o, t, i)


def at_idw(t: Table, L, idw: float) -> OP:
    """Operating point at a current density ID/W (uA/um): what a current-biased
    device does when the process, supply or temperature changes."""
    L = resolve_L(t, L)
    target = math.log10(idw)
    i, j, w = _bracket(t, L)
    va = _vec_at(t, i, _x_at(t, i, "lidw", target))
    if i == j:
        return _finish(_op_from_vec(t, L, va, False), t, i)
    o = _op_from_vec(t, L, _blend(va, _vec_at(t, j, _x_at(t, j, "lidw", target)), w), True)
    o.idw = idw
    o.notes.append("L interpolated in log(L) between %g and %g um" % (t.L[i], t.L[j]))
    return _finish(o, t, i)


def _finish(o: OP, t: Table, i: int) -> OP:
    g = t.q["gmid"][i]
    peak = float(np.nanmax(g))
    if o.gmid > 0.9 * peak:
        o.notes.append("gm/ID %.1f is within 10%% of the weak-inversion peak %.1f: ID/W and V_GS are very "
                       "sensitive here; mismatch and corners spread widely" % (o.gmid, peak))
    if o.vdsat > t.vds:
        o.notes.append("VDSsat %.3f V > table V_DS %.3f V: the device was in triode at this bias"
                       % (o.vdsat, t.vds))
    if t.dev["dss"]:
        o.notes.append("DSS device: gm, gds, gmb include the drain/source SAB resistors")
    return o


def size(o: OP, ID: float | None = None, gm: float | None = None, W: float | None = None) -> OP:
    """Scale an operating point to a width set by ID (A), gm (S) or W (um)."""
    given = [x is not None for x in (ID, gm, W)]
    if sum(given) != 1:
        raise GmidError("give exactly one of ID, gm, W")
    if W is None:
        if gm is not None:
            ID = gm / o.gmid
        W = ID / (o.idw * 1e-6)
    s = o.sized(W)
    if W < 0.5:
        s.notes.append("W=%.3g um is narrow: tables are at W=5 um; narrow-width effects are not "
                       "captured, check the PDK W_min and verify in simulation" % W)
    return s


# ── sweeps, PVT, choice of L ─────────────────────────────────────────────────
def sweep_L(t: Table, gmid: float) -> list[OP]:
    out = []
    for L in t.L:
        try:
            out.append(at_gmid(t, float(L), gmid))
        except GmidError as e:
            out.append(e)
    return out


def sweep_gmid(t: Table, L, gmids) -> list:
    out = []
    for g in gmids:
        try:
            out.append(at_gmid(t, L, g))
        except GmidError as e:
            out.append(e)
    return out


def choose_L(t: Table, gmid: float, min_gain: float | None = None, min_ft: float | None = None) -> dict:
    """Grid lengths that meet min_gain (gm/gds) and min_ft (Hz) at a gm/ID.
    Intrinsic gain rises with L, fT falls with L, so the feasible set is a window."""
    rows = []
    for o in sweep_L(t, gmid):
        if isinstance(o, GmidError):
            continue
        ok = (min_gain is None or o.gain >= min_gain) and (min_ft is None or o.ft >= min_ft)
        rows.append((o, ok))
    feas = [o for o, ok in rows if ok]
    return dict(all=[o for o, _ in rows], feasible=feas,
                shortest=feas[0] if feas else None, longest=feas[-1] if feas else None)


def conditions(corners=None, supplies=None, temps=None):
    m = manifest()
    for c in corners or m["corners"]:
        for s in supplies or [s for s, _ in m["supplies"]]:
            for T in temps or m["temps"]:
                yield c, s, T


def pvt(pdk, dev, L, gmid: float | None = None, idw: float | None = None, vgs: float | None = None,
        W: float | None = None, corners=None, supplies=None, temps=None) -> list:
    """Re-evaluate one design over PVT. Give the nominal (tt/nom/27) bias as gm/ID or
    ID/W; by default the current density is held constant (current-biased device).
    Pass vgs= to hold V_GS constant instead (voltage-biased device)."""
    t0 = load(pdk, dev, "tt", "nom", 27)
    if vgs is None:
        if idw is None:
            if gmid is None:
                raise GmidError("give gmid, idw or vgs")
            idw = at_gmid(t0, L, gmid).idw
    rows = []
    for c, s, T in conditions(corners, supplies, temps):
        t = load(pdk, dev, c, s, T)
        try:
            o = at_vgs(t, L, vgs) if vgs is not None else at_idw(t, L, idw)
            rows.append(o.sized(W) if W else o)
        except GmidError as e:
            rows.append(GmidError("%s/%s/%d: %s" % (c, s, T, e)))
    return rows


def compare(pdk, gmid: float, L=None, corner="tt", supply="nom", temp=27) -> list:
    """Every device of a PDK at one gm/ID, at L (default: each device's L_min)."""
    out = []
    for d in devices(pdk):
        t = load(pdk, d["id"], corner, supply, temp)
        try:
            LL = "min" if L is None else (max(float(L), t.L[0]) if str(L) != "min" else "min")
            out.append(at_gmid(t, LL, gmid))
        except GmidError as e:
            out.append(GmidError("%s: %s" % (d["id"], e)))
    return out


def sheet(pdk) -> dict:
    with open(os.path.join(DATA, norm_pdk(pdk), "sheet.json")) as f:
        return json.load(f)


def curve(t: Table, L) -> list[dict]:
    """Full V_GS sweep at one grid length, physical units."""
    L = resolve_L(t, L)
    i, j, _ = _bracket(t, L)
    if i != j:
        raise GmidError("curve needs a grid length: %s" % list(t.L))
    rows = []
    for k, vg in enumerate(t.vgs):
        try:
            o = _finish(_op_from_vec(t, L, _vec_at(t, i, float(k)), False), t, i)
        except GmidError:
            continue
        rows.append(o)
    return rows


# ── formatting ───────────────────────────────────────────────────────────────
def eng(x, unit="", digits=3):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "-"
    if x == 0:
        return "0" + unit
    p = int(math.floor(math.log10(abs(x)) / 3))
    p = max(-5, min(4, p))
    pre = {-5: "f", -4: "p", -3: "n", -2: "u", -1: "m", 0: "", 1: "k", 2: "M", 3: "G", 4: "T"}[p]
    return ("%." + str(digits) + "g%s%s") % (x / 10 ** (3 * p), pre, unit)


COLS = [
    ("L", lambda o: "%g%s" % (o.L, "*" if o.interpolated_L else "")),
    ("gm/ID", lambda o: "%.2f" % o.gmid),
    ("ID/W uA/um", lambda o: "%.4g" % o.idw),
    ("gm/gds", lambda o: "%.4g" % o.gain),
    ("fT", lambda o: eng(o.ft, "Hz")),
    ("Cgg/W fF/um", lambda o: "%.3g" % o.cggw),
    ("Cgd/Cgg", lambda o: "%.3f" % o.cgdr),
    ("VGS", lambda o: "%.3f" % o.vgs),
    ("Vth", lambda o: "%.3f" % o.vth),
    ("Vov", lambda o: "%+.3f" % o.vov),
    ("VDSsat", lambda o: "%.3f" % o.vdsat),
    ("gmb/gm", lambda o: "%.3f" % o.gmbr),
    ("VA=ID/gds", lambda o: "%.3g" % o.va),
]
SIZED = [
    ("W um", lambda o: "%.4g" % o.W),
    ("ID", lambda o: eng(o.idw * o.W * 1e-6, "A")),
    ("gm", lambda o: eng(o.gmw * o.W * 1e-6, "S")),
    ("ro", lambda o: eng(1 / (o.gdsw * o.W * 1e-6), "ohm")),
    ("Cgg", lambda o: eng(o.cggw * o.W * 1e-15, "F")),
]


def table_str(rows, extra_first=None, sized=False) -> str:
    cols = ([extra_first] if extra_first else []) + COLS + (SIZED if sized else [])
    good = [r for r in rows if not isinstance(r, Exception)]
    lines = [[c[0] for c in cols]]
    for r in rows:
        if isinstance(r, Exception):
            continue
        lines.append([c[1](r) for c in cols])
    wid = [max(len(l[k]) for l in lines) for k in range(len(cols))]
    s = "\n".join("  ".join(v.rjust(wid[k]) for k, v in enumerate(l)) for l in lines)
    errs = [str(r) for r in rows if isinstance(r, Exception)]
    if errs:
        s += "\n" + "\n".join("  ! " + e for e in errs)
    notes = sorted({n for r in good for n in r.notes})
    if notes:
        s += "\n" + "\n".join("  note: " + n for n in notes)
    return s


def header(t: Table) -> str:
    d = t.dev
    p = manifest()["pdks"][t.pdk]
    return ("# %s %s (%s, %s)  corner %s  VDD %.3g V (%s)  T %d C  |VDS| %.3g V  VSB 0  "
            "tables W=%g um nf=1  L grid %s um" % (
                p["name"], d["id"], d["label"], d["group"], t.corner, t.vdd, t.supply, t.temp,
                t.vds, manifest()["method"]["W_um"], d["L"]))


# ── CLI ──────────────────────────────────────────────────────────────────────
def _eng_in(s: str) -> float:
    """Parse 10u, 1.5m, 2e-6, 100n, 1G, 5meg."""
    s = s.strip().lower().replace("µ", "u")
    for suf in ("a", "s", "hz", "f", "v", "ohm"):
        if s.endswith(suf) and len(s) > len(suf) and (s[-len(suf) - 1].isdigit() or s[-len(suf) - 1] in "fpnumkgt"):
            s = s[: -len(suf)]
            break
    mult = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "meg": 1e6, "g": 1e9, "t": 1e12}
    for k in ("meg", "f", "p", "n", "u", "m", "k", "g", "t"):
        if s.endswith(k):
            return float(s[: -len(k)]) * mult[k]
    return float(s)


def _emit(args, rows, text):
    if args.json:
        out = [r.as_dict() if isinstance(r, OP) else {"error": str(r)} for r in rows]
        print(json.dumps(out, indent=1, default=float))
    else:
        print(text)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="gmid.py", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="gm/ID lookup and sizing: IHP SG13G2, SKY130A, GF180MCU-D (data: %s)" % SITE,
        epilog="""examples:
  gmid.py list
  gmid.py op    sky130 nfet_01v8 --L 0.5 --gmid 15 --id 20u
  gmid.py op    ihp lv_pmos --L 0.5 --gmid 12 --gm 1m
  gmid.py sweep gf180 nfet_03v3 --gmid 12 --id 50u          # every L at one gm/ID
  gmid.py gmid  sky130 nfet_01v8 --L 1 --from 5 --to 25      # one L over gm/ID
  gmid.py choose ihp lv_nmos --gmid 15 --min-gain 50 --min-ft 1G
  gmid.py pvt   sky130 pfet_01v8 --L 1 --gmid 14 --id 10u    # constant-current corners
  gmid.py vgs   sky130 nfet_01v8 --L 0.5 --vgs 0.7
  gmid.py compare ihp --gmid 15 --L 0.5
  gmid.py curve sky130 nfet_01v8 --L 0.5 --csv > c.csv
  gmid.py sheet gf180
add --corner ss|ff  --supply lo|hi  --temp -40|125  --json""")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, dev=True):
        p.add_argument("pdk")
        if dev:
            p.add_argument("dev")
        p.add_argument("--corner", default="tt")
        p.add_argument("--supply", default="nom")
        p.add_argument("--temp", default=27)
        p.add_argument("--json", action="store_true")

    def sizing(p):
        g = p.add_mutually_exclusive_group()
        g.add_argument("--id", help="drain current, e.g. 20u")
        g.add_argument("--gm", help="transconductance, e.g. 1m")
        g.add_argument("--W", help="width in um")

    p = sub.add_parser("list", help="PDKs, devices, L grids, PVT grid")
    p.add_argument("pdk", nargs="?")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("op", help="operating point at gm/ID and L (optionally sized)")
    common(p); p.add_argument("--L", required=True); p.add_argument("--gmid", type=float, required=True); sizing(p)

    p = sub.add_parser("vgs", help="operating point at |V_GS| and L")
    common(p); p.add_argument("--L", required=True); p.add_argument("--vgs", type=float, required=True); sizing(p)

    p = sub.add_parser("idw", help="operating point at current density ID/W (uA/um) and L")
    common(p); p.add_argument("--L", required=True); p.add_argument("--idw", type=float, required=True); sizing(p)

    p = sub.add_parser("sweep", help="all grid lengths at one gm/ID")
    common(p); p.add_argument("--gmid", type=float, required=True); sizing(p)

    p = sub.add_parser("gmid", help="one L over a range of gm/ID")
    common(p); p.add_argument("--L", required=True)
    p.add_argument("--from", dest="g0", type=float, default=4); p.add_argument("--to", dest="g1", type=float, default=26)
    p.add_argument("--step", type=float, default=2); sizing(p)

    p = sub.add_parser("choose", help="grid lengths meeting gain / fT at a gm/ID")
    common(p); p.add_argument("--gmid", type=float, required=True)
    p.add_argument("--min-gain", type=float); p.add_argument("--min-ft"); sizing(p)

    p = sub.add_parser("pvt", help="one design over the 27 PVT conditions")
    common(p); p.add_argument("--L", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--gmid", type=float, help="nominal gm/ID (tt/nom/27); held as constant ID/W")
    g.add_argument("--idw", type=float, help="ID/W in uA/um, held constant")
    g.add_argument("--vgs", type=float, help="|V_GS| held constant instead of current")
    sizing(p)
    p.add_argument("--corners"); p.add_argument("--supplies"); p.add_argument("--temps")

    p = sub.add_parser("compare", help="every device of a PDK at one gm/ID")
    common(p, dev=False); p.add_argument("--gmid", type=float, required=True); p.add_argument("--L")

    p = sub.add_parser("curve", help="full V_GS sweep at one grid L")
    common(p); p.add_argument("--L", required=True); p.add_argument("--csv", action="store_true")

    p = sub.add_parser("sheet", help="datasheet figures (Vth, Ion, Ioff, peak gm/ID, fT, gain at gm/ID=10)")
    p.add_argument("pdk"); p.add_argument("dev", nargs="?"); p.add_argument("--json", action="store_true")

    a = ap.parse_args(argv)
    try:
        return _run(a)
    except GmidError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2


def _size_kw(a):
    if getattr(a, "id", None):
        return dict(ID=_eng_in(a.id))
    if getattr(a, "gm", None):
        return dict(gm=_eng_in(a.gm))
    if getattr(a, "W", None):
        return dict(W=float(a.W))
    return None


def _run(a):
    m = manifest()
    if a.cmd == "list":
        if a.json:
            print(json.dumps(m, indent=1)); return 0
        meth = m["method"]
        print("gm/ID tables from %s  (data %s, version %s)" % (SITE, m["generated"], m["data_v"]))
        print("method: W=%g um nf=%d VSB=%g VDS=%s VGS %s, %s; corners %s, supply x%s, T %s C" % (
            meth["W_um"], meth["nf"], meth["vsb"], meth["vds"], meth["vgs"], meth["simulator"],
            m["corners"], [v for _, v in m["supplies"]], m["temps"]))
        for pid, p in m["pdks"].items():
            if a.pdk and norm_pdk(a.pdk) != pid:
                continue
            print("\n%s  %s  [%s; %s; models %s @ %s; Tnom %d C]" % (
                pid, p["name"], p["node"], p["model"], p["source"], p["commit"][:10], p["tnom"]))
            for d in p["devices"]:
                print("  %-16s %s %-9s VDD %-4g Lmin %-5g L %s%s" % (
                    d["id"], d["pol"], d["label"], d["vdd"], d["lmin"], d["L"], "  (DSS)" if d["dss"] else ""))
        return 0

    if a.cmd == "sheet":
        sh = sheet(a.pdk)
        if a.dev:
            d = device(a.pdk, a.dev)["id"]
            sh = {d: sh[d]}
        if a.json:
            print(json.dumps(sh, indent=1)); return 0
        print("%-16s %-7s %-5s %7s %9s %9s %7s %9s %8s %9s %7s" % (
            "device", "cond", "L", "Vth", "Ioff/W", "Ion/W", "gmidpk", "fTpk", "A@gmid10", "fT@10", "VGS@10"))
        for d, conds in sh.items():
            for c, v in conds.items():
                for which in ("lmin", "l1"):
                    r = v[which]
                    print("%-16s %-7s %-5g %7.3f %9s %9s %7.2f %9s %8s %9s %7s" % (
                        d, c, r["L"], r["vth"], eng(r["ioff"] * 1e-6, "A/um"), eng(r["ion"] * 1e-6, "A/um"),
                        r["gmidmax"], eng(r["ftpk"], "Hz"), "%.4g" % r["gain10"] if "gain10" in r else "-",
                        eng(r.get("ft10"), "Hz"), "%.3f" % r["vgs10"] if "vgs10" in r else "-"))
        print("(Ioff at VGS=0, Ion at VGS=VDD, both at VDS=VDD/2; per um of width)")
        return 0

    if a.cmd == "compare":
        rows = compare(a.pdk, a.gmid, a.L, a.corner, a.supply, a.temp)
        dev_col = ("device", lambda o: o.table.dev["id"])
        _emit(a, rows, "# %s, gm/ID=%g, %s/%s/%sC, L=%s\n%s" % (
            norm_pdk(a.pdk), a.gmid, a.corner, a.supply, a.temp, a.L or "Lmin of each device",
            table_str(rows, dev_col)))
        return 0

    t = load(a.pdk, a.dev, a.corner, a.supply, a.temp)
    kw = _size_kw(a)
    sz = (lambda o: size(o, **kw)) if kw else (lambda o: o)

    def szrows(rows):
        out = []
        for r in rows:
            try:
                out.append(sz(r) if isinstance(r, OP) else r)
            except GmidError as e:
                out.append(e)
        return out

    if a.cmd in ("op", "vgs", "idw"):
        o = {"op": lambda: at_gmid(t, a.L, a.gmid), "vgs": lambda: at_vgs(t, a.L, a.vgs),
             "idw": lambda: at_idw(t, a.L, a.idw)}[a.cmd]()
        o = sz(o)
        if a.json:
            print(json.dumps(o.as_dict(), indent=1, default=float)); return 0
        print(header(t))
        for k, v in o.as_dict().items():
            if k in ("pdk", "device", "pol", "corner", "supply", "temp_C", "VDD", "VDS", "notes"):
                continue
            unit = {"ft_Hz": "Hz", "ID_A": "A", "gm_S": "S", "gds_S": "S", "gmb_S": "S", "ro_ohm": "ohm",
                    "Cgg_F": "F", "Cgs_F": "F", "Cgd_F": "F"}.get(k)
            print("  %-14s %s" % (k, eng(v, unit) if unit else (("%.5g" % v) if isinstance(v, float) else v)))
        for n in o.notes:
            print("  note: " + n)
        return 0

    if a.cmd == "sweep":
        rows = szrows(sweep_L(t, a.gmid))
        _emit(a, rows, header(t) + "\n# gm/ID = %g at every grid length\n" % a.gmid + table_str(rows, sized=bool(kw)))
        return 0

    if a.cmd == "gmid":
        gs = np.arange(a.g0, a.g1 + 1e-9, a.step)
        rows = szrows(sweep_gmid(t, a.L, gs))
        _emit(a, rows, header(t) + "\n" + table_str(rows, sized=bool(kw)))
        return 0

    if a.cmd == "choose":
        r = choose_L(t, a.gmid, a.min_gain, _eng_in(a.min_ft) if a.min_ft else None)
        rows = szrows(r["all"])
        flag = ("ok", lambda o: "yes" if any(abs(o.L - f.L) < 1e-9 for f in r["feasible"]) else "")
        txt = header(t) + "\n# gm/ID=%g  need gm/gds>=%s  fT>=%s\n" % (a.gmid, a.min_gain, a.min_ft)
        txt += table_str(rows, flag, sized=bool(kw))
        if r["shortest"]:
            txt += "\n=> feasible L: %s um; shortest (smallest area and Cgg, highest fT) = %g um" % (
                [o.L for o in r["feasible"]], r["shortest"].L)
        else:
            txt += "\n=> no grid length meets both; lower gm/ID for fT, or raise it / cascode for gain"
        if a.json:
            print(json.dumps(dict(feasible_L=[o.L for o in r["feasible"]],
                                  rows=[o.as_dict() for o in rows if isinstance(o, OP)]), indent=1, default=float))
        else:
            print(txt)
        return 0

    if a.cmd == "pvt":
        spl = lambda s, f=str: [f(x) for x in s.split(",")] if s else None
        W = None
        rows = pvt(a.pdk, a.dev, a.L, gmid=a.gmid, idw=a.idw, vgs=a.vgs,
                   corners=spl(a.corners), supplies=spl(a.supplies), temps=spl(a.temps, int))
        if kw:
            # width from the nominal point, then held fixed over PVT
            t0 = load(a.pdk, a.dev, "tt", "nom", 27)
            o0 = at_vgs(t0, a.L, a.vgs) if a.vgs is not None else (
                at_gmid(t0, a.L, a.gmid) if a.gmid is not None else at_idw(t0, a.L, a.idw))
            W = size(o0, **kw).W
            rows = [r.sized(W) if isinstance(r, OP) else r for r in rows]
        cond = ("cond", lambda o: "%s/%s/%d" % (o.table.corner, o.table.supply, o.table.temp))
        txt = "# PVT of %s %s L=%s, %s held constant%s\n" % (
            t.pdk, t.dev["id"], a.L, "VGS" if a.vgs is not None else "ID/W",
            "" if W is None else ", W=%.4g um" % W)
        txt += table_str(rows, cond, sized=W is not None)
        good = [r for r in rows if isinstance(r, OP)]
        if good:
            def span(f, fmt="%.4g"):
                v = [f(r) for r in good]
                return (fmt + " .. " + fmt) % (min(v), max(v))
            txt += "\n# spread: gm/ID %s | gm/gds %s | fT %s .. %s | VGS %s | ID/W %s uA/um" % (
                span(lambda r: r.gmid), span(lambda r: r.gain), eng(min(r.ft for r in good), "Hz"),
                eng(max(r.ft for r in good), "Hz"), span(lambda r: r.vgs, "%.3f"), span(lambda r: r.idw))
        _emit(a, rows, txt)
        return 0

    if a.cmd == "curve":
        rows = curve(t, a.L)
        if a.csv:
            print("vgs,vov,gm_id,id_w_uA_um,gm_gds,ft_Hz,cgg_w_fF_um,cgd_cgg,cgs_cgg,vdsat,gmb_gm")
            for o in rows:
                print("%.5g,%.5g,%.6g,%.6g,%.6g,%.6g,%.6g,%.5g,%.5g,%.5g,%.5g" % (
                    o.vgs, o.vov, o.gmid, o.idw, o.gain, o.ft, o.cggw, o.cgdr, o.cgsr, o.vdsat, o.gmbr))
        else:
            _emit(a, rows, header(t) + "\n" + table_str(rows))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
