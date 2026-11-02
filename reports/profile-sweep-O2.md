# Profile sweep at whole-file `-O2`: both sides compiled the same way

Branch `keccak_study`. Measured 2026-11-02. Follow-up to [`profile-sweep.md`](profile-sweep.md), whose
section 9 listed as "not done": a whole-file `-O2` build, the `-O2` driver/scatter/gather cost, and the
both-sides-at-`-O2` speedup. No RTL was changed.

Reproduce:

```bash
OPT=-O2 PLOT_PYTHON=<python with matplotlib> scripts/profile_sweep.sh
```

This takes about 25 minutes on this machine. Outputs: `profile-sweep-data-O2/` and `results-O2.png`.
The default (`OPT` unset) is the `-O0` sweep of `profile-sweep.md`, and its numbers are unchanged (section 6).

**Every number here is a cycle count of CVA6 `mcycle` or of the Mage FSM.** Unless a row says otherwise, the
interval is **`T_total`** = scatter + stage-independent cfg + stage-dependent cfg + START->DONE + gather
(same definition as `profile-sweep.md` §3). [M] measured, [D] derived (the formula is given).

**All speedups in this document are project-internal.** They come from one input vector, on one SoC
(cv32a60x in Verilator), against a C reference loop compiled by GCC. The baseline is not hand-optimised.
Do not quote them outside the project.

## 0. Summary

| question | answer |
|---|---|
| How much of the ~18.4 k scatter + gather disappears at `-O2`? | **63 %**. 18,385-18,409 -> **6,827-6,831** (-11,555 to -11,582). Still flat in U and in Func/Raw |
| How much of the configuration disappears? | stage-independent **-70 to -74 %**. Stage-dependent: Func **-65 to -69 %**, Raw only **-15 to -31 %** |
| `T_exec` | unchanged, 2,144 / 1,120 / 608. It is hardware, and the VCD confirms it to the cycle |
| `T_total` at `-O2` | U1 Func 12,094, **U1 Raw 10,538**, U2 Func 12,717, U2 Raw 10,621, U4 Func 16,043, U4 Raw 12,443 |
| Speedup on `T_total` vs the 32-bit `-O2` baseline (C2, ~29.8 k), both sides `-O2` | **1.86x (U4 Func) to 2.83x (U1 Raw)** |
| Correctness at `-O2` | **0 mismatches in all 6 configurations.** Checked three ways: in the program, against the host NTT from the trace, and for all four baselines. No volatile, fence or ordering bug found |
| Differs from `-O0`? | No functional difference. One timing effect of `-O2` (section 4): about 20 cycles per layer of Raw's configuration move into the START window, because posted writes drain at the `fence` in `MAGE_START()` |

What `-O2` changes in the conclusions of `profile-sweep.md`:

1. **At `-O2`, scatter/gather and configuration are bound by the MMIO path, not by instructions.** At `-O0` they were instruction-bound (`profile-sweep.md` §2, §6).
   - A control-port store costs **~8 cycles** in steady state.
   - An SpM store costs **~10.5 cycles per word**.
   - An SpM load costs **~16 cycles per word**, of which 12 are on the critical path.

   So PLAN.md's "MMIO latency" explanation of scatter/gather was wrong at `-O0` but describes the 6.8 k that is left at `-O2`.
   Cutting the **number** of MMIO writes now pays about 8 cycles per write. The `-O0` report estimated ~600 cycles at U4 for that; at `-O2` it is the main lever (section 3).
2. **Scatter + gather is still 54-65 % of `T_total`** for Raw (65 % at U1). Keeping data resident in the SpM (PLAN Phase 2) is still the largest single saving. In absolute terms it is now ~6.8 k cycles, not 18.4 k.
3. **"Func vs Raw" shrinks** from 6,134 / 9,866 / 19,266 cycles of `T_total` (U1/U2/U4, `-O0`) to **1,556 / 2,096 / 3,600** at `-O2`. Most of the "~14 k (actually 19 k) recoverable in software" is recovered by the compiler alone. What is left is the extra writes: 152 / 168 / 328 control stores.
4. **"4 CU slower than 1" still holds on `T_total`.** U4 Raw 12,443 vs U1 Raw 10,538; U4 Func 16,043 vs U1 Func 12,094.
   But **"even without scatter/gather and stage-dependent cfg, U4 is behind U1" no longer holds**: stage-independent cfg + START->DONE is 2,195 (U4 Raw) vs 2,930 (U1 Raw). At `-O0` it was 4,700 vs 3,479.
   At `-O2`, **stage-dependent configuration alone** (3,418 vs 781) is what keeps multi-CU behind. That is exactly what Phase 1 (`kernel_len > 1`) targets.

