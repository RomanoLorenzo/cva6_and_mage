# Chained A·s inside the Mage scratchpad: NTT → pointwise → accumulate → INTT

Branch `keccak_study`, 2026-11-03, PLAN.md Phase 2 (`mage-chain-pipeline`). `ips/Mage-and-Rogue` at `3c18685` (= gitlink); **no template, RTL or hjson was changed**. Configs used: the existing `cfg_ntt_{1,2,4}u_3stream.hjson`.
Verilator 5.008, cv32a60x, whole-file `-O2` (`MAGESIM_OPT=-O2`), `MAGE_CHECK_STRICT=1`. Every `make magesim` printed `[INFO] Mage configuration match: cfg_ntt_<U>u_3stream.hjson` as its first line (`chain-pipeline-data/*.magesim.head`). Every run ended with `*** SUCCESS *** (tohost = 0)` and a complete report (start and end magic), so none was truncated (`termination.txt`).

Tags: **[M]** measured, **[R]** read from the RTL, **[I]** inferred/derived (formula given).

**All speedups are project-internal.** They come from one input, one SoC model, and a C baseline compiled by GCC. Do not quote them outside the project.

## 0. Summary

1. **The whole chain runs inside the SpM, bit-exact, at U1, U2 and U4 [M].** The chain is one output polynomial of A·s for ML-DSA-65 (l = 5), exactly as reference keygen computes it: `ntt(s_j)`, `Σ_j montgomery(A_j·ŝ_j)`, `reduce32`, `invntt_tomont`.
   - 0 mismatches against a host-computed golden, at all 20 intermediate checkpoints (5 ŝ_j, 5 partial accumulators, reduce, 8 INTT layers, scaling) and on the final result.
   - This holds in all 6 debug builds (3 configurations × II=2 / II=1) and all 6 timed builds.
   - The CPU writes s once and A once per row, and reads one polynomial. Nothing else crosses the bus.
2. **No new RTL and no fourth stream were needed for the data win.**
   - Pointwise-multiply-accumulate **is** the forward-NTT butterfly, unchanged: `a + mont(b·ζ)` with a = accumulator, b = ŝ_j, ζ = A_j streamed through the twiddle stream. Only the address generators change.
   - The inverse NTT needed a new 8-PE Gentleman-Sande mapping (section 2.3). `reduce32` and the n⁻¹ scaling are small new mappings.
3. **Cycles per output polynomial of A·s, `T_total`, II=2 as in the verified NTT [M; D]:**

   | | U1 | U2 | U4 |
   |---|---:|---:|---:|
   | Mage chain | **27,388** | **26,200** | **29,108** |
   | software, same work, 32-bit `-O2` | 90,149 | 89,884 | 89,729 |
   | speedup | **3.29x** | **3.43x** | **3.08x** |

   With the four kernels that tolerate it at true II=1 (finding 5), these become 24,892 / 24,986 / 28,494, i.e. 3.62x / 3.60x / 3.15x.
4. **Data movement is still the dominant cost, but it is now the irreducible part.**
   - The CPU has to put A into the SpM: 1,280 words per row, 11.5 k cycles, **42 % of `T_total` at U1** [M].
   - Per output polynomial the CPU also writes s/6 and reads 256 words: 1.9 k + 2.9 k.
   - In total, data movement is 60 % of `T_total` at U1 [D]. This is no longer the ~6.8 k of scatter/gather per *operation*: it is paid once per input and once per output.
5. **The verified NTT runs at II = 2, not 1 [R][M].**
   - `REG_GEN_CFG[3:0]` is `reg_II = II − 1` (`hwlp.sv`: the period is `reg_II + 1`). Every NTT test writes 1, so the period is 2 cycles. This is why `T_exec = n/U + 12` = 2 × 128/U + 12.
   - FWD, PWA, RED and SCL are bit-exact at `reg_II = 0` at every U [M]. This halves their `T_exec`.
   - The GS INTT mapping uses the 2-cycle operand hold, so it stays at II = 2 (section 2.3).
