#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: aggregate.py
# Description: Combine the per-run JSON files written by profile_sweep.sh into
#              summary.json and the markdown tables of reports/profile-sweep.md.
#
#   M = measured: a number read directly from mcycle (by the program, and
#       cross-checked against the RVFI commit trace by parse_log.py), from the
#       commit trace itself (instruction / MMIO counts), or from the VCD
#       (FSM cycles in EXEC, parse_vcd.py).
#   D = derived: arithmetic on measured numbers. The formula is given.
#
# Usage: aggregate.py DATA_DIR [--md OUT.md] [--opt O0|O2]
#
# --opt only changes the labels of the software baselines: in a whole-file -O2
# build (profile_sweep.sh OPT=-O2) every baseline is compiled at -O2, so A and D
# are the same int64_t code and B and C the same 32-bit-only code.

import argparse
import json
import pathlib

UNITS = (1, 2, 4)
VARIANTS = ("func", "raw")
VNAME = {"func": "Func", "raw": "Raw"}

# Software baseline labels, by the optimisation level of the whole build.
SW_LABELS = {
    "O0": {
        "sw_ref":   ("A", "reference ntt(), int64_t montgomery, -O0", "reference, weak", "reference, int64, -O0"),
        "sw32_o0":  ("B", "32-bit-only (mul/mulh), -O0", "32-bit, -O0", "32-bit only, -O0"),
        "sw32_o2":  ("C", "32-bit-only (mul/mulh), -O2", "32-bit, -O2", "32-bit only, -O2"),
        "swref_o2": ("D", "reference int64_t arithmetic, -O2", "int64, -O2", "reference, int64, -O2"),
    },
    "O2": {
        "sw_ref":   ("A2", "reference ntt(), int64_t montgomery, whole-file -O2", "int64, -O2", "reference ntt(), int64, -O2"),
        "sw32_o0":  ("B2", "32-bit-only ntt32() (mul/mulh), whole-file -O2", "32-bit, -O2", "ntt32(), 32-bit, -O2"),
        "sw32_o2":  ("C2", "32-bit-only ntt32_o2(), whole-file -O2 (+ optimize(O2) attribute)", "32-bit, -O2", "ntt32_o2(), 32-bit, -O2"),
        "swref_o2": ("D2", "int64_t ntt_ref_o2(), whole-file -O2 (+ optimize(O2) attribute)", "int64, -O2", "ntt_ref_o2(), int64, -O2"),
    },
}


def load(d: pathlib.Path, name: str):
    p = d / name
    return json.loads(p.read_text()) if p.exists() else None


