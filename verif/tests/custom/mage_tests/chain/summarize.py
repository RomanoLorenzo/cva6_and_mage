#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: summarize.py
# Description: Tables of reports/chain-pipeline.md from reports/chain-pipeline-data/
#              (parse_chain.py JSON + parse_vcd.py JSON of the traced runs).
#
# Usage: summarize.py [DATA_DIR]

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[5]
D = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "reports" / "chain-pipeline-data"
K = 6          # ML-DSA-65: k = 6 output polynomials share one s
# kernel order in the program: 40 FWD, then PWA x5, RED, INV x8, SCL
KINDS = ["FWD"] * 40 + ["PWA"] * 5 + ["RED"] + ["INV"] * 8 + ["SCL"]


def load(name):
    p = D / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else None


def texec(U):
    v = load(f"chain{U}u_vcd")
    if not v:
        return None
    ep = [e["exec_cycles"] for e in v["episodes"]]
    assert len(ep) == len(KINDS), len(ep)
    out = {}
    for k, c in zip(KINDS, ep):
        out.setdefault(k, []).append(c)
    return out


def main():
    rows = []
    for U in (1, 2, 4):
        for var in ("", "_ii1"):
            j = load(f"chain{U}u{var}")
            if not j:
                continue
            r, d = j["report"], j["derived"]
            te = texec(U) if var == "" else None
            rows.append((U, var, r, d, te))

    print("## per-kind T_exec (VCD, II=2 builds)")
    for U, var, r, d, te in rows:
        if te:
            print(f"U{U}: " + ", ".join(f"{k} {sorted(set(v))} x{len(v)} = {sum(v)}" for k, v in te.items()))

    print("\n## main table")
    hdr = ["U", "II", "S write", "S cfg", "S START->DONE", "S T_exec", "A write", "R cfg",
           "R START->DONE", "R T_exec", "read", "R T_kernel", "R T_total",
           "per-poly T_exec", "per-poly T_kernel", "per-poly T_total", "SW per poly",
           "x T_total", "x T_kernel", "x T_exec", "hw_errs", "sw_errs"]
    print("| " + " | ".join(hdr) + " |")
    print("|" + "---|" * len(hdr))
    for U, var, r, d, te in rows:
        s_te = sum(te["FWD"]) if te else None
        r_te = sum(sum(te[k]) for k in ("PWA", "RED", "INV", "SCL")) if te else None
        pp_te = (r_te + s_te / K) if te else None
        sw = d["sw_per_poly"]
        vals = [U, "2" if var == "" else "1*", r["t_s_write"], r["t_s_cfg"], r["t_s_run"], s_te,
                r["t_a_write"], d["R_cfg"], d["R_run"], r_te, r["t_read"], d["R_kernel"], d["R_total"],
                round(pp_te) if pp_te else None, round(d["per_poly_kernel"]), round(d["per_poly_total"]),
                round(sw), f"{sw / d['per_poly_total']:.2f}", f"{sw / d['per_poly_kernel']:.2f}",
                f"{sw / pp_te:.1f}" if pp_te else "-", r["hw_errs"], r["sw_errs"]]
        print("| " + " | ".join("-" if v is None else str(v) for v in vals) + " |")

    print("\n## R-phase by kernel kind (cfg / START->DONE / T_exec)")
    for U, var, r, d, te in rows:
        parts = []
        for k in ("pwa", "red", "inv", "scl"):
            t = sum(te[k.upper()]) if te else None
            parts.append(f"{k.upper()} {r[f't_{k}_cfg']}/{r[f't_{k}_run']}/{t if t is not None else '-'}")
        print(f"U{U} II={'2' if var == '' else '1*'}: " + "; ".join(parts) +
              f"; writes S={r['n_writes_s']} R={r['n_writes_r']}")

    print("\n## software baseline (same binary, -O2, 32-bit), cycles")
    for U, var, r, d, te in rows:
        print(f"U{U}{var}: sw_s (5 x ntt32) {r['sw_s']}, sw_r (pw_acc + reduce + invntt32) {r['sw_r']}, "
              f"sw_r with int64 montgomery_reduce {r['sw_ref64_r']}")


if __name__ == "__main__":
    main()