6. **Copy method (requested) [M]**, U1, 256 words, `mcycle` including the trailing fence:
   - Writes: **~7.1 cycles/word whatever the form**: loop, `memcpy`, fully unrolled.
   - Reads: loop **16.1**, `memcpy` **11.4**, fully unrolled **11.7**, unrolled "8 loads then 8 stores" **11.5**.
   - So unrolling does not help stores at `-O2`; it helps loads by 29 %. The chain uses the loop for writes and the 8-load batch for reads.
7. **U4 is still the slowest on `T_total` [M].** Configuration writes grow linearly with U: 209 / 406 / 787 control writes per row, 1.5 k / 3.1 k / 6.3 k cycles, against `T_exec` per row of 5.6 k / 2.9 k / 1.5 k.
   - U2 is the best of the three at II=2. U1 at II=1 is best overall.
8. **Capacity finding, against study §3.1 [R][M]:**
   - An AGE flat address is 10 bits (`NBIT_FLAT_ADDR = clog2(BANK_SIZE)`), so one AGE reaches 1,024 words of its stream.
   - In the 2U-bank XOR layout the NTT needs, only rows `0 .. 1024/2U − 1` of each Ping/Pong bank are reachable: 50 % at U1, 25 % at U2, **12.5 % at U4**.
   - The chain therefore works with "windows" of 4 polynomial slots per stream at every U, and uses 7 of the 8.
   - **The area argument pulls the other way.** The XOR-addressable capacity does not grow with U. The extra rows are reachable only in single-bank mode.
9. **Fourth stream / overlap: analysed, not built (section 6).**
   - Under the bank-conflict contract, no stream is free during FWD, PWA or INV, so the CPU cannot write the next A while those kernels run.
   - Twiddle-bank replication cannot be reduced to free a bank: banks matter, not rows (rule R5).
   - The most a fourth stream could save is the Mage busy time per row: ≤ 6.65 k (U1) / 4.0 k (U2) / 2.85 k (U4) cycles of 27-29 k.
   - It needs a new MEM_IN placement (`n_pe_in_mem` 3 → 4) and a 4-stream generation that has never been built here.

## 1. What was asked, and what was done

| brief item | status |
|---|---|
| 1. fourth stream | Analysed (section 6). Not needed for the data win; overlap gain bounded and not built |
| 2. pointwise multiply | Done: forward-NTT PE configuration reused **unchanged**, address generators only |
| 3. accumulate, using `ACC`/`is_acc_store` | Done **without** them: the butterfly's own `ADD` does it at no PE cost. Why `ACC` was not used is in section 2.2 |
| 4. inverse NTT | Nothing existed (searched the repo for `invntt`/`intt`/inverse-NTT code: none). Written: new GS mapping, bit-exact |
| 5. chain, CPU writes once, reads once | Done. `kernel_len > 1` is unusable (`kernel-len.md`), so the CPU reconfigures between kernels, but the data stays put |
| 6. bit-exact, then measure; all three intervals + cycles per output polynomial | Done for U1, U2, U4, II=2 and II=1 |
| coordinator: all configurations | Done |
| coordinator: copy-method comparison | Done (section 4) |
| external-stall patch | **Not applied.** The design obeys the contract without it (section 3.3) |

## 2. The kernels

All AGE words, strides, PE words and constants come from `chain/make_chain.py` and are emitted as straight-line register writes ("Raw" style). The generator tracks the register file and **writes only registers whose value changes**. Kernel order per output polynomial: PWA ×5, RED, INV ×8, SCL. Before that, once per s: FWD ×8 for each of the five s_j.

Constant offsets (slots, twiddle tables, A) use hardware loop 3 held at a constant value (`ILB = FLB = 4` for loop 3). Each AGE's IV3 stride then adds `4 × stride3`. This is needed because `iv_const` is only 8 bits [R `agu_pkg.sv`]. The loop is legal: `hwlp.sv` loads `iv` outside EXEC, and `end_condition[3]` is constantly true.

### 2.1 FWD (forward NTT layer)

This is the verified `ntt{U}u` configuration: the same address patterns, including the U2 stage-7 and U4 stage-6/7 special cases, and the same PE words. The only addition is a slot offset on the data AGEs.

At U1 the generated AGE words for stage 0 equal `ntt1u_raw.c` stage 0 word for word.

### 2.2 PWA: accumulate + pointwise multiply = the forward butterfly