## 1. What was built, and how it was checked

| item | value |
|---|---|
| repo / Mage | HEAD `746f5e762` plus the uncommitted script changes of this commit; `ips/Mage-and-Rogue` at `3c18685` (= gitlink) |
| compiler | xPack `riscv-none-elf-gcc` 13.3.0 via `scripts/riscv-gcc-notls`, `-march=rv32imc_zba_zbb_zbs_zbc_zicsr_zifencei -mabi=ilp32` |
| optimisation | **whole-file `-O2`** for every C unit of the program: the test, `ips/Mage-and-Rogue/sw/mage.c` and `syscalls.c`. Passed as `make magesim MAGESIM_OPT=-O2` (new knob, empty by default) |
| `-O2` verified on every ELF | `profile_sweep.sh` reads the DWARF `DW_AT_producer` of every C compilation unit and aborts unless all three say `-O2`. All 15 ELFs: "3 C units at O2" |
| configs | `cfg_ntt_{1,2,4}u_3stream.hjson`. Full `mage-detach` -> `mage-gen` -> `Flist.mage` sed -> `mage-attach` -> `--status` MATCH -> `rm -rf work-ver` for each, and again between untraced and traced builds |
| configuration check | `MAGE_CHECK_STRICT=1`. All 15 `make magesim` runs printed `[INFO] Mage configuration match: cfg_ntt_<U>u_3stream.hjson` in their first three lines; no `WARNING` anywhere. Outputs: `profile-sweep-data-O2/*.magesim.out` |
| timeout | `MAGESIM_ISS_TIMEOUT=3600`. Each run was also checked by make's exit status and `tohost = 0` in the `.iss` log, not only the SUCCESS line. The `nttp` runs ended after 193,064-205,351 cycles and the `nttb` runs after 71,437-82,383. Traced and untraced runs of the same binary report the same count, so there was no truncation |
| traced = untraced | for all six configurations, every `prof_report[]` field of the traced run equals the untraced run (`tables.md`) |
| state at the end | Mage re-attached at **U1** (`cfg_ntt_1u_3stream.hjson`, `--status` MATCH) |

The sources are the same generated `nttp{U}u{,_raw}.c` as in `profile-sweep.md`; `make_bench.py` regenerates them byte-identically.
I did not add a memory clobber to `rd_cycle()`, so that the `-O0` binaries stay identical. Instead, the window boundaries at `-O2` were checked:

- **Disassembly** (U1 Func, U1 Raw, U4 Raw): no MMIO access and no call crosses a `csrr mcycle`.
- **Commit trace**: every window has exactly the expected MMIO traffic. Scatter has 256 SpM stores and gather 256 SpM loads. Every configuration window has the same control-store count as at `-O0` (16/21/24/34/41/61 static; 264/112/384/216/752/424 stage-dependent).
- **mcycle cross-check**: `parse_log.py` checked every program-reported window against the `csrr mcycle` pairs in the trace. All matched.

### Correctness: three independent checks, all 0

| check | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| HW output vs the program's own `ntt()` (`compareOutputs`, in the program) | 0 | 0 | 0 | 0 | 0 | 0 |
| final `hw_out[]` / `gold_out[]` vs an NTT computed on the host (new, `parse_log.py --src`, from the commit-trace stores) | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 |
| the three other baselines vs `ntt()` | 0/0/0 | 0/0/0 | 0/0/0 | 0/0/0 | 0/0/0 | 0/0/0 |
| legacy `nttb{U}u` at `-O2` (verdict word) | 0xCAFE0001 | | 0xCAFE0002 | | 0xCAFE0004 | |

The host check uses the reference algorithm from the test's own `zetas[]` and the benchmark input, independently of the build. It is therefore the same yardstick for `-O0` and `-O2`.
I applied it to the retained `-O0` logs of the earlier sweep (`profile-sweep-data-O2/o0_host_check.json`): all six are 0/0, and their `prof_report[]` equals the committed `-O0` data. **The `-O2` accelerator output equals the `-O0` output: both are bit-exact against the same host NTT.**

