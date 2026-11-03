# P0 software SHAKE baseline on cv32a60x: test plan and how to run it

Branch `keccak_study`. Written 2026-11-03. **Status: the test is written and checked on the host and
standalone (RISC-V compile + link). It has NOT been run on the SoC (`make magesim`). No cycle number exists
yet; this document contains none.** It closes the open issue "the P0 baseline is not measured anywhere in this
repo" of `keccak-bridge-design.md` section 10, once it has been run.

## 1. Files

| file | role |
|---|---|
| `verif/tests/custom/mage_tests/shake_baseline/shake_baseline.c` | the test (CPU-only, no Mage access) |
| `verif/tests/custom/mage_tests/shake_baseline/shake_vectors.h` | golden vectors (generated, committed) |
| `verif/tests/custom/mage_tests/shake_baseline/gen_vectors.py` | generates the vectors from Python `hashlib` |
| `verif/tests/custom/mage_tests/shake_baseline/parse_shake_log.py` | reads `shake_report[]` back from the trace and prints the table |

## 2. Command to run later (needs the build lock; the SoC must already be attached, any config)

The results are read from the RVFI commit trace (like the `nttp` tests), so the run must be a **traced**
build (`TRACE_FAST=1`; this is a different Verilator model than the untraced one, so delete `work-ver`
first if the current one is untraced, and again afterwards if the next user needs the untraced model).

```bash
source ~/RIGOLETTO/env.sh && cd $CVA6_DIR/verif/sim && TRACE_FAST=1 make magesim TAR=shake_baseline/shake_baseline.c MAGESIM_OPT=-O2 MAGESIM_ISS_TIMEOUT=2000
```

Then, from the repo root (replace `out_*` with the run directory that was just written):

```bash
python3 verif/tests/custom/mage_tests/shake_baseline/parse_shake_log.py \
  --log verif/sim/out_*/veri-testharness_sim/shake_baseline.cv32a60x.log \
  --elf verif/sim/out_*/directed_tests/shake_baseline.o --json reports/shake-baseline-data/o2.json
```

`RISCV` must be set (`env.sh` does it). Run once with `MAGESIM_OPT=-O2` (primary figure) and once without
(`-O0`, the project default, for comparison with the `-O0` NTT numbers). The SoC configuration does not
affect the result; the test does not touch Mage. Check `*** SUCCESS *** (tohost = 0)` in the `.iss` log and
that `parse_shake_log.py` prints `errs_total=0` (its exit code is 1 otherwise).

**Read the first three lines of `make magesim` output.** The test carries the tag
`// MAGE_CFG_HJSON = ips/Mage-and-Rogue/config/dae/cfg_ntt_1u_3stream.hjson`.
`check_mage_cfg.py` has no "no accelerator" tag value; without a tag it prints a warning (case C), with a
tag that differs from the attached config it prints a mismatch warning. Neither stops the run. The test does
not touch Mage, so the warning is harmless here. Pick the tag to match whatever is attached to avoid the
noise; `cfg_ntt_1u_3stream` is the one the other `nttp1u`/`bank_conflict` tests use.

## 3. What is measured (all intervals are CVA6 `mcycle` deltas)