The forward PE configuration computes `PE(r0,3) = a + mont(b·ζ)` and `PE(r1,3) = a − mont(b·ζ)`, where a is on row r0's port, b on row r1's port, and ζ on `MEM_IN_2` (the twiddle stream). With **a = accumulator, b = ŝ_j, ζ = A_j**, `PE(r0,3)` is exactly `acc + montgomery(A_j·ŝ_j)`, the reference's `poly_pointwise_montgomery` + `poly_add`.

| AGE | PWA j |
|---|---|
| row r0 window load | acc, in the window that holds ŝ_j. Disabled for j = 0, where `PE(r0,0)` ingests its constant (0) instead |
| row r1 window load | ŝ_j |
| twiddle AGE u (bank u of stream 2) | A_j at rows 512+ |
| row r0 store, other window | acc′ |
| row r1 store | disabled (`valid = 0`). The a − W output is not written |

There are 256/U iterations per CU. Iteration j′ of CU u handles coefficient `U·j′ + u`.

**Why not `ACC` / `is_acc_store` [R]:**
- (i) Accumulating in a PE needs the five products of one coefficient on consecutive iterations. A_j and ŝ_j would then be addressed with stride 256 over 1,280 words, beyond the 1,024 words one AGE can reach.
- (ii) `hwlp_rou.sv` sets `init_acc_done` on the first accumulator reset and clears it **only on `rst_n`**. A second accumulation kernel after power-on would take the other reset path. This was not tested.
- (iii) The butterfly's `ADD` already does it, at zero extra PEs.

### 2.3 INV: a Gentleman-Sande layer at II = 2

GS needs `s = a + b` and `r = mont(ζ·(a − b))`.
- On this array a and b arrive on **different rows**: two AGEs of one stream map to rows r0/r1 (`pea_in_mem_placement`).
- A PE has one delay input. So at true II = 1, forming a − b needs one forwarding PE, and aligning s with r needs a second one: 9 PEs.
- Skewing the two loads instead would put two iterations' addresses on the same stream in one cycle, which collides in the XOR layout [I]. At U1 the bank is `parity(f)`. For example, with len 2, a(1) = 1 and b(0) = 2 have the same parity, so they hit the same bank.

At II = 2, which is what the NTT already uses, `in_data_pea` holds each operand for 2 cycles. That allows this 8-PE mapping per CU, with all values verified at the cycle level by the passing checkpoints:

| PE | op | delay output |
|---|---|---|
| (r0,0) | `SUB(MEM a, D_DOWN b)` → d @2 | fwd D_DOWN, depth 3 (b for (r1,1)) |
| (r1,0) | `MULH(UP d, MEM_IN_2 ζ)` → hi @3 | ingest b, depth 1 |
| (r0,1) | `MUL(LEFT d, MEM_IN_2 ζ)` → lo @3 | ingest a, depth 4 |
| (r0,2) | `MUL(LEFT lo, K=QINV)` → t @4 | - |
| (r1,3) | `MULH(NW t, K=Q)` → th @5 | - |
| (r1,1) | `FW_A(D_NW b)` → b @5 | ingest LEFT (hi), depth 1 |
| (r1,2) | `ADD(D_NW a, LEFT b)` → **s @6** | fwd D_LEFT (hi) |
| (r0,3) | `SUB(D_SW hi, DOWN th)` → **r @6** | - |

- Loads a and b are at `hwlp_rf_sel` 0, ζ at 2, both stores at 8.
- s and r leave in the same cycle, from different rows, so the two writes hit the two banks the XOR layout guarantees are different.
- `OUT_PEA_SEL` is column 3 for even rows and column 2 for odd rows. The row-r0 store AGE writes index j+len and the row-r1 store AGE writes index j.
- Each INV layer uses the address pattern of the forward layer with the same `len`.
- Twiddles come from a second table at rows 256..511 of every twiddle bank: `itw[p] = −zetas[3m−1−p]` for `p ∈ [m, 2m)`, `m = 128/len`. This makes the reference's decreasing `−zetas[--k]` order an increasing affine index. AGE strides are unsigned 8-bit and cannot count down.
- `T_exec` per layer is 269 / 141 / 77 cycles [M]: one cycle more than FWD, because the pipeline is deeper.

### 2.4 RED (`reduce32`) and SCL (`mont(41978·x)`)

