# `kernel_len > 1`: does Mage already have a per-stage AGE configuration memory?

Branch `keccak_study`, 2026-11-03, PLAN.md Phase 1. `ips/Mage-and-Rogue` at `3c18685` (= gitlink).
Verilator 5.008, cv32a60x. Tags: **[M]** measured, **[R]** read from RTL/templates, **[I]** inferred.

## Verdict

**No. The mechanism the study describes does not exist, and the code it points at does not build.**

1. **It is a different mechanism [R][M].** `kernel_len` is the number of *per-cycle* contexts of a
   modulo-scheduled (prologue / kernel / epilogue) CGRA. The PKE counter that indexes the AGE and PE
   configuration memories advances **every clock cycle in EXEC** and wraps at `len_k`. It does not
   advance at the end of a stage. Measured on the generated `k_controller.sv` (`kernel-len-data/tb_kc.out`):

   | `len_p`, `len_k` | `count_pke` on consecutive EXEC cycles |
   |---|---|
   | 0, 0 | `0 0 0 0 0 0 0 0 ...` |
   | 0, 3 | `1 2 3 0 1 2 3 0 ...` |
   | 2, 3 | `3 0 1 2 3 0 1 2 ...` |
   | 5, 7 | `2 3 0 1 2 3 ...` (fields truncated to 2 bits, so this behaves as 1, 3) |
   | 3, 0 | `4 5 6 7 0 0 0 ...` |

   The only fixed point is 0. **No register setting holds the counter at a stage index s ≠ 0 for the
   length of a stage.** The FSM is `IDLE -> EXEC -> DONE -> IDLE`, ending EXEC when the HWLP nest ends
   (`fsm.sv`). There is no path that starts the next stage without a CPU START [R].
2. **It is unfinished in the generator [M].** `cfg_ntt_1u_3stream_k8.hjson` (only change: `kernel_len : 8`)
   generates without error. It then fails in two places:
   - **The test does not compile.** `mage_cva6.h` uses register names that do not exist at k8.
   - **The SoC Verilator build fails** on the generated `age.sv:207`: `syntax error, unexpected end`.

   Getting past that took 5 more workarounds in a scratch copy (none in the tree). It then elaborates
   with width truncations that are real functional bugs (list below). The `kernel_len != 1` branches have
   never been compiled since the DAE rework.
3. **Even a correct per-stage version of it would cover only part of the work [R].** Of the per-stage
   control writes in `ntt*_raw.c`, the templates provide banked storage only for:
   - the AGE words: 40/112 at U1, 160/424 at U4;
   - the PE words: 24/112 at U1, 96/424 at U4.

   `FLB_HWL` and `STRIDES` (48/112 at U1, 168/424 at U4) have no banked storage at all.
4. **A configuration memory does not reduce the number of MMIO writes for one transform [I].** The 8
   stage configurations still have to be written: 112 words at U1 and 424 at U4, the same count, now to
   different addresses.
   - For **one** transform, the saving is bounded by 7 of the 8 START/poll rounds.
   - The large saving comes only when the configuration **stays resident across many transforms**
     (section 4).

Per the brief's stop conditions ("templated but never completed"), I stopped here. **I did not write
`ntt1u_k8.c` and did not measure an "after" column.** No working mechanism exists to run it on, and
making one is new RTL, not a configuration change.

## 1. What `kernel_len > 1` changes (task 1, read before building) [R]

