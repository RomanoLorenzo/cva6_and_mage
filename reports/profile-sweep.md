# Profile sweep: {U1, U2, U4} x {Func, Raw}, measured on the RTL

Branch `keccak_study`. Measured 2026-11-02. Brief: `.claude/agents/mage-profile-sweep.md` (PLAN.md Phase 0).
No RTL was changed. Reproduce with `scripts/profile_sweep.sh` (about 75 min on this machine).

**Every number here is a cycle count of CVA6 `mcycle` or of the Mage FSM. No wall-clock time.**
Unless a row says otherwise, the interval is **`T_total`** as defined in section 3.

## 0. Verdict

| reconstructed quantity (from `results.png`) | reconstructed | measured | verdict |
|---|---:|---:|---|
| stage-independent cfg, U1 Func | 712 | **594** | **wrong** (-118). 712 is within 2 cycles of **U1 Raw** (710), so the segment was probably read off the wrong bar. This is a guess: the original plot is not available here, so it cannot be checked |
| hardware execution, U4 Func | 1,489 | **T_exec 608**; START->DONE window 1,546 | **wrong** for either reading |
| hardware execution, U4 Raw | 1,182 | **T_exec 608**; START->DONE window 1,224 | **wrong** as "hardware execution". It is 42 cycles short of the START->DONE window, which is the thing the green segment actually showed |
| stage-independent cfg, U2 Func | not separable | **982** | now measured |
| scatter + gather, all configs | 18,406, constant | **18,385 to 18,409** | **confirmed**: flat in U and in Func/Raw (spread of 24 cycles, 0.13 %). The *explanation* in PLAN.md ("MMIO store latency") is **wrong**, see section 6 |
| cross-check: green segment = T_exec + ~520-570 constant | | Raw: +616 / +622 / +625; Func: +766 / +961 / +938 | **partly wrong.** The overhead is separable and is flat across U for **Raw** (~77 cycles/layer), but it is ~620, not 520-570. For **Func** it is larger and not constant |

Also checked against PLAN.md: U1 Raw `T_total` measured **23,026** (PLAN: 23,005); U4 Raw **27,084** (PLAN: 27,084, exact).
These matches show that the plot's `T_total` included stage-independent configuration (the paper's did not; see section 3).
"4 CU slower than 1" **holds** (27,084 vs 23,026 Raw, 46,350 vs 29,160 Func).
"Even without scatter/gather and stage-dependent cfg, U4 is behind U1" **holds**: static cfg + START->DONE is 3,479 (U1 Raw) vs 4,700 (U4 Raw).

Three findings the project did not expect:

1. **The software baseline is weak mainly because it is built at `-O0`, not mainly because it uses `int64_t`.** Every test is compiled without `-O` (the `magesim` recipe passes none).
   The `int64_t` product is *not* emulated by a library call: GCC emits inline `mul`/`mulhu` (4 multiplies).
   32-bit-only code at `-O0` is only 14 % faster (155.7 k vs 181.2 k). The same 32-bit code at `-O2` takes **29.9 k cycles**.
   Against that baseline the best accelerator configuration is **1.30x** (U1 Raw). U2 Func is **0.89x** and U4 Func is **0.65x**, so both are slower than software (section 5).
2. **"Func vs Raw" is not mainly "runtime packing vs precomputed words".** It is a difference in the number of CPU instructions executed (5.8x fewer).
   Configuration on this SoC is **instruction-bound, not MMIO-bound**: about 1.9 cycles per instruction. An MMIO configuration write costs at most ~10 cycles including the instructions around it (section 2).
   The software recovery at U4 is **19,266 cycles of `T_total`**, not ~14 k.
3. **Scatter/gather is `-O0` loop overhead, not MMIO latency.** The commit trace shows each SpM store committing without a stall inside a 33-cycle, 18-instruction loop iteration. An SpM read costs ~8 cycles on the critical path, not 42 (section 6).

## 1. Setup, and comparability with the lab numbers

