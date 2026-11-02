#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: parse_log.py
# Description: Extract the profile of one nttp/nttb run from the RVFI
#              commit trace that `make magesim` leaves in
#              out_<date>/veri-testharness_sim/<test>.cv32a60x.log.
#
#  1. prof_report[] (nttp) or DRAM_BASE[] (nttb): the mcycle deltas the
#     program computed itself. These are the authoritative cycle counts.
#  2. Independently of 1, every committed `csrr mcycle` is located in the trace
#     with its value. The program reads mcycle exactly twice per timed window
#     and never shares a read between windows, so consecutive pairs are the
#     windows, in program order. For each window the trace also gives the
#     committed instructions and the loads/stores to the Mage control port
#     (0x5xxx_xxxx) and to the SpM (0xFxxx_xxxx). The pair deltas must equal
#     the program's own numbers; this is checked.
#
# Usage: parse_log.py --log LOG --elf ELF --kind {nttp,nttb} [--json OUT]

import argparse
import json
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]
                       / "verif" / "tests" / "custom" / "mage_tests"))
from make_bench import PROF_FIELDS, PROF_MAGIC  # noqa: E402

STAGE_WINDOWS = [w for s in range(8) for w in (f"cfg_s{s}", f"run_s{s}")]
WINDOWS = {
    "nttp": ["sw_ref", "t_zeta", "t_clear", "t_cfg_static", "t_load"]
            + STAGE_WINDOWS + ["t_read", "sw32_o0", "sw32_o2", "swref_o2"],
    "nttb": ["sw_ref", "t_zeta", "t_clear", "t_cfg_static", "t_load"]
            + STAGE_WINDOWS + ["t_read"],
}
# Legacy DRAM_BASE layout of nttb{U}u (make_bench.py MAIN).
NTTB_FIELDS = ["verdict", "hw_errs", "sw_ref_cyc", "sw_ref_ins", "t_run",
               "t_cfg_stage", "t_load", "t_read", "t_zeta", "t_clear",
               "t_cfg_static", "t_kernel_legacy", "t_total_legacy",
               "run_s0", "cfg_s0", "sentinel"]

RE_COMMIT = re.compile(r"^3 0x([0-9a-f]+) \((0x[0-9a-f]+)\)(.*)$")
RE_STORE = re.compile(r"mem 0x([0-9a-f]+) 0x([0-9a-f]+)\s*$")
RE_LOAD = re.compile(r"x\s*\d+ 0x[0-9a-f]+ mem 0x([0-9a-f]+)\s*$")
RE_REGWB = re.compile(r"x\s*(\d+) 0x([0-9a-f]+)")


def symbol(elf: str, name: str) -> int:
    nm = subprocess.run([f"{_riscv_prefix()}nm", "-B", elf], check=True,
                        capture_output=True, text=True).stdout
    for line in nm.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2] == name:
            return int(parts[0], 16)
    raise SystemExit(f"symbol {name} not found in {elf}")


def _riscv_prefix() -> str:
    import os
    riscv = os.environ.get("RISCV")
    if not riscv:
        raise SystemExit("RISCV is not set (source the environment first)")
    return f"{riscv}/bin/{os.environ.get('CV_SW_PREFIX', 'riscv-none-elf-')}"


def mcycle_pcs(elf: str) -> set:
    """PCs of every csrr that reads mcycle (CSR 0xb00)."""
    dis = subprocess.run([f"{_riscv_prefix()}objdump", "-d", elf], check=True,
                         capture_output=True, text=True).stdout
    pcs = set()
    for line in dis.splitlines():
        m = re.match(r"\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+csrr", line)
        if m and (int(m.group(2), 16) >> 20) == 0xB00:
            pcs.add(int(m.group(1), 16))
    return pcs


def parse(log: str, elf: str, kind: str) -> dict:
    if kind == "nttb":
        base, fields = 0x80000000, NTTB_FIELDS
    else:
        base, fields = symbol(elf, "prof_report"), PROF_FIELDS
    top = base + 4 * len(fields)
    cyc_pcs = mcycle_pcs(elf)

    report = {}
    reads = []          # (mcycle value, instr index)
    # per-instruction-index running counters, sampled at each mcycle read
    n_instr = n_ctrl_st = n_ctrl_ld = n_spm_st = n_spm_ld = 0
    samples = []
    with open(log, errors="replace") as f:
        for line in f:
            if not line.startswith("3 0x"):
                continue
            m = RE_COMMIT.match(line)
            if not m:
                continue
            n_instr += 1
            pc, rest = int(m.group(1), 16), m.group(3)
            sm = RE_STORE.search(rest)
            if sm:
                addr = int(sm.group(1), 16)
                if base <= addr < top:
                    report[fields[(addr - base) // 4]] = int(sm.group(2), 16)
                if (addr >> 28) == 0x5:
                    n_ctrl_st += 1
                elif (addr >> 28) == 0xF:
                    n_spm_st += 1
            else:
                lm = RE_LOAD.search(rest)
                if lm:
                    addr = int(lm.group(1), 16)
                    if (addr >> 28) == 0x5:
                        n_ctrl_ld += 1
                    elif (addr >> 28) == 0xF:
                        n_spm_ld += 1
            if pc in cyc_pcs:
                wb = RE_REGWB.search(rest)
                if wb:
                    samples.append((int(wb.group(2), 16), n_instr,
                                    n_ctrl_st, n_ctrl_ld, n_spm_st, n_spm_ld))

    missing = [k for k in fields if k not in report]
    if missing:
        raise SystemExit(f"{log}: report fields never written: {missing}")
    if kind != "nttb" and report["magic"] != PROF_MAGIC:
        raise SystemExit(f"{log}: bad magic {report['magic']:#x}")
    if report["sentinel"] != 0x5A5A5A5A:
        raise SystemExit(f"{log}: bad sentinel")

    names = WINDOWS[kind]
    if len(samples) != 2 * len(names):
        raise SystemExit(f"{log}: {len(samples)} mcycle reads, expected "
                         f"{2 * len(names)} for kind {kind}")
    windows = {}
    for i, name in enumerate(names):
        a, b = samples[2 * i], samples[2 * i + 1]
        windows[name] = {
            "cycles": (b[0] - a[0]) & 0xFFFFFFFF,
            "mcycle_t0": a[0],
            # the instruction count excludes the closing csrr itself
            "instr": b[1] - a[1] - 1,
            "ctrl_st": b[2] - a[2], "ctrl_ld": b[3] - a[3],
            "spm_st": b[4] - a[4], "spm_ld": b[5] - a[5],
        }

    # Cross-check: the trace pair deltas against the program's own numbers.
    prog = dict(report)
    if kind == "nttb":
        prog["sw_ref"] = report["sw_ref_cyc"]
    else:
        for k in ("sw_ref", "sw32_o0", "sw32_o2", "swref_o2"):
            prog[k] = report[f"{k}_cyc"]
    mism = []
    for name, w in windows.items():
        if name in prog and prog[name] != w["cycles"]:
            mism.append((name, prog[name], w["cycles"]))
    if mism:
        raise SystemExit(f"{log}: trace/program mismatch: {mism}")

    return {"log": log, "elf": elf, "kind": kind, "report": report,
            "windows": windows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--elf", required=True)
    ap.add_argument("--kind", required=True, choices=sorted(WINDOWS))
    ap.add_argument("--json")
    a = ap.parse_args()
    res = parse(a.log, a.elf, a.kind)
    txt = json.dumps(res, indent=1)
    if a.json:
        pathlib.Path(a.json).write_text(txt + "\n")
    else:
        print(txt)


if __name__ == "__main__":
    main()