| item | `kernel_len = 1` (today) | `kernel_len = 8` | source |
|---|---|---|---|
| AGE config memory `ACC_CFGMEM_SIZE` | 1 | 8 per AGE | `agu_pkg.sv.tpl:87` |
| PE config memory `KMEM_SIZE` | 1 | 8 per PE | `pea_pkg.sv.tpl:32` |
| AGE address | constant 0 | `count_pke`, or 0 if `GEN_CFG.S_N_T_*` | `agu.sv.tpl:227-235` |
| PE / crossbar address | constant 0 | `count_pke` delayed 5 cycles, or 0 if "static, not time-multiplexed" | `mage_top.sv.tpl:430-453`, `k_controller.sv.tpl:55-68` |
| PKE counter | absent | +1 **every EXEC cycle**, wraps at `len_k`; loads `len_p` outside EXEC | `k_controller.sv.tpl:35-48` |
| `len_p`/`len_k`/`len_e` width | - | **2 bits** (`NBIT_LP_P_K_E = 2`); the register fields are 4 bits; `len_e` unused | `pea_pkg.sv.tpl` |
| AGE pipeline | static: config used combinationally | "Time-Mux": 1/2/3-deep delay lines so each AGE pipe stage sees the config of its own cycle | `age.sv.tpl:79-115, 177-243` |
| new registers | - | `PKE`, `PEA_CONTROL_SNT` (one bit per PE) | `mage_regs.hjson.tpl:163,271` |
| register map | 42 registers, `0x000-0x0a4` [M] | **140 registers, `0x000-0x22c`** [M] | generated `mage_regs.h` (`kernel-len-data/k8_mage_regs.h`) |
| `CFG_MAGE_AGE_s`, `CFG_PE_rc` | one register each | multireg `_s_0.._s_7`, `_rc_0.._rc_7`; layout `[AGE][k]` | same |
| driver | - | `mage_set_pke()`, `mage_set_pea_control_snt()` | `mage.h.tpl:201,271` |

The delay lines in the AGE, the 5-cycle delayed PE address and the prologue/kernel/epilogue fields
only make sense if the context changes from one cycle to the next. That is time multiplexing of the
array for one loop body with II > 1. It is not reconfiguration between loop nests.

What the software would have had to do differently, had it worked:
- write all 8 contexts per AGE and per PE at `[AGE][k]` offsets;
- set `PKE` and the `S_N_T_*` / `PEA_CONTROL_SNT` bits.

The existing `REG_CFG_MAGE_AGE(i)` / `REG_CFG_PE(r,c)` macros index `i*4` from one base, so at k8 they
would land in AGE 0's / PE 00's context slots.

## 2. Generation and elaboration (tasks 2-3) [M]

Flow as in CLAUDE.md: `mage-detach` → `make mage-gen MAGE_CFG_HJSON=config/dae/cfg_ntt_1u_3stream_k8.hjson`
→ `Flist.mage` sed → `mage-attach` (`--status`: `cfg_ntt_1u_3stream_k8.hjson (MATCH)`) → `rm -rf work-ver`.

- `make mage-gen`: succeeds (only the usual regtool multireg warnings).
- `make magesim TAR=ntt1u_raw/ntt1u_raw.c` with `MAGE_CHECK_STRICT=1`: first line `[WARNING] ... wrong
  configuration`. Strict mode stopped it, which is correct, since the test is tagged for the k1 config.
- A temporary copy tagged for k8 got `[INFO] Mage configuration match: cfg_ntt_1u_3stream_k8.hjson`, then
  failed in GCC. The test did not compile; the driver `mage.c` did:
  `mage_cva6.h: 'MAGE_CFG_MAGE_AGE_0_REG_OFFSET' undeclared ... did you mean 'MAGE_CFG_MAGE_AGE_0_4_REG_OFFSET'`
  (same for `CFG_PE_00` and `OUT_PEA_SEL`).
- `make verilate target=cv32a60x` (the SoC model `magesim` builds): **`age.sv:207:3: syntax error, unexpected end`**.

Blockers found, in the order the tools reported them. I continued with throw-away workarounds in a
scratch copy to get past each one; they are in `kernel-len-data/scratch-lint-workarounds.diff`, are
**not** fixes and were not applied to the tree.