| item | value |
|---|---|
| repo / Mage | `a1cab6ff8`; `ips/Mage-and-Rogue` at `3c18685` (= gitlink; checked out and gitlink agree) |
| simulator | Verilator 5.008, `cv32a60x`, `veri-testharness` |
| compiler | xPack `riscv-none-elf-gcc` 13.3.0 via `scripts/riscv-gcc-notls` (`-D__thread=`), no `-O` flag (`-O0`) |
| configs | `config/dae/cfg_ntt_{1,2,4}u_3stream.hjson`, full detach/regen/attach + `rm -rf work-ver` for each |
| config check | all 15 `make magesim` runs printed `[INFO] Mage configuration match: cfg_ntt_<U>u_3stream.hjson` in their first three lines, with `MAGE_CHECK_STRICT=1`. No warning. Outputs in `profile-sweep-data/*.magesim.out` |

**Determinism.** The same ELF run twice with different `+ntb_random_seed` gave identical cycle counts in every report word.
The traced (`TRACE_FAST=1`) and untraced models gave identical `prof_report[]` for all six configurations.
The traced binary was checked to have the same disassembly as the untraced one.

**This RTL is cycle-identical to the lab's.** I ran the lab's own ELFs (`verif/sim/out_2026-10-26/directed_tests/nttb{1,2,4}u.o`, built with GCC 13.1.0) on the local RTL.
For **all three configurations, every report word matched the lab log exactly**. U1: SW 181,455 and legacy `T_total` 28,812, which are the values in `main.tex`.

**So every local/lab difference comes from the binary.** The local toolchain, rebuilding the same `nttb{U}u.c`, gives legacy `T_total` 28,616 / 32,403 / 43,495 against the lab's 28,812 / 32,400 / 43,441 (-0.7 % / 0.0 % / +0.1 %).
The SW baseline is 181,517 against 181,455 with **identical retired-instruction counts** (114,046). The cause is binary layout:

- `main`, `ntt`, `montgomery_reduce`, `zetas` and the data arrays are at the **same addresses**.
- GCC 13.3.0 puts libgcc in its own sections, after `mage.c`, so `mage_start`/`mage_wait_done` move from `0x80005964` to `0x80005004`. That changes I-cache placement.
  It accounts for most of the START->DONE difference (2,922 local vs 3,049 lab at U1).
- `-D__thread=` turns `syscalls.c`'s `buf`/`buflen` from `.tbss` into `.bss`. That moves `_end`, `tp` and therefore the stack by one cache line (0x40).
  At `-O0` the stack is accessed constantly, which plausibly explains the 62-cycle SW difference. That last link is not proven.

**About the "+803 cycles" in the brief.** The numbers quoted as the lab reference, 27,813 and 181,501, do not appear in any artefact in this tree, in `main.tex`, or in the lab logs.
The lab's `nttb1u` log, which matches the paper, says 28,812 and 181,455. Against that, this machine is **-196 cycles (-0.7 %)** on `T_total` and +62 on SW.
I could not find where 27,813 comes from. It is not a measurement of the `nttb1u.c` that is in the repo. Lab-vs-local comparisons should therefore use the same ELF, or allow about ±1 % for layout.

## 2. What `ntt*_raw` actually changes (task 1)

I read `nttNu.c` against `nttNu_raw.c` side by side. The study assumes the difference is "precomputed configuration words versus runtime bitfield packing". That difference is real, but it is only one of six:

| # | difference | effect |
|---|---|---|
| 1 | per-layer words are literals instead of being computed by `configureStage()` | far fewer instructions |
| 2 | redundant writes removed: the per-layer `REG_ILB_HWL` rewrite, the 5U AGE "clear to 0" writes, and (U1/U2) the 8U PE clears | fewer stores and instructions |
| 3 | the 5 per-CU PE words that never change are **hoisted** into stage-independent cfg | moves cost from phase 3 to phase 2 (+5, +10, +20 stores in phase 2) |
| 4 | 8 stages unrolled in `main()`, no function call | fewer instructions |
| 5 | inline `MAGE_START()`/`MAGE_WAIT_DONE()` macros instead of driver calls | tighter poll loop: START->DONE overhead ~620 instead of 766-961 |
| 6 | no `fence w,w` at the end of each stage's configuration | posted writes may drain inside the START window. The VCD shows the Raw START latency is *lower* (35 vs 52), so the measured effect is nil |

