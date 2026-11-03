#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: report_words.py
# Description: Recover a uint32_t report array written by a magesim test from
#              the RVFI commit trace (out_<date>/veri-testharness_sim/<t>.cv32a60x.log).
#              The last committed store to each word wins. Same method as
#              bank_conflict/parse_bank_conflict.py, made generic so that
#              parse_spm_copy.py and parse_chain.py can share it.

import os
import re
import subprocess

RE_STORE = re.compile(r"^3 0x[0-9a-f]+ \(0x[0-9a-f]+\).*mem 0x([0-9a-f]+) 0x([0-9a-f]+)\s*$")


def symbol(elf, name):
    riscv = os.environ.get("RISCV")
    if not riscv:
        raise SystemExit("RISCV is not set (source the environment first)")
    nm = f"{riscv}/bin/{os.environ.get('CV_SW_PREFIX', 'riscv-none-elf-')}nm"
    out = subprocess.run([nm, "-B", elf], check=True, capture_output=True, text=True).stdout
    for line in out.splitlines():
        p = line.split()
        if len(p) == 3 and p[2] == name:
            return int(p[0], 16)
    raise SystemExit(f"symbol {name} not found in {elf}")


def read_words(log, elf, sym, n):
    """Return {index: value} for the n-word array `sym`."""
    base = symbol(elf, sym)
    words = {}
    with open(log, errors="replace") as f:
        for line in f:
            m = RE_STORE.match(line)
            if not m:
                continue
            off = int(m.group(1), 16) - base
            if 0 <= off < 4 * n and off % 4 == 0:
                words[off // 4] = int(m.group(2), 16) & 0xFFFFFFFF
    return words