- **RED**, per row: `ADD(x, K=2²²)` → `ARSH(·, K=23)` → `MUL(·, K=Q)` → `SUB(x delayed 3, ·)`. Both rows work, so 2 coefficients per CU per iteration with the stage-0 address pattern. Store `hwlp_rf_sel` 6.
- **SCL**: the forward configuration with a = constant 0 and b·ζ replaced by `b·K` (`K = 41978` in `PE(r1,0)` and `PE(r1,1)`). Out = `0 + mont(41978·b)`.

## 3. SpM layout and the bank-conflict contract

### 3.1 Windows and slots

Ping and Pong are each used as one 1,024-word XOR window: 4 slots of 256 words. The twiddle stream is used in single-bank mode, rows 0..1023 per bank.

| where | content |
|---|---|
| Ping slot 0 | accumulator (PWA j = 1, 3 write it, j = 2, 4 read it); then RED output, INTT ping |
| Ping slots 3, 1, 2 | ŝ_0, ŝ_2, ŝ_4 (resident across the k rows) |
| Pong slot 0 | accumulator (PWA j = 0, 2, 4 write it); RED input |
| Pong slots 1, 2 | ŝ_1, ŝ_3 |
| Pong slot 3 | forward-NTT scratch for the Ping-resident s_j, INTT pong, **final output** |
| twiddle bank u, rows 0..255 / 256..511 | `zetas` / `itw`, replicated per CU (one-off preload) |
| twiddle bank u, rows 512..767 | A_j, de-interleaved: `A[U·r + u]` at bank u, row 512 + r. The CPU's interleaved external map produces this from a **linear** write at stream offset `512·U + i` [R decoder table, bank-conflict.md §4; M: bit-exact] |

**Slot constraint [R].**
- In the XOR map, `bank = (f mod 2U) ^ (parity(f >> log2 2U) << …)`. The slot bits are part of that parity.
- A PWA kernel reads acc and ŝ_j from the same window at the same in-slot offset. The two are in different banks only if `popcount(slot_acc)` and `popcount(slot_ŝ)` have different parity.
- So slots {0,3} pair with {1,2}. The generator asserts this. A layout such as acc in slot 0 with ŝ in slot 3 would collide every cycle.

### 3.2 Why not more polynomials per window

`NBIT_FLAT_ADDR = 10`: an AGE reaches 1,024 words of its stream [R `agu_pkg.sv`, `age.sv:235`]. See finding 8 in section 0.

### 3.3 The contract (bank-conflict.md §4)

- The CPU touches the SpM only between a DONE and the next START (R7).
  - `write_A(j)` runs after the previous kernel's `MAGE_WAIT_DONE` and before PWA j's `MAGE_START` (`fence rw,rw`).
  - The debug reads also run between kernels.
- No access goes to an unmapped bank (R8). Window accesses use offsets < 1,024, i.e. the stream's first raw bank. A uses twiddle-stream offset `512·U + i`, i.e. raw bank `4U + U/2` (U ≥ 2) or `4U` (U = 1), always < 5U.
- XOR-mapped addresses are derived from the decoder table, never from C ranges (R3).
- No overlap is attempted, so the missing external stall does not matter.

## 4. CPU ↔ SpM copy methods (coordinator request) [M]

`spm_copy/spm_copy.c` (generated by `make_spm_copy.py`), U1, `-O2`, linear map, Mage idle. Interval: `mcycle` before the first access to after the trailing `fence`. 256 words, cold then warm I-cache, all transfers verified (0 errors).

| variant | cold | warm | cycles/word (warm) |
|---|---:|---:|---:|
| write: loop of volatile stores | 1,849 | 1,816 | **7.09** |
| write: `memcpy` (syscalls.c word loop) | 1,828 | 1,804 | 7.05 |
| write: fully unrolled volatile stores | 1,844 | 1,821 | 7.11 |
| read: loop of volatile loads | 4,151 | 4,133 | **16.14** |
| read: `memcpy` | 2,928 | 2,914 | **11.38** |
| read: fully unrolled | 3,145 | 2,995 | 11.70 |
| read: unrolled, 8 loads then 8 stores | 3,025 | 2,948 | 11.52 |