Measured result (commit trace, 8 layers):

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| stage-dependent cfg, cycles | 7,270 | 1,138 | 11,936 | 2,079 | 23,388 | 3,998 |
| ctrl stores | 264 (33/layer) | 112 (14) | 384 (48) | 216 (27) | 752 (94) | 424 (53) |
| instructions | 3,454 | 624 | 6,107 | 1,123 | 12,273 | 2,122 |
| cycles / instruction | 2.10 | 1.82 | 1.95 | 1.85 | 1.91 | 1.88 |

Raw issues 424 configuration stores at U4 in 3,998 cycles. That is **at most 9.4 cycles per write, including the ~5 `-O0` instructions around each**.
So a configuration write is posted and cheap. The paper's "27.8-31.2 cycles per MMIO write" was the `-O0` packing code around the write, not the write itself.

A least-squares fit over the six rows, `cycles = a*stores + b*(other instructions)`, gives a = 1.86, b = 1.93, with residuals within ±9 %.
On that fit, of the 19,390-cycle stage-dependent saving at U4, **~600 cycles come from writing fewer registers and ~19,000 from executing fewer instructions**.
The fit is *derived* (6 points, 2 parameters, collinear inputs). The direct bound above (≤ 9.4 cycles/write) is the robust part.

**Consequence for "~14 k cycles recoverable in software" (study §4 item 2).** It is software-only, as claimed.
It is **larger** than claimed: 19,266 cycles of `T_total` at U4 (46,350 -> 27,084), 6,134 at U1 and 9,866 at U2.
**The mechanism is CPU instruction count**, much of it `-O0` code. Two things follow:
- Any driver change that cuts instructions gets most of it: precomputed tables, `-O2`, or a DMA of the register image.
- Cutting the number of MMIO writes on its own gets little, about 600 cycles at U4.

What `-O2` alone would recover on the Func driver was **not measured**.

## 3. Method

- **Benchmarks.** `make_bench.py` (existing machinery, now also writes `nttp{U}u` and `nttp{U}u_raw`).
  Everything except `main()` is copied verbatim from the verified `ntt{U}u.c` / `ntt{U}u_raw.c`. `main()` has the phase order of `nttb{U}u`.
  For Raw, each of the eight unrolled stage blocks is wrapped in the same two timers. The legacy `nttb{U}u` files are untouched (regenerated byte-identical) and were rerun.
- **Phases 1, 2, 3, 5** and the START->DONE window: `mcycle` read by the program. **[M]**, tool: CSR `mcycle`.
- **Cross-check of every window.** `parse_log.py` finds every committed `csrr mcycle` in the RVFI commit trace and pairs them.
  It checks that each pair delta equals the program's own number; all matched. The same pass counts instructions, control-port stores/loads and SpM stores/loads per window. **[M]**, tool: RVFI trace.
- **Phase 4a, `T_exec`.** The same binary is rerun on the traced model. The VCD is streamed through a FIFO into `parse_vcd.py`, which keeps two signals:
  - `mage_top_inst.fsm_inst.state`, giving the cycles in `EXEC`
  - `csr_regfile_i.cycle_q`, giving the value of `mcycle` at FSM entry to `EXEC` and to `DONE`

  With the program's `mcycle` stamps around START->DONE, each window splits exactly into START latency + `T_exec` + DONE-detection latency.
  This identity was asserted for all 48 layers. **[M]**, tool: Verilator VCD.