def build(d: pathlib.Path, opt: str = "O0") -> dict:
    out = {"opt": opt, "configs": {}, "legacy_nttb": {}}
    for u in UNITS:
        nb = load(d, f"u{u}_nttb.json")
        if nb:
            out["legacy_nttb"][u] = nb["report"]
        for v in VARIANTS:
            p = load(d, f"u{u}_{v}_nttp.json")
            if p is None:
                continue
            tr = load(d, f"u{u}_{v}_traced.json")
            vcd = load(d, f"u{u}_{v}_vcd.json")
            r, w = p["report"], p["windows"]
            c = {"U": u, "variant": v}
            c["scatter"] = r["t_load"]
            c["cfg_static"] = r["t_cfg_static"]
            c["cfg_stage"] = r["t_cfg_stage"]
            c["run"] = r["t_run"]
            c["gather"] = r["t_read"]
            c["zeta_preload"] = r["t_zeta"]
            c["pong_clear"] = r["t_clear"]
            c["hw_errs"] = r["hw_errs"]
            if "host_check" in p:
                c["host_check"] = p["host_check"]
            c["cfg_s"] = [r[f"cfg_s{s}"] for s in range(8)]
            c["run_s"] = [r[f"run_s{s}"] for s in range(8)]
            for k in ("sw_ref", "sw32_o0", "sw32_o2", "swref_o2"):
                c[k] = r[f"{k}_cyc"]
                c[k + "_ins"] = r[f"{k}_ins"]
                if k != "sw_ref":
                    c[k + "_errs"] = r[f"{k}_errs"]
            # MMIO counts from the commit trace
            c["mmio"] = {
                "cfg_static_st": w["t_cfg_static"]["ctrl_st"],
                "cfg_static_ld": w["t_cfg_static"]["ctrl_ld"],
                "cfg_stage_st": sum(w[f"cfg_s{s}"]["ctrl_st"] for s in range(8)),
                "cfg_stage_ld": sum(w[f"cfg_s{s}"]["ctrl_ld"] for s in range(8)),
                "cfg_stage_instr": sum(w[f"cfg_s{s}"]["instr"] for s in range(8)),
                "cfg_static_instr": w["t_cfg_static"]["instr"],
                "run_polls": sum(w[f"run_s{s}"]["ctrl_ld"] for s in range(8)),
                "run_st": sum(w[f"run_s{s}"]["ctrl_st"] for s in range(8)),
                "scatter_spm_st": w["t_load"]["spm_st"],
                "gather_spm_ld": w["t_read"]["spm_ld"],
            }
            # Legacy intervals (as in nttb{U}u / the paper): no cfg_static.
            c["T_kernel_legacy"] = c["cfg_stage"] + c["run"]
            c["T_total_legacy"] = c["scatter"] + c["cfg_stage"] + c["run"] + c["gather"]
            # Intervals used in this report: every phase a single transform pays.
            c["T_kernel"] = c["cfg_static"] + c["cfg_stage"] + c["run"]
            c["T_total"] = c["scatter"] + c["T_kernel"] + c["gather"]
            if tr and vcd:
                eps = vcd["episodes"]
                xr = tr["report"]
                assert len(eps) == 8, f"U{u} {v}: {len(eps)} EXEC episodes"
                # The traced model must reproduce the untraced run exactly,
                # otherwise the VCD split would not apply to the numbers above.
                c["traced_equals_untraced"] = (xr == r)
                c["exec_s"] = [e["exec_cycles"] for e in eps]
                c["T_exec"] = sum(c["exec_s"])
                c["start_lat_s"] = [eps[s]["mcycle_exec"] - xr[f"run_t0_s{s}"]
                                    for s in range(8)]
                c["detect_lat_s"] = [xr[f"run_t1_s{s}"] - eps[s]["mcycle_done"]
                                     for s in range(8)]
                # identity check: window = start latency + T_exec + detect latency
                for s in range(8):
                    tot = c["start_lat_s"][s] + c["exec_s"][s] + c["detect_lat_s"][s]
                    assert tot == xr[f"run_s{s}"], (u, v, s, tot, xr[f"run_s{s}"])
                c["start_lat"] = sum(c["start_lat_s"])
                c["detect_lat"] = sum(c["detect_lat_s"])
                c["overhead"] = xr["t_run"] - c["T_exec"]
            out["configs"][f"U{u}_{v}"] = c
    return out


def fmt(n):
    return f"{n:,}" if isinstance(n, int) else n


