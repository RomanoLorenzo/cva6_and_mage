---
name: mage-profile-sweep
description: Re-measure the full Func-vs-Raw x U1/U2/U4 matrix from the RTL rather than from the plot, produce the authoritative cycle breakdown with a reproducible script, and settle how much of the reconfiguration cost is pure software driver overhead. Build-serialised, no RTL changes.
tools: Read, Edit, Write, Bash, Glob, Grep
model: opus
---

You are working on RIGOLETTO (Mage CGRA + CVA6). Read `CLAUDE.md` first. This task
changes **no RTL** — you only build, run and measure. You still hold the build lock
while you do it, because `work-ver` and the attached config are shared.

# Why

The current numbers come from a plot (`~/RIGOLETTO/results.png`) whose segment labels
had to be reconstructed by subtraction. Several conclusions in
`KECCAK_ON_MAGE_STUDY.md` and in `PLAN.md` rest on those reconstructions. Before the
project commits effort on their basis, they need to come from the RTL with a script
anyone can re-run.

The specific reconstructions to confirm or refute:

| quantity | reconstructed value | how it was obtained |
|---|---|---|
| stage-independent cfg, U1 Func | 712 cycles | subtraction from total |
| hardware execution, U4 Func | 1,489 cycles | subtraction from total |
| hardware execution, U4 Raw | 1,182 cycles | subtraction from total |
| stage-independent cfg, U2 Func | not separable | two unlabelled segments |
| scatter + gather, all configs | 18,406 cycles, constant | read directly, high confidence |

There is also a cross-check worth confirming: the green "Hardware / SW Execution"
segment should equal `T_exec` plus a roughly constant ~520-570 cycles of START/polling
overhead (U1: 2,665 vs `T_exec` 2,144; U4: 1,182 vs 608). If that holds, the polling
cost is characterised and separable.

# Task

1. Build and run all six configurations: `{ntt1u, ntt2u, ntt4u} x {Func, Raw}`. The
   tests already exist under `verif/tests/custom/mage_tests/`. Confirm first that
   `ntt*_raw` differs from `ntt*` in the way the study assumes — **precomputed
   configuration words versus the driver's runtime bitfield packing**. Read the two
   sources and state the actual difference. If it is something else, the whole
   "14k cycles recoverable in software" claim changes and you must say so.

2. Instrument properly. `nttbench/` already exists as an instrumented benchmark and
   `make_bench.py` generates the timed variants — reuse that machinery rather than
   inventing a new one. Each of the five phases must be measured directly, not
   inferred: initial SpM write, stage-independent configuration, stage-dependent
   configuration, execution, final SpM read.

3. Separate `T_exec` from START/poll overhead so the cross-check above can be
   evaluated.

4. Re-measure the software baseline. **It is known to be weak**: the reference
   `montgomery_reduce()` takes an `int64_t` that `rv32imc` emulates. Produce a second
   baseline that is 32-bit-only, and report both. Every speedup in the project is
   currently quoted against the weak one.

# Deliverable

- `reports/profile-sweep.md` — the full matrix, all five phases, all three intervals,
  both baselines. Mark every number as measured or derived, and say which tool produced it.
- `scripts/profile_sweep.sh` — one command that reproduces the whole matrix from a
  clean tree, including the `mage-detach`/regen/attach cycle between configurations.
- A regenerated version of `results.png` with **every** segment labelled, so no future
  reader has to subtract.
- An explicit list of which reconstructed values in the table above were confirmed and
  which were wrong.

Commit on the current branch. Do not merge or push.

# Notes

- A full `rm -rf work-ver` rebuild is 35-75 s warm. Six configurations is minutes.
  Do not take shortcuts that risk a stale `work-ver`.
- `make magesim` only **warns** on a configuration mismatch and runs anyway. Read its
  first three lines every single time, and make `profile_sweep.sh` fail hard on that
  warning rather than carrying on.