**Why the MMIO driver survives `-O2`** (read in the `-O2` disassembly):
- every control and SpM access goes through a `volatile` pointer: the `REG_*` macros, `mage.c`, and the `spm_ping` loops
- `mage_start()` / `MAGE_START()` put a `fence rw,rw` before the START store
- the DONE poll re-loads `STATUS` on every iteration (`lw` / `andi` / `beqz`) and is followed by `fence rw,rw`

GCC kept all of these at `-O2`.

## 2. The matrix at `-O2`

Source: `profile-sweep-data-O2/tables.md` and `summary.json` (`aggregate.py --opt O2`).
Tools: CSR `mcycle` read by the program, cross-checked against the RVFI commit trace (`parse_log.py`); `T_exec` and the START/DONE split from the VCD of the same binary (`parse_vcd.py`).

### Phases (cycles)

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| 1. initial SpM write (scatter) [M] | 2,712 | 2,708 | 2,709 | 2,709 | 2,710 | 2,711 |
| 2. stage-independent cfg [M] | 178 | 216 | 294 | 378 | 795 | 985 |
| 3. stage-dependent cfg, 8 layers [M] | 2,531 | 781 | 3,971 | 1,688 | 7,344 | 3,418 |
| 4. START->DONE window, 8 layers [M] | 2,554 | 2,714 | 1,625 | 1,727 | 1,076 | 1,210 |
| 4a. of which T_exec (FSM in EXEC) [M, VCD] | 2,144 | 2,144 | 1,120 | 1,120 | 608 | 608 |
| 4b. of which START/poll overhead [D = 4 - 4a] | 410 | 570 | 505 | 607 | 468 | 602 |
| 4b.i START latency, 8 layers [M, VCD+mcycle] | 211 | 367 | 208 | 388 | 214 | 388 |
| 4b.ii DONE detection latency, 8 layers [M, VCD+mcycle] | 199 | 203 | 297 | 219 | 254 | 214 |
| 5. final SpM read (gather) [M] | 4,119 | 4,119 | 4,118 | 4,119 | 4,118 | 4,119 |
| scatter + gather [D = 1 + 5] | 6,831 | 6,827 | 6,827 | 6,828 | 6,828 | 6,830 |

### Intervals (cycles)

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| T_exec [M, VCD] | 2,144 | 2,144 | 1,120 | 1,120 | 608 | 608 |
| T_kernel = 2+3+4 [D] | 5,263 | 3,711 | 5,890 | 3,793 | 9,215 | 5,613 |
| **T_total** = 1+2+3+4+5 [D] | **12,094** | **10,538** | **12,717** | **10,621** | **16,043** | **12,443** |
| T_total legacy = 1+3+4+5 (paper, no cfg_static) [D] | 11,916 | 10,322 | 12,423 | 10,243 | 15,248 | 11,458 |

`T_exec` per layer is again exactly n/U + 12 = 268 / 140 / 76 for all 48 layers [M, VCD].
Outside `T_total` [M]: twiddle preload 2,354 / 2,349 / 4,013 / 4,013 / 9,306 / 9,303, and Pong poison (test-only) about 1,560.

