#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: parse_spm_copy.py
# Description: Print sc_report[] of spm_copy.c (cycles per 256-word transfer,
#              cold and warm I-cache, and cycles per word).
#
# Usage: parse_spm_copy.py --log LOG --elf ELF [--json OUT]

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "chain"))
from report_words import read_words  # noqa: E402

NAMES = ["W_LOOP", "W_MEMCPY", "W_UNROLL", "R_LOOP", "R_MEMCPY", "R_UNROLL", "R_BATCH8"]
MAGIC = 0x5C0C0BE7


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--elf", required=True)
    ap.add_argument("--json")
    a = ap.parse_args()
    nv = len(NAMES)
    w = read_words(a.log, a.elf, "sc_report", 2 + 4 * nv + 1)
    if w.get(0) != MAGIC or w.get(2 + 4 * nv) != MAGIC:
        raise SystemExit("report incomplete")
    res = []
    print(f"{'variant':9s} {'cold':>6s} {'warm':>6s} {'cold/w':>7s} {'warm/w':>7s} errs")
    for v, n in enumerate(NAMES):
        c, h, e, s = (w.get(2 + 4 * v + k) for k in range(4))
        if s != (0x5E000000 | v):
            raise SystemExit(f"{n}: sentinel missing")
        res.append({"variant": n, "cold": c, "warm": h, "errs": e})
        print(f"{n:9s} {c:6d} {h:6d} {c / 256:7.2f} {h / 256:7.2f} {e}")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    main()
