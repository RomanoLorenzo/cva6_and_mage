#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: parse_bank_conflict.py
# Description: Extract bc_report[] of bank_conflict.c from the RVFI commit
#              trace that `make magesim` leaves in
#              out_<date>/veri-testharness_sim/bank_conflict.cv32a60x.log.
#              The last committed store to each report word wins.
#
# Usage: parse_bank_conflict.py --log LOG --elf ELF [--json OUT]

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys

BC_HDR, BC_FIELDS = 12, 12
HDR = ["magic", "n_modes", "map_err", "trap_mask", "trap_b0", "trap_b1",
       "cal_store_cyc", "cal_load_cyc", "cal_iters", "load_err", "done", "rsvd"]
FIELDS = ["mode", "errs", "first_idx", "first_hw", "first_gold", "accesses",
          "ext_rd_err", "ext_wr_lost", "win_cyc", "ham_cyc", "ham_iters",
          "sentinel"]
MODE_NAMES = ["BASE", "RD_TW", "WR_TW", "RD_SRC", "WR_SRC", "WR_DST",
              "CBASE", "CDISJ_RD", "CDISJ_WR", "BASE2"]
MAGIC = 0xBC0FF1C7
RE_STORE = re.compile(r"^3 0x[0-9a-f]+ \(0x[0-9a-f]+\).*mem 0x([0-9a-f]+) 0x([0-9a-f]+)\s*$")


def symbol(elf: str, name: str) -> int:
    riscv = os.environ.get("RISCV")
    if not riscv:
        raise SystemExit("RISCV is not set (source the environment first)")
    nm = f"{riscv}/bin/{os.environ.get('CV_SW_PREFIX', 'riscv-none-elf-')}nm"
    out = subprocess.run([nm, "-B", elf], check=True, capture_output=True,
                         text=True).stdout
    for line in out.splitlines():
        p = line.split()
        if len(p) == 3 and p[2] == name:
            return int(p[0], 16)
    raise SystemExit(f"symbol {name} not found in {elf}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--elf", required=True)
    ap.add_argument("--json")
    a = ap.parse_args()

    base = symbol(a.elf, "bc_report")
    words = {}
    with open(a.log, errors="replace") as f:
        for line in f:
            m = RE_STORE.match(line)
            if not m:
                continue
            addr = int(m.group(1), 16)
            off = addr - base
            if 0 <= off < 4 * (BC_HDR + BC_FIELDS * 16) and off % 4 == 0:
                words[off // 4] = int(m.group(2), 16) & 0xFFFFFFFF

    hdr = {k: words.get(i) for i, k in enumerate(HDR)}
    if hdr["magic"] != MAGIC or hdr["done"] != MAGIC:
        raise SystemExit(f"report incomplete: magic={hdr['magic']} done={hdr['done']}")
    modes = []
    for m in range(hdr["n_modes"]):
        rec = {k: words.get(BC_HDR + BC_FIELDS * m + i) for i, k in enumerate(FIELDS)}
        rec["name"] = MODE_NAMES[m] if m < len(MODE_NAMES) else f"M{m}"
        if rec["sentinel"] != (0x5E000000 | m):
            raise SystemExit(f"mode {m}: sentinel missing")
        modes.append(rec)

    res = {"header": hdr, "modes": modes}
    print(f"map_err={hdr['map_err']} trap: bank0={hdr['trap_b0']} bank1={hdr['trap_b1']} "
          f"load_err={hdr['load_err']}")
    print(f"IDLE calibration ({hdr['cal_iters']} iters x 8): store {hdr['cal_store_cyc']} cyc, "
          f"load {hdr['cal_load_cyc']} cyc")
    print(f"{'mode':9s} {'errs':>4s} {'acc':>5s} {'rd_err':>6s} {'wr_lost':>7s} "
          f"{'win':>6s} {'ham':>6s} {'iters':>5s} first(idx hw gold)")
    for r in modes:
        first = "-" if r["errs"] == 0 else \
            f"{r['first_idx']} 0x{r['first_hw']:08x} 0x{r['first_gold']:08x}"
        print(f"{r['name']:9s} {r['errs']:4d} {r['accesses']:5d} {r['ext_rd_err']:6d} "
              f"{r['ext_wr_lost']:7d} {r['win_cyc']:6d} {r['ham_cyc']:6d} "
              f"{r['ham_iters']:5d} {first}")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    main()