### `-O0` -> `-O2`, same definitions (cycles; [D] = difference of two [M])

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---|---|---|---|---|---|
| 1. scatter | 8,866 -> 2,712 (-69 %) | 8,892 -> 2,708 (-70 %) | 8,866 -> 2,709 (-69 %) | 8,881 -> 2,709 (-69 %) | 8,865 -> 2,710 (-69 %) | 8,862 -> 2,711 (-69 %) |
| 2. stage-independent cfg | 594 -> 178 (-70 %) | 710 -> 216 (-70 %) | 982 -> 294 (-70 %) | 1,297 -> 378 (-71 %) | 3,031 -> 795 (-74 %) | 3,476 -> 985 (-72 %) |
| 3. stage-dependent cfg | 7,270 -> 2,531 (-65 %) | 1,138 -> 781 (-31 %) | 11,936 -> 3,971 (-67 %) | 2,079 -> 1,688 (-19 %) | 23,388 -> 7,344 (-69 %) | 3,998 -> 3,418 (-15 %) |
| 4. START->DONE | 2,910 -> 2,554 (-12 %) | 2,769 -> 2,714 (-2 %) | 2,081 -> 1,625 (-22 %) | 1,742 -> 1,727 (-1 %) | 1,546 -> 1,076 (-30 %) | 1,224 -> 1,210 (-1 %) |
| 4a. T_exec | 2,144 -> 2,144 | 2,144 -> 2,144 | 1,120 -> 1,120 | 1,120 -> 1,120 | 608 -> 608 | 608 -> 608 |
| 4b. START/poll overhead | 766 -> 410 (-46 %) | 625 -> 570 (-9 %) | 961 -> 505 (-47 %) | 622 -> 607 (-2 %) | 938 -> 468 (-50 %) | 616 -> 602 (-2 %) |
| 5. gather | 9,520 -> 4,119 (-57 %) | 9,517 -> 4,119 (-57 %) | 9,520 -> 4,118 (-57 %) | 9,520 -> 4,119 (-57 %) | 9,520 -> 4,118 (-57 %) | 9,524 -> 4,119 (-57 %) |
| **scatter + gather** | **18,386 -> 6,831 (-63 %)** | **18,409 -> 6,827 (-63 %)** | **18,386 -> 6,827 (-63 %)** | **18,401 -> 6,828 (-63 %)** | **18,385 -> 6,828 (-63 %)** | **18,386 -> 6,830 (-63 %)** |
| T_kernel | 10,774 -> 5,263 (-51 %) | 4,617 -> 3,711 (-20 %) | 14,999 -> 5,890 (-61 %) | 5,118 -> 3,793 (-26 %) | 27,965 -> 9,215 (-67 %) | 8,698 -> 5,613 (-35 %) |
| **T_total** | 29,160 -> **12,094** (-59 %) | 23,026 -> **10,538** (-54 %) | 33,385 -> **12,717** (-62 %) | 23,519 -> **10,621** (-55 %) | 46,350 -> **16,043** (-65 %) | 27,084 -> **12,443** (-54 %) |

Share of `T_total` that is scatter + gather [D]: Func 56 / 54 / 43 %, Raw **65 / 64 / 55 %** (U1/U2/U4). At `-O0` the Raw shares were 80 / 78 / 68 %.

## 3. What the remaining cycles are at `-O2`

Instruction counts are from the RVFI commit trace of each run [M]. Per-instruction commit times are from
`trace_hart_0.dasm` of the traced **U4 Raw `-O2`** run [M]. That per-instruction analysis is a one-off and is not part of the script.

- **Scatter**, 2,711 cycles, 1,285 instructions: 5 instructions per word (`lw`, `add`, `addi`, `sw`, `bne`).
  The iteration lengths over 255 iterations are 64 x 5, 63 x 11, 126 x 13 (and one each of 12 and 14), a mean of 10.5 cycles per word.
  In 191 of the 255 iterations there is a stall of 7-10 cycles. It sits on the `lw` of `vec_in[]` that follows the SpM `sw` of the previous iteration; the SpM store itself commits without a stall.
  So the cost is in the interaction of the SpM store with the next load. **Mechanism not identified.** Two candidates, neither checked: CVA6's load-vs-store-buffer address check, or D-cache/AXI arbitration.
- **Gather**, 4,119 cycles, 1,286 instructions: 16 cycles per word in 251 of 255 iterations. The SpM `lw` commits **12 cycles** after its predecessor (253 of 255); this is the SpM read latency on the critical path. At `-O0` it was hidden behind loop overhead (`profile-sweep.md` §6 measured 8 there).
- **Stage-dependent configuration, Raw**: in U4 Raw layer 0, 53 control stores in 424 cycles. The store-to-store interval is mostly 8 or 9 cycles (23 x 9, 20 x 8), a mean of **8.0**.
  Over that layer's configuration + START->DONE window, the stalls of 3 or more cycles sit mainly on control-port `sw` instructions: 271 cycles where the `sw` follows a `lui`, 43 where it follows a `sw`. Next come the `STATUS` polls (61) and the `fence` (31). The instruction count is now incidental. **Raw configuration at `-O2` is control-port store-throughput bound, at ~8 cycles per write.**
  Over the eight layers [D = cycles / control stores]: U1 7.0, U2 7.8, U4 8.1 cycles per write. U1 is below 8 because part of each layer's drain falls into the START window (section 4).