| # | where | problem | evidence |
|---|---|---|---|
| 1 | `age.sv.tpl` time-mux `always_ff` | stray `end`: does not parse | [M] SoC verilate |
| 2 | `age.sv.tpl` | resets `start_banks_2`, declared `start_bank_2` | [M] lint |
| 3 | `age.sv.tpl` | `iv_const_1[0] <= iv_const_1[1]`: the delay line runs backwards and `[1]` is never written | [R] |
| 4 | `age.sv.tpl` consumers | the whole `[2:0]` delay-line arrays (`n_banks_2`, `block_size_2`, `start_bank_2`, `stream_lns_2`, `is_acc_store_2`, `iv_const_1`) are used as scalars | [M] lint `WIDTHTRUNC` at `age.sv:243,278`, case/add width at `:357,363,376` |
| 5 | `cfg_regs_ls_stream_sel.sv` (hand-written) | ports and shapes predate the DAE rework (`l/s_stream_sel`, `[N_BANKS_GROUP][N_BANKS_PER_STREAM]`) vs `mage_top` (`load_age_sel`/`pea_dmem_sel`, `[N_AGE_TOT]`) | [M] `PINNOTFOUND` x4 |
| 6 | `cfg_regs_out_pea.sv` (hand-written) | shape `[N][1:0][KMEM][LOG_M]` vs `mage_top` `[N_OUT_PEA][KMEM][2]` | [R] (stand-in used) |
| 7 | `mage_top.sv.tpl` | `reg_static_n_timemux_cgra_pea` used, never declared (implicit 1-bit net); per-PE "snt" is not implemented, all PEs share one address | [M] `IMPLICIT` |
| 8 | `peripheral_regs.sv.tpl` | reads `gen_cfg.s_n_t_mage{,_pea_out_regs,_xbar}`; the hjson defines `S_N_T_AGU/PEA/PEA_SEL_OUT_REGS/LOAD_STREAM/STREAM_STREAM` | [M] "Member not found", Verilator internal error |
| 9 | `pea_pkg.sv.tpl` | `NBIT_LP_P_K_E = 2`: at most 4 reachable contexts in steady state, whatever `kernel_len` is | [M] `tb_kc` |
| 10 | `peripheral_regs.sv.tpl` | `OUT_PEA_SEL` count formula gives 64 bits; the flattening needs 80 at k8 | [M] lint `SELRANGE 65:64 outside 63:0` |
| 11 | `sw/mage_cva6.h.tpl` | register macros not adapted to the multireg names or the `[AGE][k]` layout | [M] GCC |

After the scratch workarounds (1, 2, 5-8), `mage_top` lints with **0 errors**. The remaining warnings are
`kernel-len-data/k8_lint_after_workarounds.txt`, and items 3, 4, 9 and 10 among them are functional.
Under the 2-hour limit of the brief I stopped there. Making it lint would not have made it a per-stage
mechanism (Verdict, point 1).

U4 k8 was **not** generated. Items 1-8 and 11 are independent of the unit count [R].

## 3. Cycle table (task 6)

**Before** = the committed whole-file `-O2` baselines of `profile-sweep-O2.md` [M].
- U1 Raw was **re-measured today** after restoring U1 (`nttp1u_raw`, `-O2`, strict, first line
  `[INFO] Mage configuration match: cfg_ntt_1u_3stream.hjson`).
- All 232 data fields of the parsed report equal the committed JSON.
- `hw_errs 0`, host check 0/0.
- `tohost = 0` after 193,064 cycles, the same as before, so not truncated.

**After** = **not measurable**: `kernel_len = 8` does not build, and it does not implement per-stage sequencing.

| cycles, `-O2`, Raw | U1 before [M] | U1 after | U4 before [M] | U4 after |
|---|---:|---|---:|---|
| `T_exec` | 2,144 | n/a | 608 | n/a |
| `T_kernel` | 3,711 | n/a | 5,613 | n/a |
| **`T_total`** | **10,538** | n/a | **12,443** | n/a |
| of which stage-independent cfg | 216 | | 985 | |
| of which stage-dependent cfg | 781 | | 3,418 | |
| of which START->DONE (8 rounds) | 2,714 | | 1,210 | |
| of which scatter + gather | 6,827 | | 6,830 | |

### What a real per-stage mechanism could buy [I]

This is a projection from the measured components above. It is not a measurement. It assumes new RTL:
- a stage counter advanced on HWLP end;
- an FSM that re-enters EXEC by itself;
- 8-deep storage for AGE, PE, `FLB_HWL` **and** `STRIDES`;
- a hardware gap between stages, which is unknown and taken as 0 here.

| `T_total`, cycles [I] | U1 Raw | U4 Raw | U4 faster than U1? |
|---|---:|---:|---|
| measured today | 10,538 | 12,443 | no (+1,905) |
| A. configuration rewritten for every transform, 1 START instead of 8 (saves at most 7/8 of the 570 / 602 START/poll overhead) | ≥ ~10,040 | ≥ ~11,920 | **no** (+~1,880) |
| B. configuration resident across transforms (scatter + gather + 1 START + 8 x `T_exec` + ~75 START/DONE latency) | ~9,050 | ~7,510 | **yes** (-~1,540) |

