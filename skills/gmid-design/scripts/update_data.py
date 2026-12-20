#!/usr/bin/env python3
"""Refresh ../data from the live gm/ID Explorer (https://nithinpuru.github.io/gmid/data/).

  python3 update_data.py           # download only if the site's data version changed
  python3 update_data.py --check   # report local vs live version, change nothing
  python3 update_data.py --force   # download everything again

Downloads into a temporary folder next to ../data and swaps it in only after
every file arrived and every table has the size the manifest implies.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import urllib.request

BASE = "https://nithinpuru.github.io/gmid/data/"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "data")
UA = {"User-Agent": "gmid-skill-updater/1.0"}


def get(path):
    req = urllib.request.Request(BASE + path, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def tag(t):
    return ("m%d" % -t) if t < 0 else str(t)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    live = json.loads(get("manifest.json"))
    try:
        local = json.load(open(os.path.join(DATA, "manifest.json")))
    except (OSError, ValueError):
        local = {}
    print("local data_v %s (%s)  live data_v %s (%s)" % (
        local.get("data_v"), local.get("generated"), live["data_v"], live["generated"]))
    if a.check:
        return 0 if local.get("data_v") == live["data_v"] else 1
    if local.get("data_v") == live["data_v"] and not a.force:
        print("up to date")
        return 0

    tmp = tempfile.mkdtemp(prefix="gmid_data_", dir=os.path.dirname(DATA))
    try:
        nq = len(live["quant"])
        sup = dict(live["supplies"])
        n_files = 0
        for pid, p in live["pdks"].items():
            os.makedirs(os.path.join(tmp, pid), exist_ok=True)
            with open(os.path.join(tmp, pid, "sheet.json"), "wb") as f:
                f.write(get("%s/sheet.json" % pid))
            for d in p["devices"]:
                dd = os.path.join(tmp, pid, d["id"])
                os.makedirs(dd, exist_ok=True)
                for c in live["corners"]:
                    for s, fac in sup.items():
                        for t in live["temps"]:
                            name = "%s-%s-%s.bin" % (c, s, tag(t))
                            raw = get("%s/%s/%s" % (pid, d["id"], name))
                            n = int(round(live["method"]["steps_nom"] * fac)) + 1
                            exp = len(d["L"]) * nq * n * 2 + len(d["L"]) * 4
                            if len(raw) != exp:
                                raise SystemExit("%s/%s/%s: %d bytes, expected %d" % (pid, d["id"], name, len(raw), exp))
                            with open(os.path.join(dd, name), "wb") as f:
                                f.write(raw)
                            n_files += 1
            print("  %s: %d devices" % (pid, len(p["devices"])), flush=True)
        with open(os.path.join(tmp, "manifest.json"), "w") as f:
            json.dump(live, f, separators=(",", ":"))
        old = DATA + ".old"
        shutil.rmtree(old, ignore_errors=True)
        if os.path.isdir(DATA):
            os.rename(DATA, old)
        os.rename(tmp, DATA)
        shutil.rmtree(old, ignore_errors=True)
        print("updated: %d tables, data_v %s" % (n_files, live["data_v"]))
    finally:
        if os.path.isdir(tmp):
            shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