- **Software baselines** run in the same binary, after the accelerated path, so the accelerated path sees the same history as in `nttb{U}u`. All outputs are compared with the reference: 0 mismatches. **[M]**
  - A: reference
  - B: 32-bit `mul`/`mulh` Montgomery at `-O0`
  - C: the same at `-O2`, via `__attribute__((optimize("O2")))`
  - D: the reference `int64_t` arithmetic at `-O2`
- **Intervals** (all **[D]**, sums of measured phases):
  - `T_kernel` = 2 + 3 + 4
  - **`T_total` = 1 + 2 + 3 + 4 + 5**: everything a single transform pays for
  - The paper and `nttb{U}u` left phase 2 out of both. Those "legacy" columns are kept for comparison.
  - Twiddle preload and Pong poison are one-off or test-only and stay **outside** `T_total`, as before.

## 4. The matrix

[M] measured, [D] derived. Source: `profile-sweep-data/tables.md` / `summary.json`, written by `aggregate.py`.

### Phases (cycles)

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| 1. initial SpM write (scatter) [M] | 8,866 | 8,892 | 8,866 | 8,881 | 8,865 | 8,862 |
| 2. stage-independent cfg [M] | 594 | 710 | 982 | 1,297 | 3,031 | 3,476 |
| 3. stage-dependent cfg, 8 layers [M] | 7,270 | 1,138 | 11,936 | 2,079 | 23,388 | 3,998 |
| 4. START->DONE window, 8 layers [M] | 2,910 | 2,769 | 2,081 | 1,742 | 1,546 | 1,224 |
| 4a. of which T_exec (FSM in EXEC) [M, VCD] | 2,144 | 2,144 | 1,120 | 1,120 | 608 | 608 |
| 4b. of which START/poll overhead [D = 4 - 4a] | 766 | 625 | 961 | 622 | 938 | 616 |
| 4b.i START latency, 8 layers [M, VCD+mcycle] | 420 | 282 | 423 | 286 | 432 | 289 |
| 4b.ii DONE detection latency, 8 layers [M, VCD+mcycle] | 346 | 343 | 538 | 336 | 506 | 327 |
| 5. final SpM read (gather) [M] | 9,520 | 9,517 | 9,520 | 9,520 | 9,520 | 9,524 |
| scatter + gather [D = 1 + 5] | 18,386 | 18,409 | 18,386 | 18,401 | 18,385 | 18,386 |

### Intervals (cycles)

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| T_exec [M, VCD] | 2,144 | 2,144 | 1,120 | 1,120 | 608 | 608 |
| T_kernel = 2+3+4 [D] | 10,774 | 4,617 | 14,999 | 5,118 | 27,965 | 8,698 |
| **T_total** = 1+2+3+4+5 [D] | **29,160** | **23,026** | **33,385** | **23,519** | **46,350** | **27,084** |
| T_kernel legacy = 3+4 (paper) [D] | 10,180 | 3,907 | 14,017 | 3,821 | 24,934 | 5,222 |
| T_total legacy = 1+3+4+5 (paper) [D] | 28,566 | 22,316 | 32,403 | 22,222 | 43,319 | 23,608 |

### Outside T_total (cycles) [M]

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| twiddle preload | 8,672 | 8,673 | 14,815 | 14,818 | 34,186 | 34,199 |
| Pong poison (test-only) | 6,504 | 6,583 | 6,682 | 6,685 | 6,765 | 6,761 |

### START->DONE per layer (traced run of the same binary; layers 0..7) [M]

| config | T_exec | START latency (t0 -> FSM EXEC) | DONE latency (FSM DONE -> t1) | window |
|---|---|---|---|---|
| U1 Func | 268 x8 | 56, 52 x7 | 52, 42 x7 | 376, 362 x7 |
| U1 Raw | 268 x8 | 35-36 | 39-45 | 343-349 |
| U2 Func | 140 x8 | 52-56 | 83, 65 x7 | 257-279 |
| U2 Raw | 140 x8 | 35-39 | 33-47 | 208-223 |
| U4 Func | 76 x8 | 52-58 | 59-74 | 187-203 |
| U4 Raw | 76 x8 | 35-39 | 32-46 | 144-161 |