Write side:
- **At `-O2`, unrolling does not help stores: ~7.1 cycles/word is the floor for all three forms.** The user's 11 vs 32 cycles was an `-O0` effect.
- `profile-sweep-O2.md` measured 10.5 cycles/word for the scatter loop. There the source was the freshly written `vec_in[]`; the stall sat on the load after the SpM store.
- Inside the chain, writing s and A from `const` arrays costs **9.0 cycles/word** [M: 11,490-11,539 cycles / 1,280 words]. The difference from 7.1 is presumably D-cache misses on the 5 KB source arrays; not checked on signals.

Read side:
- Loads gain 29 %: the plain loop is 16.1 cycles/word, any form with the loads not followed by their own store in a tight loop is ~11.4.
- The chain reads with the 8-load batch: **11.3 cycles/word** [M: 2,881-2,884 / 256].

## 5. Measurements

Definitions: per output polynomial = R phase + S phase / k, with k = 6 (ML-DSA-65; ŝ stays resident across the 6 rows).
- **`T_total`** = s write + A write + all configuration + all START→DONE + result read.
- **`T_kernel`** = configuration + START→DONE.
- **`T_exec`** = FSM in EXEC, from the VCD of a traced run of the **same ELF**. The traced report equals the untraced one in every field, at all three U.

Excluded, as in the NTT benchmarks: the one-off twiddle preload (5.7 k / 10.3 k / 19.6 k) and stage-independent configuration (121 / 166 / 275).

### 5.1 Per output polynomial (cycles)

| | U1 II=2 | U1 II=1* | U2 II=2 | U2 II=1* | U4 II=2 | U4 II=1* |
|---|---:|---:|---:|---:|---:|---:|
| s write (1,280 words, once) [M] | 11,490 | 11,493 | 11,492 | 11,486 | 11,484 | 11,484 |
| S: 40 FWD, configuration [M] | 3,692 | 3,726 | 7,627 | 7,633 | 15,383 | 15,368 |
| S: 40 FWD, START→DONE [M] | 13,534 | 8,528 | 9,025 | 6,281 | 6,365 | 5,233 |
| S: 40 FWD, `T_exec` [M VCD] | 10,720 | - | 5,600 | - | 3,040 | - |
| A write (1,280 words, per row) [M] | 11,539 | 11,537 | 11,532 | 11,530 | 11,532 | 11,530 |
| R: 15 kernels, configuration [M] | 1,530 | 1,555 | 3,068 | 3,102 | 6,300 | 6,322 |
| R: 15 kernels, START→DONE [M] | 6,650 | 4,958 | 4,028 | 3,236 | 2,854 | 2,412 |
| R: 15 kernels, `T_exec` [M VCD] | 5,563 | - | 2,875 | - | 1,531 | - |
| result read (256 words) [M] | 2,883 | 2,884 | 2,881 | 2,885 | 2,883 | 2,882 |
| **`T_exec` per poly** [D = R + S/6] | 7,350 | - | 3,808 | - | 2,038 | - |
| **`T_kernel` per poly** [D] | 11,051 | 8,555 | 9,871 | 8,657 | 12,779 | 12,168 |
| **`T_total` per poly** [D] | **27,388** | **24,892** | **26,200** | **24,986** | **29,108** | **28,494** |
| software, same work, per poly [M: sw_r + sw_s/6] | 90,149 | 90,149 | 89,884 | 89,884 | 89,729 | 89,729 |
| speedup on `T_total` | **3.29x** | **3.62x** | **3.43x** | **3.60x** | **3.08x** | **3.15x** |
| speedup on `T_kernel` | 8.16x | 10.54x | 9.11x | 10.38x | 7.02x | 7.37x |
| speedup on `T_exec` (flatters) | 12.3x | - | 23.6x | - | 44.0x | - |
| control writes S / R | 509 / 209 | 510 / 211 | 999 / 406 | 1,000 / 408 | 1,904 / 787 | 1,905 / 789 |
| mismatches (HW vs host golden; SW vs host golden) | 0; 0 | 0; 0 | 0; 0 | 0; 0 | 0; 0 | 0; 0 |

\* II=1: FWD, PWA, RED and SCL at `reg_II = 0`; INV stays at II = 2. `T_exec` was not traced for these builds; START→DONE is measured.

Per kernel, `T_exec` [M VCD], U1 / U2 / U4:

