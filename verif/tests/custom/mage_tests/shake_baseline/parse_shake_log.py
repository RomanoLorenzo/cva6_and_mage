#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: parse_shake_log.py
# Description: Reads shake_report[] of shake_baseline.c back from the RVFI commit
#              trace that `make magesim` leaves in
#              out_<date>/veri-testharness_sim/<test>.cv32a60x.log (same method as
#              scripts/profile_sweep/parse_log.py: the stores to the symbol's
#              address range are replayed) and prints the report.
#              The field list is taken from the SHK_FIELDS block of the C source,
#              so the two cannot drift apart.
#
# Usage: parse_shake_log.py --log LOG --elf ELF [--src shake_baseline.c] [--json OUT]
#        (RISCV and CV_SW_PREFIX must be set: source scripts/env-ubuntu.sh)

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys

RE_COMMIT = re.compile(r"^3 0x([0-9a-f]+) \((0x[0-9a-f]+)\)(.*)$")
RE_STORE = re.compile(r"mem 0x([0-9a-f]+) 0x([0-9a-f]+)\s*$")
MAGIC, SENTINEL = 0x53484B42, 0x5A5A5A5A


def fields_from_source(src):
    t = pathlib.Path(src).read_text()
    blk = t[t.index("FIELDS-BEGIN"):t.index("FIELDS-END")]
    return re.findall(r"X\((\w+)\)", blk)


def symbol(elf, name):
    pre = os.environ.get("RISCV")
    if not pre:
        sys.exit("RISCV is not set (source scripts/env-ubuntu.sh)")
    nm = subprocess.run([f"{pre}/bin/{os.environ.get('CV_SW_PREFIX', 'riscv-none-elf-')}nm", "-B", elf],
                        check=True, capture_output=True, text=True).stdout
    for line in nm.splitlines():
        p = line.split()
        if len(p) == 3 and p[2] == name:
            return int(p[0], 16)
    sys.exit(f"symbol {name} not found in {elf}")


def parse(log, elf, src):
    fields = fields_from_source(src)
    base = symbol(elf, "shake_report")
    top = base + 4 * len(fields)
    rep = {}
    with open(log, errors="replace") as f:
        for line in f:
            if not line.startswith("3 0x"):
                continue
            m = RE_COMMIT.match(line)
            if not m:
                continue
            sm = RE_STORE.search(m.group(3))
            if sm:
                a = int(sm.group(1), 16)
                if base <= a < top:
                    rep[fields[(a - base) // 4]] = int(sm.group(2), 16)
    missing = [k for k in fields if k not in rep]
    if missing:
        sys.exit(f"{log}: fields never written: {missing}")
    if rep["magic"] != MAGIC or rep["sentinel"] != SENTINEL:
        sys.exit(f"{log}: bad magic/sentinel")
    return rep


def derive(r):
    d = {}
    d["kf32_cycles_per_perm_warm"] = r["kf32_warm_x8"] / 8
    d["kf32_instr_per_perm_warm"] = r["kf32_warm_ins_x8"] / 8
    d["kf64_cycles_per_perm_warm"] = r["kf64_warm_x8"] / 8
    d["kf64_over_kf32"] = r["kf64_warm_x8"] / r["kf32_warm_x8"]
    for t in ("s128", "s256"):
        d[f"{t}_total"] = r[f"{t}_total"]
        d[f"{t}_perm_share"] = r[f"{t}_perm"] / (r[f"{t}_absorb"] + r[f"{t}_sq"])
    for t in ("mk", "md"):
        n = r[f"{t}_npoly"]
        d[f"{t}_cycles_per_poly"] = r[f"{t}_total"] / n
        d[f"{t}_perm_per_poly"] = (r[f"{t}_absorb_perm"] + r[f"{t}_sq_perm"]) / n
        d[f"{t}_absorb_nonperm_per_poly"] = (r[f"{t}_absorb"] - r[f"{t}_absorb_perm"]) / n
        d[f"{t}_squeeze_copy_per_poly"] = (r[f"{t}_sq"] - r[f"{t}_sq_perm"]) / n
        d[f"{t}_Cs_sample_per_poly"] = r[f"{t}_samp"] / n
        acc = (r[f"{t}_absorb"] + r[f"{t}_sq"] + r[f"{t}_samp"])
        d[f"{t}_residual_per_poly"] = (r[f"{t}_inst_total"] - acc) / n
        d[f"{t}_blocks_per_poly"] = r[f"{t}_blocks"] / n
    return d


def main():
    here = pathlib.Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--elf", required=True)
    ap.add_argument("--src", default=str(here / "shake_baseline.c"))
    ap.add_argument("--json")
    a = ap.parse_args()
    rep = parse(a.log, a.elf, a.src)
    der = derive(rep)
    print(f"correctness: errs_total={rep['errs_total']} (kf={rep['errs_kf']} s128={rep['errs_s128']} "
          f"s256={rep['errs_s256']} mk={rep['errs_mk']} md={rep['errs_md']})")
    print("--- raw report (all values are mcycle deltas unless named *_npoly/_blocks/_perms/_nperm/_ins) ---")
    for k, v in rep.items():
        print(f"{k:20s} {v}")
    print("--- derived (cycles) ---")
    for k, v in der.items():
        print(f"{k:32s} {v:.2f}")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps({"report": rep, "derived": der}, indent=1))
    sys.exit(0 if rep["errs_total"] == 0 else 1)


if __name__ == "__main__":
    main()