`T_exec` per layer is exactly n/U + 12 = 268 / 140 / 76, measured on the FSM rather than fitted.
This confirms `II_eff = 2` directly (the paper had derived it from a fit). The paper's model `8(n/U + 12)` = 2,144 / 1,120 / 608 is **confirmed exactly**.

START/poll overhead: Func is ~52 cycles to START (call + `fence` + store) plus 42-65 to see DONE. The `is_mage_finished()` call makes the poll period about 43 cycles; 8, 5 and 3 polls per layer at U1, U2 and U4.
Raw is ~35 + ~42, with a tighter inline loop (18, ~10 and ~6 polls per layer). The overhead is therefore a property of the driver, not of the array.

### MMIO and instruction counts (RVFI commit trace) [M]

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| stage-independent cfg: ctrl stores / loads | 16 / 2 | 21 / 2 | 24 / 4 | 34 / 4 | 41 / 8 | 61 / 8 |
| stage-independent cfg: instructions | 267 | 328 | 477 | 631 | 1,583 | 1,820 |
| stage-dependent cfg: ctrl stores (8 layers) | 264 | 112 | 384 | 216 | 752 | 424 |
| stage-dependent cfg: instructions (8 layers) | 3,454 | 624 | 6,107 | 1,123 | 12,273 | 2,122 |
| START->DONE: STATUS polls (8 layers) | 64 | 144 | 40 | 78 | 24 | 46 |
| scatter SpM stores / gather SpM loads | 256 / 256 | 256 / 256 | 256 / 256 | 256 / 256 | 256 / 256 | 256 / 256 |

## 5. Software baselines (task 4)

Measured in each of the six binaries [M]. The spread across binaries is under 0.2 %, from layout.

| baseline | cycles (U1 Func binary) | instructions | range over six binaries |
|---|---:|---:|---|
| A. reference `ntt()`, `int64_t` Montgomery, `-O0` (**the one every project speedup uses**) | 181,211 | 114,046 | 181,211-181,470 |
| B. 32-bit-only (`mul`, `mulh`, `mul`, `mulh`, `sub`), `-O0` | 155,659 | 85,363 | 155,605-156,001 |
| C. 32-bit-only, `-O2` | **29,900** | 20,330 | 29,750-29,974 |
| D. reference `int64_t` arithmetic, `-O2` | 49,827 | 40,314 | 49,827-50,016 |