| kernel | U1 | U2 | U4 | formula |
|---|---:|---:|---:|---|
| FWD | 268 | 140 | 76 | 256/U + 12 |
| PWA | 524 | 268 | 140 | 512/U + 12 |
| RED | 267 | 139 | 75 | 256/U + 11 |
| INV | 269 | 141 | 77 | 256/U + 13 |
| SCL | 524 | 268 | 140 | 512/U + 12 |

The `_dbg` builds' full numbers are in the data directory. Timings there include the readback windows.

### 5.2 Software baseline

Same binary, run first, 32-bit only, `mul`/`mulh` Montgomery as in `profile-sweep-O2.md` C2:
- `sw_s` = 5 × `ntt32`: **148,453** cycles.
- `sw_r` = `pointwise_acc32` + `reduce32` + `invntt32`: **65,407** cycles (U1 binary; 65,002-65,407 over the six).
- The `int64_t` `montgomery_reduce` version of the per-row part takes 117,572-117,737 [M]. It is not used for the speedups.
- All baselines match the host golden.

### 5.3 Where `T_total` per polynomial goes (U1, II=2)

| | cycles | share |
|---|---:|---:|
| A write | 11,539 | 42.1 % |
| s write / 6 | 1,915 | 7.0 % |
| result read | 2,883 | 10.5 % |
| configuration (R + S/6) | 2,145 | 7.8 % |
| START→DONE (R + S/6) | 8,906 | 32.5 % |
| of which `T_exec` | 7,350 | 26.8 % |

At U4 the configuration share is 30 % (8,864 of 29,108). The data movement is the same at every U.

### 5.4 What the chaining saved [I]

Compare an unchained offload of the same row, where every kernel group gets its operands written and its result read back:
- PWA ×5: A_j, ŝ_j, acc in (acc not needed for j = 0), acc out.
- RED, INTT and SCL: one polynomial in, one out each.

That is 4,352 words written and 2,048 read, against **1,280 + 256** in the chain. At the chain's measured 9.0 / 11.3 cycles per word, that is ~62 k cycles against **~14.4 k** per row.

For reference, the single-NTT benchmark pays 6.8 k of scatter/gather around one 2.1 k `T_exec` NTT (`profile-sweep-O2.md`). In the chain each forward NTT costs 3,445 / 3,330 / 4,350 cycles of `T_kernel` (U1/U2/U4, S_kernel/5) and no data movement beyond the input write.

## 6. Fourth stream and overlap (task 1)

**Can twiddle replication be reduced to free a bank? No [R].**
- Concurrency is decided per bank (R5: rows do not count).
- At U1 the twiddle stream is one bank. At U2/U4 it is U banks, one per CU, and in every FWD, INV and PWA iteration each CU's AGE reads its own twiddle bank.
- De-duplicating the tables would free rows, not banks.
- RED and SCL leave the twiddle stream idle. That is a free stream for 267 + 524 cycles of `T_exec` per row at U1 (R1). Too little to matter.

**What overlap could buy [I].**
- Overlap means writing A_{j+1}, or the next row's A, while kernels run. The CPU is both mover and controller, so the saving is bounded by the Mage busy time per row: R START→DONE = 6,650 / 4,028 / 2,854 (U1/U2/U4, II=2).
- That is ≤ 24 % / 15 % / 10 % of `T_total`, and less in practice: the CPU also issues the next kernel's configuration.

**What it would take.**
- A fourth stream must feed the multiplier's operand port in PWA, i.e. be a `MEM_IN` of the r1 rows. That means:
  - `n_pe_in_mem` 3 → 4;
  - a new `pea_in_mem_placement`;
  - `N_INPUTS_PE` 14 → 15, which shifts the generated `MAGE_PE_MUX_*` codes;
  - `n_streams` 4 with a new `n_age_per_stream_ds` entry.
- The templates support 4 streams (the `cfg_*x2_2x*_2x1_*` examples). No 4-stream NTT configuration has been generated or built in this repo.
- `dmem_decoder.sv`'s per-stream bank bounds (`stream_0_sel = bank_idx_raw >= 3'd0 && <= 3'd1`, ...) are generated from `n_age_per_stream_ds` in `dmem_decoder.sv.tpl:72-95`, so the literals in the generated file are not an obstacle [R].
- I did not build it. The bound above is small next to the A-write itself, which no stream layout removes while the CPU produces A.

