#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: parse_vcd.py
# Description: Measure T_exec directly from a Verilator VCD (TRACE_FAST=1).
#
# Streams the VCD (it can be a named pipe, so the multi-GB dump never touches
# the disk) and keeps only two signals:
#   * Mage FSM state  (.../fsm_inst.state, pea_pkg::state_t: 0 IDLE, 1 EXEC, 2 DONE)
#   * CVA6 mcycle     (.../csr_regfile_i.cycle_q)
# For every EXEC episode it reports the number of clock cycles spent in EXEC and
# the value of mcycle when the FSM entered EXEC and when it entered DONE.
# Together with the mcycle stamps the program took around START->DONE
# (prof_report run_t0/run_t1) this splits each window exactly into
#   start latency   run_t0 -> FSM enters EXEC
#   T_exec          cycles in EXEC
#   detect latency  FSM enters DONE -> run_t1
#
# ariane_tb.cpp dumps at time 2*k on the falling and 2*k+1 on the rising
# edge, so one clock cycle is 2 time units.
#
# Usage: parse_vcd.py VCD [--json OUT]

import argparse
import json
import pathlib
import sys

FSM_SCOPE_TAIL = "fsm_inst"
FSM_VAR = "state"
CYC_SCOPE_TAIL = "csr_regfile_i"
CYC_VAR = "cycle_q"


def parse(path: str) -> dict:
    fsm_ids, cyc_ids = set(), set()
    scope = []
    fsm_paths, cyc_paths = [], []
    with open(path, "r", errors="replace") as f:
        # ---- header ----
        for line in f:
            tok = line.split()
            if not tok:
                continue
            if tok[0] == "$scope":
                scope.append(tok[2])
            elif tok[0] == "$upscope":
                scope.pop()
            elif tok[0] == "$var":
                # $var wire 2 # state [1:0] $end
                ident, name = tok[3], tok[4]
                if scope and scope[-1] == FSM_SCOPE_TAIL and name == FSM_VAR:
                    fsm_ids.add(ident)
                    fsm_paths.append(".".join(scope + [name]))
                elif scope and scope[-1] == CYC_SCOPE_TAIL and name == CYC_VAR:
                    cyc_ids.add(ident)
                    cyc_paths.append(".".join(scope + [name]))
            elif tok[0] == "$enddefinitions":
                break
        if not fsm_ids or not cyc_ids:
            raise SystemExit(f"signals not found: fsm={fsm_paths} cyc={cyc_paths}")
        # Verilator may alias the same net under several ids; any one will do,
        # but they must all be single nets of the same signal.
        fsm_id = sorted(fsm_ids)[0]
        cyc_id = sorted(cyc_ids)[0]

        # ---- value changes ----
        t = 0
        state = None
        cyc = 0
        pend_state = None
        events = []           # (time, new_state, mcycle at end of timestep)
        for line in f:
            c = line[0]
            if c == "#":
                if pend_state is not None:
                    events.append((t, pend_state, cyc))
                    pend_state = None
                t = int(line[1:])
            elif c == "b":
                sp = line.rfind(" ")
                ident = line[sp + 1:].rstrip("\n")
                if ident == fsm_id:
                    v = int(line[1:sp], 2)
                    if v != state:
                        state = v
                        pend_state = v
                elif ident == cyc_id:
                    cyc = int(line[1:sp], 2)
        if pend_state is not None:
            events.append((t, pend_state, cyc))

    episodes = []
    cur = None
    for (tm, st, mc) in events:
        if st == 1:
            cur = {"t_exec": tm, "mcycle_exec": mc}
        elif st == 2 and cur is not None:
            cur["t_done"] = tm
            cur["mcycle_done"] = mc
            cur["exec_cycles"] = (tm - cur["t_exec"]) // 2
            cur["exec_cycles_mcycle"] = mc - cur["mcycle_exec"]
            episodes.append(cur)
            cur = None
    return {"vcd": path, "fsm_signal": fsm_paths, "cycle_signal": cyc_paths,
            "episodes": episodes}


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
    if len(res["episodes"]) == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
