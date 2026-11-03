#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: parse_chain.py
# Description: Print rep[] of chain{U}u{,_dbg}.c from the commit trace, and the
#              derived intervals (see reports/chain-pipeline.md section 5).
#
# Usage: parse_chain.py --log LOG --elf ELF [--json OUT]

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from report_words import read_words  # noqa: E402
from make_chain import R_FIELDS, MAGIC, golden  # noqa: E402

CHECKPOINTS = ([f"shat{j}" for j in range(5)] + [f"acc{j}" for j in range(5)] + ["red"] +
               [f"inv_L{l}" for l in range(8)] + ["scaled"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--elf", required=True)
    ap.add_argument("--json")
    ap.add_argument("--rows", type=int, default=6, help="k: output polynomials sharing one s (ML-DSA-65: 6)")
    a = ap.parse_args()
    w = read_words(a.log, a.elf, "rep", len(R_FIELDS))
    r = {f: w.get(i) for i, f in enumerate(R_FIELDS)}
    if r["magic"] != MAGIC or r["done"] != MAGIC:
        raise SystemExit(f"report incomplete: magic={r['magic']} done={r['done']}")
    for f in R_FIELDS:
        print(f"{f:16s} {r[f]}")
    if r["dbg_first_cp"] not in (None, 0, 0xFFFFFFFF):
        cp = r["dbg_first_cp"]
        print(f"first failing checkpoint: {cp} ({CHECKPOINTS[cp] if cp < len(CHECKPOINTS) else '?'}),"
              f" mask=0x{r['dbg_fail_mask']:08x}")
    if r["hw_errs"]:
        g = golden()["t"]
        i = r["first_bad_idx"]
        print(f"first bad t[{i}] hw={r['first_bad_hw']} gold={g[i] & 0xFFFFFFFF}")

    k = a.rows
    d = {}
    d["S_write"] = r["t_s_write"]
    d["S_kernel"] = r["t_s_cfg"] + r["t_s_run"]
    d["R_write"] = r["t_a_write"]
    d["R_cfg"] = sum(r[f"t_{g}_cfg"] for g in ("pwa", "red", "inv", "scl"))
    d["R_run"] = sum(r[f"t_{g}_run"] for g in ("pwa", "red", "inv", "scl"))
    d["R_read"] = r["t_read"]
    d["R_kernel"] = d["R_cfg"] + d["R_run"]
    d["R_total"] = d["R_write"] + d["R_kernel"] + d["R_read"]
    d["S_total"] = d["S_write"] + d["S_kernel"]
    d["per_poly_total"] = d["R_total"] + d["S_total"] / k
    d["per_poly_kernel"] = d["R_kernel"] + d["S_kernel"] / k
    d["sw_per_poly"] = r["sw_r"] + r["sw_s"] / k
    d["speedup_total"] = d["sw_per_poly"] / d["per_poly_total"]
    d["speedup_kernel"] = d["sw_per_poly"] / d["per_poly_kernel"]
    print("--- derived (k = %d rows share one s) ---" % k)
    for kk, v in d.items():
        print(f"{kk:16s} {v:.2f}" if isinstance(v, float) else f"{kk:16s} {v}")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps({"report": r, "derived": d}, indent=1) + "\n")


if __name__ == "__main__":
    main()