Speedup on **`T_total`** [D = baseline / T_total, each config against its own binary's baseline]:

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| vs A (reference, weak) | 6.21x | 7.88x | 5.44x | 7.72x | 3.91x | 6.70x |
| vs B (32-bit, -O0) | 5.34x | 6.77x | 4.67x | 6.62x | 3.36x | 5.75x |
| **vs C (32-bit, -O2)** | **1.03x** | **1.30x** | **0.89x** | **1.27x** | **0.65x** | **1.10x** |
| vs D (int64, -O2) | 1.71x | 2.17x | 1.50x | 2.12x | 1.08x | 1.84x |

Reading this table:

- `int64_t` costs 1.67x at `-O2` (D/C) but only 1.16x at `-O0` (A/B). **`-O0` costs 5-6x.**
- The accelerator path is also `-O0` code: scatter/gather and configuration are instruction-bound.
- **Comparing C against today's `T_total` is unfair to the accelerator**: the baseline gets `-O2` and the driver does not. Comparing against A is far more unfair in the other direction.
- The honest comparison, both sides at `-O2`, was not measured here. It is now in [`profile-sweep-O2.md`](profile-sweep-O2.md): 1.86-2.83x on `T_total` against the 32-bit `-O2` baseline. Those are still project-internal numbers.
- Hand-optimised SW (assembly, lazy reduction) would be faster than C. C is "the reference loop with sane compilation", not a strong baseline.

## 6. Scatter/gather: what the 18.4 k cycles actually are

Measured from `trace_hart_0.dasm` (commit cycle per instruction) for the lab's `nttb4u` ELF on U4, iteration 100 of each loop:

- **scatter**: one iteration = **33 cycles, 18 instructions** (`-O0`: loop index reloaded from the stack 4 times).
  The SpM `sw` commits 2 cycles after its predecessor and is followed 1 cycle later. **No stall on the MMIO store.**
  The largest gap (6 cycles) is a stack store-to-load on the loop counter. Cross-check: 8,865 / 256 = 34.6 cycles per word from `mcycle`.
- **gather**: one iteration = **37 cycles, 17 instructions**. The SpM `lw` commits **8 cycles** after its predecessor.
  That is the read latency on the critical path, not 42. Cross-check: 9,520 / 256 = 37.2.

So PLAN.md's "at ~34 cycles per word it is MMIO store latency, not bandwidth" is **refuted**.
The number is right; the cause is `-O0` loop code. A compiled (`-O2`, unrolled) copy loop should be several times faster with no hardware change.
That estimate is **not measured**. It bears directly on Phase 2: the case for keeping data resident in the SpM is weaker than "18.4 k cycles of unavoidable MMIO".

## 7. Issues found along the way

- `make magesim` passed no `--iss_timeout`, so cva6.py's 500 s covers Verilator build + simulation. A traced U4 run exceeds it.
  **On timeout, `ariane_tb.cpp`'s SIGTERM handler still prints `*** SUCCESS *** (tohost = 0)`**, with a truncated cycle count (seen: "after 372393 cycles" for a 584,879-cycle run).
  `verif/sim/Makefile` now accepts `MAGESIM_ISS_TIMEOUT` (default unchanged, 500). `profile_sweep.sh` sets 3600 and checks make's exit status, not the SUCCESS line alone.
- `make_bench.py` had `ROOT` pinned to the lab home directory; it now resolves from its own location.
- The paper's `T_total`/`T_kernel` exclude stage-independent configuration; the plot's `T_total` includes it. That is why some plot and paper numbers disagree.

## 8. Reproduce

```bash
source scripts/env-ubuntu.sh          # or ~/RIGOLETTO/env.sh on the lab server
PLOT_PYTHON=<python with matplotlib> scripts/profile_sweep.sh
```

The script does the following:
- regenerates sources
- for each U: detach -> `mage-gen` -> `Flist.mage` sed -> attach, then verifies `--status` shows the config and `MATCH`
- `rm -rf work-ver`, then three untraced runs
- `rm -rf work-ver`, then two traced runs with the VCD streamed into the parser
- re-attaches the config that was attached at the start
- writes `profile-sweep-data/{tables.md,summary.json}` and `reports/results.png`

Every run aborts the sweep in any of these cases:
- a `[WARNING]` appears anywhere in the output
- the first three lines lack the configuration-match line
- the exit status is non-zero
- `tohost` is not 0
- any report field is missing
- a trace/program cycle mismatch is found

The lab-ELF equivalence check of section 1 is manual (`make veri-testharness elf=<lab .o> ...` under each config); the commands are in the commit message.

## 9. Limitations

- One input vector, and a single run per configuration (justified: the simulation is deterministic).
- `T_exec` was measured on the traced model. The traced and untraced runs agree in every `mcycle` field, which is the evidence that they behave identically.
- The `-O2` baselines use a per-function `optimize` attribute inside an `-O0` file. A whole-file `-O2` build was not tried here.
  **Since measured** in [`profile-sweep-O2.md`](profile-sweep-O2.md): the whole-file numbers agree within 0.6 %.
- The scatter/gather and `-O2`-driver savings are estimates, flagged as such. They are not measurements.
  **Since measured** in [`profile-sweep-O2.md`](profile-sweep-O2.md): scatter + gather -63 % (18.4 k -> 6.8 k). What is left is bound by the MMIO path.
- The original `results.png` was not available on this machine. The verdicts compare against the values quoted in the brief and in PLAN.md.