| report field | what it is |
|---|---|
| `kf32_cold`, `kf32_warm_x8` | Keccak-f[1600], 32-bit implementation: 1 cold call; 8 chained warm calls (divide by 8) |
| `kf32_warm_ins_x8` | `minstret` of the 8 warm calls (divide by 8) |
| `kf64_cold`, `kf64_warm_x8` | same structure with `uint64_t` lanes, to price the 64-bit type on rv32 |
| `s128_total` (`_cold`) | SHAKE128, 34-byte message, squeeze 3 blocks = 504 B = 126 words (the bridge testbench's 3x42 words). Uninstrumented, warm. 3 permutations |
| `s256_total` (`_cold`) | SHAKE256, 272-byte message (2 full rate blocks), squeeze 1 block (136 B). 3 permutations = "2+1" |
| `s*_absorb/_sq/_perm` | split from an instrumented run: absorb wall, squeeze wall, permutation cycles inside both |
| `mk_*` | ML-KEM-style polynomial, SHAKE128 over a 34-byte seed (`rho` 32 B + 2 bytes), q = 3329, 4 seeds, one of which needs a 4th block |
| `md_*` | ML-DSA / Dilithium-style polynomial, same SHAKE128 seed, 23-bit candidates, q = 8380417, 5 blocks initially |
| `*_total`, `*_p0..p3`, `*_cold_poly0` | uninstrumented cycles: sum over the 4 polys (warm), each warm poly, the very first poly of the run |
| `*_absorb`, `*_absorb_perm`, `*_sq`, `*_sq_perm`, `*_samp` | instrumented split, summed over the 4 polys |
| `*_blocks`, `*_perms` | SHAKE128 blocks squeezed and permutations run (vectors say 3,3,3,4 and 5,5,5,5) |

The repo's NTT tests use **q = 8380417** (Dilithium), so the `md_*` case matches the NTT data; the `mk_*`
case (q = 3329) is the ML-KEM case of the bridge design.

Derived by `parse_shake_log.py` (per polynomial): total = `*_cycles_per_poly`; permutation time =
`*_perm_per_poly`; squeeze/copy = `*_squeeze_copy_per_poly` (squeeze wall minus permutations: the state to
buffer word copy); absorb non-permutation = `*_absorb_nonperm_per_poly`; **`C_s` = `*_Cs_sample_per_poly`**
(rejection-sampling compute); `*_residual_per_poly` = instrumented total minus the four parts (loop and
`mcycle`-read overhead, should be small).

Instrumentation cost: the instrumented run adds about 10 cycles per permutation (the wrapper's own two
`mcycle` reads). The **headline totals come from the uninstrumented run**; the split from the instrumented
one. The split need not add up exactly to the headline; the residual line says by how much.

## 4. Expected report format

```
correctness: errs_total=0 (kf=0 s128=0 s256=0 mk=0 md=0)
--- raw report ---
kf32_cold ... sentinel
--- derived (cycles) ---
kf32_cycles_per_perm_warm   <C>        kf64_over_kf32  <ratio>
mk_cycles_per_poly <T>  mk_perm_per_poly <P>  mk_squeeze_copy_per_poly <S>  mk_Cs_sample_per_poly <Cs> ...
```

Quote it as: "`T_cpu_poly` = N cycles per polynomial (cv32a60x, `-O2`, 32-bit lanes), of which
permutation P, squeeze copy S, sampling `C_s`". **Always say the interval**: these are complete CPU costs
of the stated software operation, there is no accelerator, and the NTT `T_exec/T_kernel/T_total` names do not
apply. State the optimisation level. A test run with `errs_total != 0` is not a result; the exit code is
then non-zero and `DRAM_BASE[0] = 0xDEADBEEF`.

## 5. What each number is used for

| number | used in |
|---|---|
| `kf32_cycles_per_perm_warm` | P0 "Keccak" cell of the table in `keccak-bridge-design.md` section 6 (replaces "not measured"); compared with the core's 26 cycles for the speedup of the permutation itself |
| `s128_total`, `s256_total` | end-to-end software cost of the exact workload of the bridge testbench (3 x 42 words) |
| `mk_perm / mk_squeeze_copy / mk_Cs / mk_total` | the P0 row of that table: `C_s` is common to P0-P2 and was unknown; squeeze copy is the part P1/P2 replace with ~16 cycles/word SpM loads; the total is the denominator of every bridge speedup |
| `md_*` | the same for ML-DSA, and against the NTT data (same q) |
| `kf64_over_kf32` | whether the `uint64_t` reference code (the repo's `fips202.c` style) overstates the baseline, as the `int64_t` `montgomery_reduce()` did for the NTT. Quote the faster of the two as the baseline |

After the run, add the 256 x ~10.5 cycle coefficient store (~2,700, from `profile-sweep-O2.md`) to the
polynomial total to get the end-to-end P0 figure the design document tabulates (the test measures the
sampling but not the scatter into the SpM, since it uses no accelerator).

## 6. What was checked now (no SoC run; no CVA6 cycle count exists)

- `gen_vectors.py` validates its own Keccak-f against `hashlib` shake_128 and shake_256 (message lengths
  0..400, 700 output bytes) before writing vectors; the generator asserts on any difference.
- `shake_baseline.c` built with `-DHOST` (`gcc -O0` and `-O2`): 0 mismatches against the vectors in all
  five groups; a deliberately corrupted vector makes it report mismatches and exit non-zero (negative control).
- Built for `rv32imc_zba_zbb_zbs_zbc_zicsr_zifencei`, `ilp32` with the options `cva6.py` uses
  (`syscalls.c`, `crt.S`, `link.ld`, `-nostdlib`), at `-O0` and `-O2`; both link.
- The `-O2` ELF was executed on the **Spike ISS** (standalone, rv32imc_zba_zbb_zbs_zbc_zicsr), not on the SoC:
  exit code 0, and `parse_shake_log.py` run on its commit log reports `errs_total=0`, so the target code and
  the parser are consistent. Spike's `mcycle` counts instructions, so the cycle fields of that run are
  **instruction counts, not CVA6 cycles** and are not reported. The `-O0` Spike run did not finish within
  590 s, so `-O0` is checked on the host and by compile/link only.
- Only the instruction count is meaningful from that run: about 21.6 k instructions per `keccakf32` at `-O2`
  (about 900 per round). See section 7.

## 7. Limitations and open points

- **The 32-bit permutation is plain 2 x `uint32_t` lanes, not bit-interleaved.** `cva6.py` builds
  with Zbb (`rv32imc_zba_zbb_zbs_zbc`, `RVB=1` in the core config), where a 64-bit rotate by a constant costs
  ~6 ops on plain halves but only 2 `rori` when bit-interleaved (at the price of converting the absorbed
  and squeezed words). The interleaved variant was not implemented, so the figure is a fair compact
  baseline but possibly not the cheapest one. Per `CLAUDE.md`, do not quote a speedup against it outside the
  project without that comparison.
- The `uint64_t` timing (`keccakf64`) is the permutation only, not the reference `fips202.c` including its
  `load64`/`store64` byte loops, which would cost more.
- The polynomial totals are 4 seeds, 1 warm and 1 cold pass; the cold `*_cold_poly0` includes
  instruction-cache misses. ML-KEM blocks per poly are 3,3,3,4 by construction (one seed was picked to
  exercise the refill), so `mk_cycles_per_poly` is slightly above the typical 3-block case; `mk_p0..p2`
  are the 3-block values.
- **The permutation is probably not tight.** ~21.6 k instructions per permutation (Spike, `-O2`) is about
  twice what optimised rv32 Keccak implementations are usually quoted at (a figure from memory, not checked
  here), and `kf64` has about the same count. Treat the first CVA6 figure as an upper bound on the software
  baseline until the permutation is tightened (all-register rounds, or the interleaved variant). Do not quote
  a bridge speedup from it outside the project.
- Not measured: instruction-cache or data-cache sensitivity beyond the cold/warm split.
