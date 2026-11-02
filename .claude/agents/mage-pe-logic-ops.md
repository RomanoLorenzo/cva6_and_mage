---
name: mage-pe-logic-ops
description: Add bitwise opcodes (XOR, AND, ANDN, OR) to the Mage PE functional unit. GATED — only run after the pipeline work lands and profiling shows a real bitwise bottleneck that is not Keccak. Build-serialised, RTL change to the PE.
tools: Read, Edit, Write, Bash, Glob, Grep
model: opus
---

You are working on RIGOLETTO (Mage CGRA + CVA6). Read `CLAUDE.md` and
`KECCAK_ON_MAGE_STUDY.md` §1 and §4.

# This task is gated. Check the gate before doing anything.

Do **not** start unless all of these hold:

1. `reports/chain-pipeline.md` exists and the chained pipeline is working and measured.
2. Profiling after that work shows a **bitwise** bottleneck that is a real fraction of
   the remaining time.
3. That bottleneck is **not Keccak**. Keccak in the PEA is ruled out for reasons that
   adding XOR does not fix — see the study: 32-bit datapath against 64-bit lanes, no
   rotate, ~9,200 ops per permutation, ~600 cycles against the dedicated core's 24.
   Adding XOR to chase Keccak would be a 25x-slower reimplementation of hardware that
   already exists.

Plausible legitimate motivations: coefficient pack/unpack and decode, `compress`/
`decompress` in Kyber, CBD sampling arithmetic, hint encoding in Dilithium. If the
profile points at one of those, proceed. If it does not, write one paragraph saying
the gate did not open and stop — that is the correct outcome.

# Task, if the gate opens

1. **Start from the measurement, not the opcode.** Name the kernel, the cycles it
   costs, and how many of those a bitwise opcode would remove. Everything below is
   justified by that number or it is not justified.

2. **Opcode space is free**: `N_OPERATIONS = 32` and only 14 encodings are used
   (`hw/mage/packages/pea_pkg.sv:41,102`). Adding operations costs no instruction-word
   bits, so the PE configuration format and the whole software stack are unaffected.
   This is the cheap part.

3. **The functional unit is the real cost.**
   `hw/mage/execute/pe/dae/fu/fu_dae_full_gemm.sv` currently has one adder, one
   multiplier and one barrel shifter, and no logic path at all. A 32-bit bitwise unit
   is small but it is new area in every PE, multiplied by 32 PEs at U4. Report the
   synthesis delta, not just "it is small". The study notes `num_words` is already
   oversized relative to need, so the project's area numbers are soft — do not add to
   that.

4. **Watch the shifter.** `LSH` is built from bit-reversal plus a right shift that
   **saturates to zero on overflow** (`fu_dae_full_gemm.sv:100`). If anything you add
   interacts with the shift path, that saturation is a trap.

5. Update `pea_pkg.sv.tpl` and the software API through the generator — **never edit
   generated files in place**, the next `make mage-gen` reverts you silently.

6. Add a verification test in the style of `pe_features/pe_features.c`.

# Deliverable

- `reports/pe-logic-ops.md`: the motivating measurement, the implementation, the
  verified result, the cycles actually saved on the motivating kernel, and the area
  delta.
- If the gate did not open: one paragraph saying so, and nothing else.

Commit on the current branch. Do not merge or push.