- **Stage-dependent configuration, Func** [D]: 9.6 / 10.3 / 9.8 cycles per control store, with 3.5-4.3 instructions per store.
  The Func-Raw difference at `-O2` is 1,750 / 2,283 / 3,926 cycles for 152 / 168 / 328 extra control stores. That is 11.5 / 13.6 / 12.0 cycles per extra store, so **the remaining Func/Raw gap is mostly the extra writes, not the packing arithmetic**. The arithmetic was what dominated at `-O0`.
- **START->DONE**: `T_exec` + 26 (Func) or ~48 (Raw) cycles of START latency + 21-44 cycles of DONE detection per layer.
  The poll is a 3-instruction loop at about 12-13 cycles per `STATUS` load (U1 Func: 183 polls over 8 x (268 + ~25) cycles). This is the same MMIO load latency as in gather.

## 4. A finding specific to `-O2`: configuration cost moves into the START window

At `-O2`, **Raw's START latency is longer than Func's**: 41-51 vs 26-29 cycles per layer, in every configuration. At `-O0` it was the other way round (35 vs 52).
As a result, Raw's START->DONE window is now *larger* than Func's (2,714 vs 2,554 at U1). At `-O0` it was smaller.

Explanation (inferred from the trace, not proven at signal level):
- Raw's configuration is a burst of back-to-back stores.
- The closing `csrr mcycle` commits while some of them are still in the store buffer.
- The `fence rw,rw` in `MAGE_START()` then waits for them to drain, and that wait is charged to START.

Func reaches START through a function return and a call into `mage_start()`, which leaves time for the drain. Consistent with this:
- the gap appears only at `-O2`, where the stores are dense
- it is about 20 cycles per layer, i.e. 2-3 control writes at ~8 cycles each

Consequences:
- **Stage-dependent cfg and START latency are not separable at `-O2` to better than ~20 cycles per layer (~160 per transform).**
- `cfg + START->DONE` is the robust quantity. Per layer [D = (3 + 4) / 8] it is U1 437 (Raw) vs 636 (Func), and U4 579 (Raw) vs 1,053 (Func).
- The "START/poll overhead" row (4b) of a Raw configuration includes some configuration drain at `-O2`. Do not compare 4b between Func and Raw at `-O2`.

This is a measurement-boundary effect, not a correctness problem: the `fence` is what guarantees that START sees the full configuration, and the outputs are bit-exact.

## 5. Software baselines at `-O2`, same footing

Every baseline runs in the same `-O2` binary as the accelerated path, after it [M]. The range is over the six binaries.

| baseline | cycles (U1 Func binary) | instructions (`minstret`) | cycle range over six binaries |
|---|---:|---:|---|
| A2. reference `ntt()`, `int64_t` Montgomery, whole-file `-O2` | 49,958 | 40,276 | 49,951-49,958 |
| D2. same `int64_t` code as `ntt_ref_o2()` (whole-file `-O2` + `optimize("O2")`) | 49,994 | 40,277 | 49,918-49,999 |
| B2. 32-bit-only `ntt32()` (`mul`/`mulh`), whole-file `-O2` | 30,092 | 20,295 | 29,891-30,092 |
| **C2. 32-bit-only `ntt32_o2()`, whole-file `-O2`** (the baseline used below) | **29,728** | 20,298 | 29,728-29,896 |

Instruction counts are identical in all six binaries.

- **A2 and D2 are the same machine code, and so are B2 and C2.** At `-O2`, `ntt` and `ntt_ref_o2` differ only in the PC-relative offset to `zetas[]`, and likewise `ntt32` and `ntt32_o2`. I checked this on the U1 Func and U1 Raw `-O2` ELFs; the sweep's ELFs have the same disassembly as a standalone build with the same command.
  The cycle differences between the pairs (0.1-1.2 %) are I-cache/layout effects.
- **Per-function attribute vs whole-file.** The `-O0` sweep's per-function-attribute numbers were C = 29,900 / 20,330 instructions and D = 49,827 / 40,314 (U1 Func binary).
  They are within 0.6 % / 0.3 % in cycles and 0.2 % / 0.1 % in instructions of the whole-file numbers, so that earlier shortcut was representative.
