#!/usr/bin/env python3
"""Check that gmid.py decodes the tables correctly.

Recomputes the datasheet figures in data/<pdk>/sheet.json (written by the site's
characterisation from unquantised simulation output) from the quantised tables:
peak gm/ID, peak fT, and gm/gds, fT and V_GS at gm/ID = 10, for every device, corner,
temperature and sheet length. Exits non-zero if any figure is off by more than
the tolerance.

  python3 selftest.py          # summary
  python3 selftest.py -v       # every comparison
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gmid as G  # noqa: E402

TOL = {"gmidmax": ("abs", 0.05), "ftpk": ("rel", 0.01), "gain10": ("rel", 0.01), "ft10": ("rel", 0.01),
       "vgs10": ("abs", 0.002)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    n = bad = 0
    worst = {}
    for pdk in G.manifest()["pdks"]:
        sh = G.sheet(pdk)
        for dev, conds in sh.items():
            for cond, rows in conds.items():
                corner, temp = cond.rsplit("-", 1)
                t = G.load(pdk, dev, corner, "nom", int(temp))
                for row in rows.values():
                    L = row["L"]
                    c = G.curve(t, L)
                    got = {"gmidmax": max(o.gmid for o in c), "ftpk": max(o.ft for o in c)}
                    if "gain10" in row:
                        o = G.at_gmid(t, L, 10.0)
                        got.update(gain10=o.gain, ft10=o.ft, vgs10=o.vgs)
                    for k, v in got.items():
                        mode, tol = TOL[k]
                        ref = row[k]
                        err = abs(v - ref) / abs(ref) if mode == "rel" else abs(v - ref)
                        n += 1
                        worst[k] = max(worst.get(k, 0.0), err)
                        fail = err > tol
                        bad += fail
                        if fail or a.verbose:
                            print("%s %-5s %s %-16s %-6s L=%-5g %-8s table %.5g sheet %.5g" % (
                                "FAIL" if fail else "ok  ", pdk, cond, dev, "", L, k, v, ref))
    print("%d figures checked, %d outside tolerance; worst: %s" % (
        n, bad, ", ".join("%s %.3g%s" % (k, w * (100 if TOL[k][0] == "rel" else 1),
                                         "%" if TOL[k][0] == "rel" else "") for k, w in worst.items())))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
