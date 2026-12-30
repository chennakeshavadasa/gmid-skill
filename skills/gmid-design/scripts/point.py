#!/usr/bin/env python3
"""One transistor (or one switch) at one real bias point, simulated with ngspice and the PDK models.

The gm/ID tables stop at V_DS = VDD/2, V_SB = 0, W = 5 um and the corners tt/ss/ff. This script covers what
they leave out, so that a size found with gmid.py can be checked where the circuit really uses it:

  op    operating point, terminal capacitances and noise at any V_DS, V_SB, W, L, fingers, corner, temperature
  ron   resistance of a switch (NMOS, PMOS or both in parallel) over the signal level, with its leakage when off
  mm    mismatch: sigma of V_GS at one current and of I_D at one V_GS, from N random devices
  check this script against the tables of gmid.py, where both apply (needs numpy)

Now IHP SG13G2 only (LV and HV devices); the other PDKs need an entry in PDKS. Needs ngspice with OSDI and
  PDK_ROOT  the folder that holds ihp-sg13g2/        NGSPICE  the program, if it is not "ngspice"

  python3 point.py op lv_nmos --W 5 --L 0.5 --id 10u --vds 0.2 --vsb 0.3 --corner sf --temp -40
  python3 point.py ron --n 2/0.13 --p 4/0.13 --vdd 1.08 --corner ss --temp -40
  python3 point.py mm lv_pmos --W 8 --L 1 --id 5u --n 300

Voltages are magnitudes for PMOS, as in the tables. Units: um, V, A, F, Hz. Python 3.8+, standard library only.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

PDKS = {
    "ihp-sg13g2": {
        "osdi": "libs.tech/ngspice/osdi/psp103.osdi",
        "models": "libs.tech/ngspice/models",
        "corners": ("tt", "ss", "ff", "sf", "fs"),
        "devices": {                                       # library, V_DD, polarity
            "sg13_lv_nmos": ("cornerMOSlv.lib", 1.2, 1), "sg13_lv_pmos": ("cornerMOSlv.lib", 1.2, -1),
            "sg13_hv_nmos": ("cornerMOShv.lib", 3.3, 1), "sg13_hv_pmos": ("cornerMOShv.lib", 3.3, -1),
        },
    },
}
PDK = "ihp-sg13g2"
SI = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "M": 1e6, "G": 1e9}


class PointError(RuntimeError):
    pass


def num(s):
    """'20u' -> 2e-05."""
    m = re.fullmatch(r"\s*([-+]?[\d.]+(?:[eE][-+]?\d+)?)\s*([fpnumkMG]?)[A-Za-z]*\s*", str(s))
    if not m:
        raise argparse.ArgumentTypeError("not a number: %r" % s)
    return float(m.group(1)) * SI.get(m.group(2), 1.0)


def eng(v, unit=""):
    if v is None:
        return "-"
    if v == 0:
        return "0 " + unit
    e = min(9, max(-18, 3 * math.floor(math.log10(abs(v)) / 3)))
    return "%.4g %s%s" % (v / 10.0 ** e, {-18: "a", -15: "f", -12: "p", -9: "n", -6: "u", -3: "m", 0: "", 3: "k", 6: "M", 9: "G"}[e], unit)


def device(name):
    all_ = PDKS[PDK]["devices"]
    hit = [d for d in all_ if d == name] or [d for d in all_ if name in d]
    if len(hit) != 1:
        raise PointError("device %r: %s" % (name, ", ".join(hit or all_)))
    return hit[0]


def head(corner, temp, libs, mismatch=False):
    p, root = PDKS[PDK], os.environ.get("PDK_ROOT", "")
    base = os.path.join(root, PDK)
    if not os.path.isdir(base):
        raise PointError("PDK_ROOT must name the folder that holds %s/ (now %r)" % (PDK, root))
    if corner not in p["corners"]:
        raise PointError("corner %r: %s" % (corner, " ".join(p["corners"])))
    sec = "mos_%s%s" % (corner, "_mismatch" if mismatch else "")
    lines = [".lib %s %s" % (os.path.join(base, p["models"], f), sec) for f in sorted(set(libs))]
    return lines + [".temp %g" % temp, ".options gmin=1e-15 reltol=1e-5"], os.path.join(base, p["osdi"])


def run(cards, control, osdi, seed=None, timeout=300):
    """ngspice on a list of cards; {name: [values]} of all lines 'name = value' that the control block prints."""
    prog = os.environ.get("NGSPICE", "ngspice")
    if not shutil.which(prog):
        raise PointError("ngspice not found (set NGSPICE)")
    with tempfile.TemporaryDirectory(prefix="point_") as w:
        with open(os.path.join(w, ".spiceinit"), "w") as f:
            f.write("set ngbehavior=hsa\nset noinit\nosdi '%s'\n%s" % (osdi, "setseed %d\n" % seed if seed is not None else ""))
        with open(os.path.join(w, "p.cir"), "w") as f:
            f.write("\n".join(["* point.py"] + cards + [".control", "set numdgt=8"] + control + [".endc", ".end", ""]))
        r = subprocess.run([prog, "-b", "p.cir"], cwd=w, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=timeout)
    out = {}
    for k, v in re.findall(r"^\s*(\S+) = ([-+]?[\d.]+(?:[eE][-+]?\d+)?)", r.stdout, re.M):
        out.setdefault(k.lower(), []).append(float(v))
    bad = [ln for ln in r.stdout.split("\n") if re.search(r"error|fatal|no such vector", ln, re.I)]
    if bad or not out:
        raise PointError("ngspice: " + " | ".join(bad[:4] or [r.stdout[-400:]]))
    return out


def card(name, nodes, dev, W, L, nf, more=""):
    return "X%s %s %s w=%gu l=%gu ng=%d m=1%s" % (name, nodes, dev, W, L, nf, more)


def op(dev, W, L, nf=1, vgs=None, id=None, vds=None, vsb=0.0, corner="tt", temp=27, fnoise=(1e3, 1e6)):
    """Operating point with V_GS given, or with the current given (V_GS is then found by a loop in the netlist)."""
    dev = device(dev)
    lib, vdd, pol = PDKS[PDK]["devices"][dev]
    if (vgs is None) == (id is None):
        raise PointError("give V_GS or the current, one of the two")
    vds = vdd / 2 if vds is None else vds
    cards, osdi = head(corner, temp, [lib])
    # the source is node 0; the loop is an ideal amplifier that drives the gate until the drain current is right
    cards += [card("M1", "d g 0 b", dev, W, L, nf), "VD d 0 dc %g" % (pol * vds), "VB b 0 dc %g" % (-pol * vsb)]
    if id is not None:
        cards += [card("M2", "d2 g2 0 b2", dev, W, L, nf), "VD2 d2 0 dc %g" % (pol * vds), "VB2 b2 0 dc %g" % (-pol * vsb),
                  "BL g2 0 v=%g*(0.5+atan(1e3*(%g-(%g)*i(VD2))/%g)/3.14159265)" % (pol * 1.25 * vdd, id, -pol, id)]
        first = ["op", "let vgx = v(g2)", "alter vg dc = $&vgx"]
        cards += ["VG g 0 dc 0 ac 1"]
    else:
        first, cards = [], cards + ["VG g 0 dc %g ac 1" % (pol * vgs)]
    cards += ["HN nout 0 VD 1"]
    q = "@n.xm1.n%s[%%s]" % dev
    ctl = first + ["op"] + ["print %s" % (q % k) for k in ("ids", "gm", "gds", "gmb", "vth", "vdss")] + ["let vg = v(g)", "print vg"]
    f = 1e5
    for s in ("g", "d", "b"):                              # terminal capacitances: one terminal moves, the currents of all are read
        ctl += ["alter vg ac = %d" % (s == "g"), "alter vd ac = %d" % (s == "d"), "alter vb ac = %d" % (s == "b"), "ac lin 1 %g %g" % (f, f)]
        ctl += ["let c%s%s = imag(i(v%s))/%.10g" % (t, s, t, 2 * math.pi * f) + "\nprint c%s%s" % (t, s) for t in ("g", "d", "b")]
    ctl += ["alter vg ac = 1", "alter vd ac = 0", "alter vb ac = 0"]
    for i, fn in enumerate(fnoise):
        ctl += ["noise v(nout) vg lin 1 %g %g" % (fn, fn), "let sn%d = inoise_spectrum" % i, "print sn%d" % i, "let so%d = onoise_spectrum" % i, "print so%d" % i]
    r = {k: v[-1] for k, v in run(cards, ctl, osdi).items()}
    g = {k: abs(r[(q % k).lower()]) for k in ("ids", "gm", "gds", "gmb", "vth", "vdss")}
    c = {k: -r[k] for k in ("cgg", "cdg", "cbg", "cgd", "cdd", "cbd", "cgb", "cdb", "cbb")}       # the current into the source is minus the one into the device
    out = dict(device=dev, W=W, L=L, nf=nf, corner=corner, temp=temp, vgs=abs(r["vg"]), vds=vds, vsb=vsb, id=g["ids"], gm=g["gm"], gds=g["gds"], gmb=g["gmb"], vth=g["vth"], vdsat=g["vdss"],
               gm_id=g["gm"] / g["ids"], gain=g["gm"] / g["gds"], id_w=g["ids"] / W, cgg=c["cgg"], cgd=-c["cgd"], cdd=c["cdd"], cdb=-c["cbd"],
               ft=g["gm"] / (2 * math.pi * c["cgg"]), noise=[dict(f=fn, vn=abs(r["sn%d" % i]), i_n=abs(r["so%d" % i])) for i, fn in enumerate(fnoise)])
    if id is not None and abs(out["id"] / id - 1) > 0.01:
        raise PointError("the current %s is not reached (V_GS %.3f V gives %s)" % (eng(id, "A"), out["vgs"], eng(out["id"], "A")))
    return out


def wl(s):
    a = s.split("/")
    return float(a[0]), float(a[1]), int(a[2]) if len(a) > 2 else 1


def ron(n=None, p=None, vdd=None, corner="tt", temp=27, kind="lv", points=25, dv=5e-3):
    """Resistance of a switch between two nodes at one level from 0 to V_DD, gates at V_DD and 0; its leakage with the gates off and the whole supply across it."""
    if not (n or p):
        raise PointError("give --n W/L, --p W/L or both")
    devs = [(device("%s_%s" % (kind, t)), q) for t, q in (("nmos", n), ("pmos", p)) if q]
    lib, vnom, _ = PDKS[PDK]["devices"][devs[0][0]]
    vdd = vnom if vdd is None else vdd
    cards, osdi = head(corner, temp, [lib])
    cards += ["VA a 0 dc 0", "VS b a dc %g" % dv, "VN gn 0 dc %g" % vdd, "VP gp 0 dc 0", "VW w 0 dc %g" % vdd]
    for d, (W, L, nf) in devs:
        cards.append(card("N", "b gn a 0", d, W, L, nf) if d.endswith("nmos") else card("P", "b gp a w", d, W, L, nf))
    ctl = []
    for i in range(points):
        ctl += ["alter va dc = %g" % (i * (vdd - dv) / (points - 1)), "op", "let r = -%g/i(vs)" % dv, "print r"]
    ctl += ["alter vn dc = 0", "alter vp dc = %g" % vdd, "alter va dc = 0", "alter vs dc = %g" % vdd, "op", "let off = abs(i(vs))", "print off"]
    r = run(cards, ctl, osdi)
    v = [i * (vdd - dv) / (points - 1) for i in range(points)]
    m = max(range(points), key=lambda i: r["r"][i])
    return dict(switch={d: "%g/%g/%d" % q for d, q in devs}, vdd=vdd, corner=corner, temp=temp, level=v, r=r["r"], r_max=r["r"][m], at=v[m], r_low=r["r"][0], r_high=r["r"][-1], leak=r["off"][0])


def mm(dev, W, L, nf=1, vgs=None, id=None, vds=None, vsb=0.0, corner="tt", temp=27, n=200, seed=1):
    """Sigma of one device against the nominal one, from n random devices in one netlist. A pair has sqrt(2) of it."""
    a = op(dev, W, L, nf, vgs, id, vds, vsb, corner, temp)
    dev, (lib, vdd, pol) = a["device"], PDKS[PDK]["devices"][a["device"]]
    cards, osdi = head(corner, temp, [lib], True)          # this library is silent without mm_ok=1 on every transistor
    cards += ["VG g 0 dc %.9g" % (pol * a["vgs"]), "VB b 0 dc %g" % (-pol * vsb)]
    for i in range(n):
        cards += [card("A%d" % i, "d%d g 0 b" % i, dev, W, L, nf, " mm_ok=1"), "VD%d d%d 0 dc %g" % (i, i, pol * a["vds"])]
    r = run(cards, ["op"] + ["let i%d = abs(i(vd%d))\nprint i%d" % (i, i, i) for i in range(n)], osdi, seed)
    x = [r["i%d" % i][0] for i in range(n)]
    mean = sum(x) / n
    s = math.sqrt(sum((q - mean) ** 2 for q in x) / (n - 1))
    if s == 0:
        raise PointError("all %d devices are alike: this library has no mismatch section that works" % n)
    a.update(n=n, i_mean=mean, s_id=s / mean, s_vgs=s / mean / a["gm_id"], pair_id=s / mean * math.sqrt(2), pair_vgs=s / mean / a["gm_id"] * math.sqrt(2), error=1 / math.sqrt(2 * (n - 1)))
    return a


def check():
    """op() against the tables at their own bias, over devices, corners and temperatures; exits non-zero when one figure is off by more than 1 %."""
    import gmid as G
    rows = [(d, L, x, c, temp) for d, L, x in (("lv_nmos", 0.5, 15), ("lv_pmos", 1.0, 12), ("hv_nmos", 1.0, 10), ("hv_pmos", 0.5, 8)) for c, temp in (("tt", 27), ("ss", -40), ("ff", 125))]

    def one(q):
        dev, L, gmid, corner, temp = q
        a = G.size(G.at_gmid(G.load("ihp", dev, corner, "nom", temp), L, gmid), W=5).as_dict()
        b = op(dev, 5, L, id=a["ID_A"], corner=corner, temp=temp)
        return {k: (b[k] / a[n] - 1) * 100 for k, n in (("vgs", "VGS"), ("gm", "gm_S"), ("gain", "gm_gds"), ("ft", "ft_Hz"))}
    with ThreadPoolExecutor(max(1, min(4, (os.cpu_count() or 2) // 2))) as pool:
        res = list(pool.map(one, rows))
    for q, d in zip(rows, res):
        print("%-8s L %-4g gm/ID %-3g %s %4g C   " % q + "   ".join("%s %+.2f %%" % x for x in d.items()))
    bad = sum(abs(v) > 1 for d in res for v in d.values())
    print("%d figures off by more than 1 %%" % bad)
    return bad


def show(what, r):
    if what == "ron":
        print("switch %s, gates at %.3g V and 0, %s, %g C" % (r["switch"], r["vdd"], r["corner"], r["temp"]))
        for v, x in list(zip(r["level"], r["r"]))[::4]:
            print("  level %.3f V   %s" % (v, eng(x, "Ohm")))
        print("  highest %s at %.3f V; off, whole supply across it: %s" % (eng(r["r_max"], "Ohm"), r["at"], eng(r["leak"], "A")))
        return
    print("%s W/L %g/%g um, nf %d, %s, %g C, V_DS %.3g V, V_SB %.3g V" % tuple(r[k] for k in ("device", "W", "L", "nf", "corner", "temp", "vds", "vsb")))
    print("  I_D %s   V_GS %.4f V   V_th %.4f V   V_DS,sat %.4f V%s" % (eng(r["id"], "A"), r["vgs"], r["vth"], r["vdsat"], "" if r["vds"] > r["vdsat"] else "   NOT SATURATED"))
    print("  gm %s   gm/ID %.2f 1/V   gds %s   gm/gds %.1f   gmb/gm %.3f" % (eng(r["gm"], "S"), r["gm_id"], eng(r["gds"], "S"), r["gain"], r["gmb"] / r["gm"]))
    print("  Cgg %s   Cgd %s   drain in all %s, of it to the bulk %s   fT %s" % (eng(r["cgg"], "F"), eng(r["cgd"], "F"), eng(r["cdd"], "F"), eng(r["cdb"], "F"), eng(r["ft"], "Hz")))
    for q in r["noise"]:
        print("  noise at %s: %s/rtHz at the gate, %s/rtHz in the drain" % (eng(q["f"], "Hz"), eng(q["vn"], "V"), eng(q["i_n"], "A")))
    if what == "mm":
        print("  %d random devices, one sigma (known to +-%.0f %%): I_D %.2f %% at one V_GS; V_GS %s at one current" % (r["n"], r["error"] * 100, r["s_id"] * 100, eng(r["s_vgs"], "V")))
        print("  a pair, sqrt(2) of it: %.2f %% (mirror), %s (input pair)" % (r["pair_id"] * 100, eng(r["pair_vgs"], "V")))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog="see the text at the top of this file", formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="what", required=True)
    for k in ("op", "mm"):
        a = sub.add_parser(k)
        a.add_argument("device")
        a.add_argument("--W", type=num, required=True)
        a.add_argument("--L", type=num, required=True)
        a.add_argument("--nf", type=int, default=1)
        a.add_argument("--vgs", type=num)
        a.add_argument("--id", type=num)
        a.add_argument("--vds", type=num, help="default V_DD/2, as in the tables")
        a.add_argument("--vsb", type=num, default=0.0)
        if k == "mm":
            a.add_argument("--n", type=int, default=200)
            a.add_argument("--seed", type=int, default=1)
    sub.add_parser("check")
    a = sub.add_parser("ron")
    a.add_argument("--n", type=wl, help="NMOS W/L or W/L/nf in um")
    a.add_argument("--p", type=wl, help="PMOS, same")
    a.add_argument("--vdd", type=num)
    a.add_argument("--kind", choices=("lv", "hv"), default="lv")
    for a in (sub.choices[k] for k in ("op", "mm", "ron")):
        a.add_argument("--corner", default="tt")
        a.add_argument("--temp", type=float, default=27)
        a.add_argument("--json", action="store_true")
    o = vars(p.parse_args(argv))
    what, js = o.pop("what"), o.pop("json", False)
    if what == "check":
        try:
            return sys.exit(bool(check()))
        except PointError as e:
            sys.exit("point.py: %s" % e)
    if "device" in o:
        o["dev"] = o.pop("device")
    try:
        r = {"op": op, "ron": ron, "mm": mm}[what](**o)
    except PointError as e:
        sys.exit("point.py: %s" % e)
    print(json.dumps(r)) if js else show(what, r)


if __name__ == "__main__":
    main()