- **`int64_t` at `-O2` costs 1.68x** (A2/C2). The reason is that GCC expands the `int64_t` multiply by the constant Q into a ~20-instruction shift/add sequence instead of a `mul`. The 32-bit version uses `mul`/`mulh` directly.
- Neither baseline is strong. No hand scheduling, no lazy reduction, no assembly. C2 is "the reference loop, 32-bit arithmetic, compiled with -O2".

### Speedup, both sides at whole-file `-O2`, against C2 (32-bit-only `-O2`)

[D = C2 / interval, each configuration against the C2 of its own binary.] **Project-internal numbers: see the note at the top.**

| interval | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| **`T_total`** (what a caller sees) | **2.46x** | **2.83x** | **2.34x** | **2.80x** | **1.86x** | **2.40x** |
| `T_kernel` (data already in the SpM) | 5.65x | 8.02x | 5.05x | 7.84x | 3.24x | 5.31x |
| `T_exec` (FSM in EXEC only; flatters the design) | 13.9x | 13.9x | 26.6x | 26.6x | 49.2x | 49.0x |

For comparison, again on **`T_total`**:
- Mixed footing (`-O0` accelerator path vs the `-O2` baseline, `profile-sweep.md` §5): 1.03 / 1.30 / 0.89 / 1.27 / 0.65 / 1.10x.
- Against the reference `int64_t` at `-O2` (A2): 4.13 / 4.74 / 3.93 / 4.70 / 3.11 / 4.01x.
- The old headline (A at `-O0`, about 7.9x at U1 Raw) is not a meaningful comparison and should not be used.

## 6. The `-O0` default is unchanged

- `MAGESIM_OPT` defaults to empty. The only change to the default compile command is a leading blank in `--gcc_opts`.
- `make magesim TAR=nttp1u/nttp1u.c` (U1, no knob) was rerun after the change: **every `prof_report[]` field is identical** to the committed `profile-sweep-data/u1_func_nttp.json` (`T_total` 29,160). The host check gives 0/0.
- Its disassembly equals a standalone `-O0` build of the same source.
- `aggregate.py` on the committed `-O0` data reproduces `profile-sweep-data/tables.md` with one added row (host check; "n/a" there because the `-O0` JSON predates it).

## 7. Changes in this commit

- `verif/sim/Makefile`: `magesim` takes `MAGESIM_OPT` (default empty), which is prepended to `--gcc_opts`.
- `scripts/profile_sweep.sh`:
  - `OPT=-O2` knob. The output goes to `reports/profile-sweep-data-O2/` and `reports/results-O2.png`.
  - Checks each ELF's DWARF producer for the requested level.
  - Passes `--src` to `parse_log.py`.
  - A stray `MAGESIM_OPT` in the caller's environment is overridden.
- `scripts/profile_sweep/parse_log.py`: `--src` rebuilds the final `hw_out[]` / `gold_out[]` from the trace and compares them with a host NTT.
- `scripts/profile_sweep/aggregate.py`: `--opt O0|O2` relabels the baselines (at whole-file `-O2` they are A2/B2/C2/D2), and adds the host-check row. `-O0` output is otherwise unchanged.
- `scripts/profile_sweep/plot.py`: the title states the build, and the baseline labels follow `--opt`.
- `reports/profile-sweep-data-O2/` (parsed JSON, `tables.md`, `provenance.txt`, `make magesim` outputs, `o0_host_check.json`), and `reports/results-O2.png`, with every segment labelled.

## 8. Limitations and open points

- One input vector, one run per configuration. The simulation is deterministic: traced and untraced runs agree in every field.
- The causes in section 3 (SpM store/load interaction, ~8 cycles per control write) and section 4 (drain at the `fence`) are read from the commit trace of **one** run (U4 Raw). They were not confirmed on the AXI/peripheral signals.
- Only `-O2` was measured. `-O3`, `-Os`, unrolling or LTO were not tried. Hand-written scatter/gather (e.g. software pipelining the SpM loads, if the interconnect allows more than one outstanding load) was not tried either.
- The benchmark input and twiddles are those of the existing tests; the ML-DSA arithmetic is the test's, unchanged.