- **Write cost, measured indirectly.** Loading 8 configurations costs the same number of MMIO writes as the
  8 reconfigurations: 112 at U1 and 424 at U4, at ~8 cycles per write [M, `profile-sweep-O2.md` §3].
  The larger register map (140 vs 42 registers) does not add writes; it moves them.
  So case A saves only START/poll latency, and U4 stays behind U1, because the 3,418 cycles of writes are still there.
- **Writes that could be skipped today.** Only **7/112 (U1) and 37/424 (U4)** per-stage writes repeat the
  previous stage's value [M, count over the test sources], ~55 / ~300 cycles. This is a software-only
  saving and does not change the U1/U4 ranking.

### Residual breakdown, and whether stage-independent configuration becomes the bottleneck [M + I]

- In the **measured** state at `-O2`, stage-independent configuration is **216 / 10,538 = 2.0 %** (U1) and
  **985 / 12,443 = 7.9 %** (U4) of `T_total`. The study's ~3,454 cycles at U4 is the `-O0` figure (3,476 [M]).
  At `-O2` it is 985, so it does **not** become "the new bottleneck" against 608 of `T_exec`.
- In case A [I] it would be 2.2 % / 8.3 %.
  In case B [I] it is 0 per transform, provided it is resident too; it is plain registers today, so it would be.
- In both cases, **scatter + gather (~6.83 k) is the dominant residual: 68-91 % of `T_total` [I]**.
  That is PLAN Phase 2, not this one.

### Is U4 now faster than U1?

**No. Nothing changed, because nothing could be enabled.** Measured `T_total`: U4 Raw 12,443 vs U1 Raw 10,538.
Why [I]:
- U4 spends 3,418 cycles rewriting 424 stage-dependent registers against 608 cycles of `T_exec`.
- Removing START rounds does not remove those writes.
- U4 wins only if the per-stage configuration (including strides and loop bounds) is held in hardware
  **and** reused across transforms (case B).

## 4. What this means for the plan

- **PLAN.md "What would make this plan wrong", first bullet, has happened.** Removing stage-dependent
  reconfiguration needs real RTL.
- The useful parts of the templates are the storage shapes (`[AGE][k]`, `[PE][k]`) and the register-map
  generation. The counter semantics, the AGE time-mux pipeline and the FSM do not apply.
- A minimal per-stage design [I] would:
  - keep the **static** AGE pipeline (avoiding blockers 1-4 entirely);
  - index the existing `[k]` storage with a *stage* counter advanced on `end_lp`;
  - add 8-deep `FLB_HWL` and `STRIDES`;
  - add an EXEC → EXEC transition with a drain guarantee, because stage s+1 reads the SpM words stage s
    wrote, and today the CPU round-trip provides hundreds of cycles of slack.
- **It pays off at U4 only if the configuration is reused across transforms (case B).** ML-DSA does run many
  same-size NTTs, but the plan should decide this against Phase 2. Phase 2 removes ~6.8 k cycles of
  scatter/gather per transform at every U; this removes at most ~3.4 k, at U4 only, under reuse.

## 5. Files

- `reports/kernel-len-data/cfg_ntt_1u_3stream_k8.hjson`: the experiment config. It is kept here and not in
  the submodule, to avoid a submodule commit; copy it to `ips/Mage-and-Rogue/config/dae/` to reproduce.
- `tb_kc.sv`, `tb_kc.out`: counter testbench and output. Build:
  `verilator --binary --timing agu_pkg.sv pea_pkg.sv k_controller.sv tb_kc.sv --top-module tb_kc`,
  using the k8-generated files.
- `k8_soc_verilate_errors.txt`, `k8_probe_compile_errors.txt`, `k8_lint_after_workarounds.txt`, `k8_mage_regs.h`.
- `scratch-lint-workarounds.diff`: scratch-only edits used to enumerate blockers. **Not a fix; do not apply.**

State at the end: U1 regenerated from `cfg_ntt_1u_3stream.hjson`, `mage-attach --status` MATCH,
`work-ver` rebuilt by the verification run, and the k8 hjson and temporary probe test removed. No template
or RTL in the tree was changed, and the external-stall patch was not applied.