def markdown(s: dict) -> str:
    C = s["configs"]
    keys = [f"U{u}_{v}" for u in UNITS for v in VARIANTS if f"U{u}_{v}" in C]
    hdr = "| | " + " | ".join(f"U{C[k]['U']} {VNAME[C[k]['variant']]}" for k in keys) + " |"
    sep = "|---|" + "---:|" * len(keys)
    L = []

    def row(label, f):
        vals = []
        for k in keys:
            try:
                vals.append(fmt(f(C[k])))
            except KeyError:
                vals.append("n/a")
        L.append(f"| {label} | " + " | ".join(vals) + " |")

    L.append("### Phases (cycles)\n")
    L.append(hdr)
    L.append(sep)
    row("1. initial SpM write (scatter) [M]", lambda c: c["scatter"])
    row("2. stage-independent cfg [M]", lambda c: c["cfg_static"])
    row("3. stage-dependent cfg, 8 layers [M]", lambda c: c["cfg_stage"])
    row("4. START->DONE window, 8 layers [M]", lambda c: c["run"])
    row("4a. of which T_exec (FSM in EXEC) [M, VCD]", lambda c: c["T_exec"])
    row("4b. of which START/poll overhead [D = 4 - 4a]", lambda c: c["overhead"])
    row("4b.i START latency, 8 layers [M, VCD+mcycle]", lambda c: c["start_lat"])
    row("4b.ii DONE detection latency, 8 layers [M, VCD+mcycle]", lambda c: c["detect_lat"])
    row("5. final SpM read (gather) [M]", lambda c: c["gather"])
    row("scatter + gather [D = 1 + 5]", lambda c: c["scatter"] + c["gather"])
    L.append("")
    L.append("traced run identical to untraced run (all prof_report fields): "
             + ", ".join(f"U{C[k]['U']} {VNAME[C[k]['variant']]}: {C[k].get('traced_equals_untraced', 'n/a')}" for k in keys) + "\n")
    L.append("### Intervals (cycles)\n")
    L.append(hdr)
    L.append(sep)
    row("T_exec [M, VCD]", lambda c: c["T_exec"])
    row("T_kernel = 2+3+4 [D]", lambda c: c["T_kernel"])
    row("**T_total** = 1+2+3+4+5 [D]", lambda c: f"**{c['T_total']:,}**")
    row("T_kernel legacy = 3+4 (paper, no cfg_static) [D]", lambda c: c["T_kernel_legacy"])
    row("T_total legacy = 1+3+4+5 (paper, no cfg_static) [D]", lambda c: c["T_total_legacy"])
    L.append("")
    L.append("### Outside T_total (one-off / test-only) (cycles)\n")
    L.append(hdr)
    L.append(sep)
    row("twiddle preload [M]", lambda c: c["zeta_preload"])
    row("Pong poison (test-only) [M]", lambda c: c["pong_clear"])
    L.append("")
    L.append("### START->DONE split per layer, traced run of the same binary (cycles, layers 0..7)\n")
    L.append("| config | T_exec per layer [M, VCD] | START latency: t0 -> FSM enters EXEC [M] | DONE latency: FSM enters DONE -> t1 [M] | window [M] |")
    L.append("|---|---|---|---|---|")
    for k in keys:
        c = C[k]
        if "exec_s" not in c:
            continue
        L.append(f"| U{c['U']} {VNAME[c['variant']]} | {c['exec_s']} | {c['start_lat_s']} | "
                 f"{c['detect_lat_s']} | {c['run_s']} |")
    L.append("")
    L.append("### Per-layer cost in the profiled run (cycles, layers 0..7)\n")
    L.append("| config | stage-dependent cfg [M] | START->DONE [M] |")
    L.append("|---|---|---|")
    for k in keys:
        c = C[k]
        L.append(f"| U{c['U']} {VNAME[c['variant']]} | {c['cfg_s']} | {c['run_s']} |")
    L.append("")
    L.append("### MMIO traffic (commit trace, counts) [M]\n")
    L.append(hdr)
    L.append(sep)
    row("stage-independent cfg: ctrl stores", lambda c: c["mmio"]["cfg_static_st"])
    row("stage-independent cfg: ctrl loads", lambda c: c["mmio"]["cfg_static_ld"])
    row("stage-independent cfg: instructions", lambda c: c["mmio"]["cfg_static_instr"])
    row("stage-dependent cfg: ctrl stores (8 layers)", lambda c: c["mmio"]["cfg_stage_st"])
    row("stage-dependent cfg: ctrl loads (8 layers)", lambda c: c["mmio"]["cfg_stage_ld"])
    row("stage-dependent cfg: instructions (8 layers)", lambda c: c["mmio"]["cfg_stage_instr"])
    row("START->DONE: STATUS polls (8 layers)", lambda c: c["mmio"]["run_polls"])
    row("scatter: SpM stores", lambda c: c["mmio"]["scatter_spm_st"])
    row("gather: SpM loads", lambda c: c["mmio"]["gather_spm_ld"])
    L.append("")
    L.append("### Software baselines (cycles, same binary, CVA6 cv32a60x) [M]\n")
    L.append(hdr)
    L.append(sep)
    lab = SW_LABELS[s.get("opt", "O0")]
    for k in ("sw_ref", "sw32_o0", "sw32_o2", "swref_o2"):
        row(f"{lab[k][0]}. {lab[k][1]}", lambda c, k=k: c[k])
    row(f"{lab['sw32_o0'][0]}/{lab['sw32_o2'][0]}/{lab['swref_o2'][0]} mismatches vs {lab['sw_ref'][0]}",
        lambda c: f"{c['sw32_o0_errs']}/{c['sw32_o2_errs']}/{c['swref_o2_errs']}")
    row(f"HW mismatches vs {lab['sw_ref'][0]}", lambda c: c["hw_errs"])
    row("hw_out / gold_out mismatches vs host NTT (trace) [M]",
        lambda c: f"{c['host_check']['hw_out_vs_host_mismatches']}/{c['host_check']['gold_out_vs_host_mismatches']}")
    L.append("")
    L.append("### Speedup on T_total (D = baseline / T_total)\n")
    L.append(hdr)
    L.append(sep)
    for k in ("sw_ref", "sw32_o0", "sw32_o2", "swref_o2"):
        row(f"vs {lab[k][0]} ({lab[k][2]})", lambda c, k=k: f"{c[k] / c['T_total']:.2f}x")
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("--md")
    ap.add_argument("--opt", default="O0", choices=sorted(SW_LABELS))
    a = ap.parse_args()
    d = pathlib.Path(a.data)
    s = build(d, a.opt)
    (d / "summary.json").write_text(json.dumps(s, indent=1) + "\n")
    md = markdown(s)
    if a.md:
        pathlib.Path(a.md).write_text(md + "\n")
    else:
        print(md)


if __name__ == "__main__":
    main()