## 7. What the CPU still does, and what it costs (U1, II=2, per output polynomial)

| CPU task | cycles | note |
|---|---:|---|
| write A_j before each PWA (5 × 256 words) | 11,539 | **42 %**: the largest single item; disappears only if A is produced next to the SpM (`keccak-spm-bridge`, with the sampler in the write path) |
| write s_j (1,280 words, amortised /6) | 1,915 | |
| read the result (256 words) | 2,883 | 8-load batch, 11.3 cycles/word |
| 209 control writes + 15 START/poll (+ 509 and 40 for S, /6) | 2,145 config + START/poll latency inside START→DONE (8,906 − 7,350 = 1,556) | ~7.3 cycles/write; `kernel_len > 1` cannot hold it (`kernel-len.md`) |
| idle-poll while the CGRA computes | 7,350 | the overlap opportunity of section 6 |

## 8. Unresolved issues and limitations

- **One input vector**: s uniform in [−4, 4], A uniform in [0, q), seed 20261103. Simulation is deterministic; the traced runs equal the untraced ones.
- **II=1 `T_exec` was not traced.** Its START→DONE is measured. The existing `ntt{U}u` tests were **not** changed to II=1; their comment "II = 1 cycle per butterfly" is inaccurate [R].
- **The ~9.0 vs 7.1 cycles/word** difference for writes (const source arrays vs a warm array) is not explained at signal level.
- **Fourth stream / overlap: not built** (section 6).
- **`ACC` / `is_acc_store`: not exercised.** The `init_acc_done` hazard is from reading the RTL only.
- **Scope is A·s for one polynomial.** No ExpandA, no rejection sampling, no s2 addition.
- **Not done**: a 64-bit or hand-optimised software baseline; area, timing.

## 9. Files

- `verif/tests/custom/mage_tests/chain/`:
  - `make_chain.py`: host golden model, kernel/register generator, C emitter;
  - `parse_chain.py`: report from the commit trace;
  - `report_words.py`: shared trace reader;
  - `summarize.py`: the tables above.
- `verif/tests/custom/mage_tests/chain{1,2,4}u{,_dbg,_ii1,_ii1_dbg}/*.c`: generated tests. `_dbg` checks all 20 checkpoints; `_ii1` uses `reg_II = 0` for FWD/PWA/RED/SCL.
- `verif/tests/custom/mage_tests/spm_copy/`: `make_spm_copy.py`, generated `spm_copy.c`, `parse_spm_copy.py`.
- `reports/chain-pipeline-data/`: parsed JSON of every run, the VCD `T_exec` JSON, the first 3 lines of every `make magesim`, `termination.txt`, `tables.md`.

### Reproduce

```bash
source scripts/env-ubuntu.sh; export MAGE_CHECK_STRICT=1
python3 verif/tests/custom/mage_tests/chain/make_chain.py
# per U in 1 2 4: mage-detach; make mage-gen MAGE_CFG_HJSON=config/dae/cfg_ntt_${U}u_3stream.hjson;
#                 Flist.mage sed; mage-attach; rm -rf work-ver   (CLAUDE.md)
cd verif/sim
for t in chain${U}u_dbg chain${U}u chain${U}u_ii1_dbg chain${U}u_ii1; do
  make magesim TAR=$t/$t.c MAGESIM_OPT=-O2 MAGESIM_ISS_TIMEOUT=1800
  python3 ../tests/custom/mage_tests/chain/parse_chain.py \
    --log out_<date>/veri-testharness_sim/$t.cv32a60x.log --elf out_<date>/directed_tests/$t.o
done
# T_exec: rm -rf ../../work-ver; export TRACE_FAST=1; mkfifo verilator.vcd;
#   python3 ../../scripts/profile_sweep/parse_vcd.py verilator.vcd --json out.json & make magesim TAR=chain${U}u/chain${U}u.c ...
```

State at the end: **U1 attached** (`cfg_ntt_1u_3stream.hjson`, `--status` MATCH), untraced `work-ver`. `chain1u` was rerun on it and its report is identical to the first run. The submodule is unchanged apart from the usual `Flist.mage` path rewrite; the external-stall patch was not applied.
