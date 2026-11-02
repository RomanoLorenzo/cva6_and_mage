#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: vcd_collisions.py
# Description: Count, per EXEC episode, the SpM bank collisions between the
#              AGU and the external port, from a Verilator VCD (TRACE_FAST=1).
#              The VCD can be a named pipe, so the dump never touches the disk.
#
# Signals (all inside dmem_decoder_inst):
#   state_i           Mage FSM state (0 IDLE, 1 EXEC, 2 DONE)
#   agu_dmem_req_i    per-bank AGU request
#   agu_dmem_we_i     per-bank AGU write enable
#   ext_dmem_req      per-bank external request (after address decoding)
#   ext_dmem_we_i     external write enable
#
# A cycle is sampled once per rising edge. ariane_tb.cpp dumps at time 2*k on
# the falling and 2*k+1 on the rising edge, so the values present at an even
# timestamp are the settled values of the cycle that ends at the next rising
# edge.
#
# Per episode it reports: cycles in EXEC; per bank, AGU requests, external
# requests and collisions (both requesting the same bank in the same cycle),
# with collisions split into AGU-write (the AGU write is not performed) and
# AGU-read (the AGU receives data for another address).
#
# Usage: vcd_collisions.py VCD [--json OUT]

import argparse
import json
import pathlib
import sys

SCOPE = "dmem_decoder_inst"
WANT = {"state_i", "agu_dmem_req_i", "agu_dmem_we_i", "ext_dmem_req", "ext_dmem_we_i",
        "ext_dmem_req_i"}
# Present only with the ext-stall fix applied (reports/bank-conflict.md section 5)
OPTIONAL = {"ext_conflict"}


def parse(path):
    ids = {}
    widths = {}
    scope = []
    with open(path, "r", errors="replace") as f:
        for line in f:
            tok = line.split()
            if not tok:
                continue
            if tok[0] == "$scope":
                scope.append(tok[2])
            elif tok[0] == "$upscope":
                scope.pop()
            elif tok[0] == "$var":
                ident, name = tok[3], tok[4]
                if scope and scope[-1] == SCOPE and name in (WANT | OPTIONAL) and name not in ids.values():
                    ids[ident] = name
                    widths[name] = int(tok[2])
            elif tok[0] == "$enddefinitions":
                break
        missing = WANT - set(ids.values())
        if missing:
            raise SystemExit(f"signals not found in {SCOPE}: {sorted(missing)}")
        nb = widths["agu_dmem_req_i"]
        val = {n: 0 for n in WANT | OPTIONAL}
        episodes = []
        cur = None
        # Raw external request (before bank decoding), whole simulation:
        # cycles with req high and number of 0->1 edges, split by we.
        glob = {"ext_req_cycles_rd": 0, "ext_req_cycles_wr": 0,
                "ext_req_pulses_rd": 0, "ext_req_pulses_wr": 0,
                "ext_req_maxrun": 0}
        run = [0]

        def sample():
            nonlocal cur
            r = val["ext_dmem_req_i"]
            wr = val["ext_dmem_we_i"]
            if r:
                glob["ext_req_cycles_wr" if wr else "ext_req_cycles_rd"] += 1
                if run[0] == 0:
                    glob["ext_req_pulses_wr" if wr else "ext_req_pulses_rd"] += 1
                run[0] += 1
                glob["ext_req_maxrun"] = max(glob["ext_req_maxrun"], run[0])
            else:
                run[0] = 0
            st = val["state_i"]
            if st == 1:
                if cur is None:
                    cur = {"exec_cycles": 0, "ext_raw_cycles": 0, "ext_stall_cycles": 0,
                           "agu_req": [0] * nb, "ext_req": [0] * nb,
                           "coll": [0] * nb, "coll_agu_wr": [0] * nb,
                           "coll_agu_rd": [0] * nb, "coll_ext_wr": [0] * nb}
                cur["exec_cycles"] += 1
                cur["ext_raw_cycles"] += 1 if r else 0
                cur["ext_stall_cycles"] += val["ext_conflict"]
                a, w, e = val["agu_dmem_req_i"], val["agu_dmem_we_i"], val["ext_dmem_req"]
                for b in range(nb):
                    ab, eb = (a >> b) & 1, (e >> b) & 1
                    cur["agu_req"][b] += ab
                    cur["ext_req"][b] += eb
                    if ab and eb:
                        cur["coll"][b] += 1
                        if (w >> b) & 1:
                            cur["coll_agu_wr"][b] += 1
                        else:
                            cur["coll_agu_rd"][b] += 1
                        if val["ext_dmem_we_i"]:
                            cur["coll_ext_wr"][b] += 1
            elif cur is not None:
                episodes.append(cur)
                cur = None

        t_prev = None
        for line in f:
            c = line[0]
            if c == "#":
                t = int(line[1:])
                if t_prev is not None:
                    # values hold from t_prev until t: one sample per even
                    # timestamp in [t_prev, t)
                    first = t_prev if t_prev % 2 == 0 else t_prev + 1
                    for _ in range(first, t, 2):
                        sample()
                t_prev = t
            elif c == "b":
                sp = line.rfind(" ")
                ident = line[sp + 1:].rstrip("\n")
                n = ids.get(ident)
                if n is not None:
                    v = line[1:sp]
                    val[n] = int(v.replace("x", "0").replace("z", "0"), 2)
            elif c in "01xz":
                ident = line[1:].rstrip("\n")
                n = ids.get(ident)
                if n is not None:
                    val[n] = 1 if c == "1" else 0
        if cur is not None:
            episodes.append(cur)
    return {"vcd": path, "n_banks": nb, "has_ext_conflict": "ext_conflict" in ids.values(), "global": glob, "episodes": episodes}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("vcd")
    ap.add_argument("--json")
    a = ap.parse_args()
    res = parse(a.vcd)
    txt = json.dumps(res, indent=1)
    if a.json:
        pathlib.Path(a.json).write_text(txt + "\n")
    else:
        print(txt)
    if not res["episodes"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
