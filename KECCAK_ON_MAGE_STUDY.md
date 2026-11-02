# Keccak / SHAKE on Mage — feasibility study

Branch: `keccak_study`. Date: 2026-10-28.

Goal stated: avoid the CPU round-trip through the scratchpad (SpM), run SHAKE inside
the accelerator, and chain **NTT → pointwise → accumulate → INTT** on one polynomial
without ever reading the coefficients back.

Short answer: **the chaining goal is reachable and most of the hardware for it already
exists in Mage. Putting Keccak inside the PEA is not the way to get there, and should
not be attempted.** The two are separable problems and only one of them is worth doing.

---

## 1. Why Keccak cannot run on the PEA as it stands

### 1.1 The PE has no bitwise operations at all

`hw/mage/packages/pea_pkg.sv:102` enumerates the complete PE opcode set:

```
NOP  MUL  SUB  LSH  LRSH  ARSH  MAX  MIN  ABS  ACC  ADD  FW_A  FW_B  MULH
```

Confirmed against the functional unit itself, `hw/mage/execute/pe/dae/fu/fu_dae_full_gemm.sv:129-206`,
which has exactly one adder, one multiplier and one barrel shifter and no logic path.

Keccak-f[1600] is **entirely** XOR, AND-NOT and rotate. There is no XOR, no AND, no OR,
no NOT and no rotate in the PE. Not a single step of θ, χ or ι maps onto the current
datapath. (Note: the `xor1u/2u/4u` tests in `verif/tests/custom/mage_tests/` are about
*XOR bank addressing* for the GMP scheme, not an ALU operation — see `xor1u.c:269`.)

### 1.2 Even with logic ops added, the shape is wrong

The datapath is 32-bit; Keccak lanes are 64-bit. Per round:

| step | 64-bit ops |
|---|---|
| θ (parities, D, inject) | 50 XOR + 5 ROT |
| ρ | 25 ROT |
| π | 0 (pure permutation — addressing only) |
| χ | 25 ANDN + 25 XOR |
| ι | 1 XOR |
| **total** | **~76 XOR, 25 ANDN, 30 ROT** |

XOR and ANDN split cleanly into two 32-bit halves. A 64-bit rotate does not: with no
funnel shifter it costs ~6 32-bit ops (4 shifts + 2 merges), and `LSH` here is built from
bit-reversal plus a right shift that *saturates to zero on overflow*
(`fu_dae_full_gemm.sv:100`), so it cannot even be abused as half a rotate without care.

That gives roughly **9,200 32-bit operations per permutation**. On the 8×4 array (U4,
32 PEs) at the measured `II_eff = 2` that is **~600 cycles** in the best case, ignoring
reconfiguration between round-steps.

The dedicated Keccak core you already have does one round per cycle: **24 cycles**.

So the ceiling for Keccak-in-the-PEA is about **25× slower than the core sitting in the
`loosely-standalone` branch of the keccak repo**, after a significant RTL effort. There
is no version of this trade that pays.

### 1.3 SHAKE ≠ Keccak-f[1600] — rejection sampling is not expressible

`keccak/sw/main.c` is only the bare permutation plus one test vector — no padding,
no absorb/squeeze, no sampler. What Kyber/Dilithium actually need from SHAKE is:

- **ExpandA** — squeeze, then **rejection-sample** coefficients < q;
- **CBD / ExpandS**, **SampleInBall** — same data-dependent pattern.

An AGE computes its address from up to 4 affine loop iteration variables
(`hw/mage/packages/agu_pkg.sv:23-25`, `N_IVS = 4`, `NBIT_LP_IV = 8`). The address
sequence is **independent of the data**. There is no predication, no conditional store
and no stream-compaction primitive anywhere in the AGU. Rejection sampling has a
data-dependent output rate; it is precisely the one thing a statically-scheduled
affine-addressing CGRA cannot do.

Adding that would mean a conditional-store AGE mode with a per-bank write pointer —
a much deeper change than adding XOR, and still leaving us with §1.2's 25× deficit.

---

## 2. What to do instead: Keccak core as a second master on the SpM

The scratchpad already has a general external port, and it is **already allowed to run
concurrently with the CGRA**. From `hw/mage/dmem_decoder.sv:286-300`:

```
/*  In the EXEC state:
      > The CGRA can read/write to banks
      > The external system can read/write to banks
    However:
      ! The CGRA and the external systems MUST interact with different sets of banks  */
EXEC: begin
  dmem_req_o = agu_dmem_req_i | ext_dmem_req;
  ...
```

The port (`ext_dmem_req/we/be/addr/wdata/rdata` + `gnt`/`valid`) is a plain
request-grant memory interface, **not** AXI-specific. Any master can drive it. The
externally visible window is `addr[31:28] == 4'hF`, bank in `addr[18:14]`, word in
`addr[11:2]` — 20 banks × 1024 words = **80 KB** at U4.

So the clean architecture is:

```
   CVA6 ──┐
          ├──► [arbiter] ──► ext_dmem port ──► SpM banks ──► AGU ──► PEA
 Keccak ──┘                                    (per-bank)
  core                                          ▲
   DMA  ──┘                                     └── CGRA reads/writes other banks
```

SHAKE output lands **directly in the scratchpad**, never touching the CPU. That is the
goal as stated, achieved without any change to the PEA.

### Two caveats to design around

1. **There is no arbitration on a bank collision — the AGU loses silently.** Look at the
   mux: `dmem_addr_o[i] = ext_dmem_req[i] ? addr_to_bank : agu_dmem_addr_i[i]`. External
   wins, and the AGU request is simply *dropped* — no stall, no backpressure, no error.
   Concurrent access is therefore safe **only** under strict bank disjointness. This has
   to be enforced by the stream partitioning, and it is the single biggest correctness
   risk in the whole plan. Worth a directed test before anything else.
2. The Keccak core on `loosely_cva6` is wrapped as a **64-bit AXI** peripheral; the SpM
   external port is a 32-bit req/gnt interface. A small adapter is needed. Modest work,
   but not zero.

---

## 3. The chained NTT → pointwise → accumulate → INTT

This is separable from Keccak, and it is where the measured 18,406 cycles of
scatter/gather go away. Three findings.

### 3.1 Capacity is not a problem — I was wrong to worry about it

SpM at U4 is 80 KB declared (stream 0: 8 banks/32 KB, stream 1: 8 banks/32 KB,
stream 2: 4 banks/16 KB). Current useful occupancy is ~8 KB. For one output polynomial
of **A·s** in ML-DSA-65 (k=6, l=5, 1 KB per polynomial):

| item | size |
|---|---|
| `s` in NTT domain (l = 5 polys, loaded once, reused for all k rows) | 5 KB |
| `A` row, double-buffered, one poly at a time | 2 KB |
| accumulator | 1 KB |
| twiddles (1 KB × U) | 4 KB |
| **total** | **~12 KB of 80 KB** |

Even the *entire* A matrix (30 KB) would fit. No enlargement needed. Note `main.tex`
already flags that `num_words = 1024` is oversized relative to the NTT's 2n = 512 words —
the right response is to **use** that space, not shrink it.

### 3.2 The per-stage AGE reconfiguration mechanism already exists in Mage

This is the important one, and it bears directly on the reconfiguration overhead that
makes 4 CU slower than 1 CU.

- `hw/mage/packages/agu_pkg.sv.tpl:87` — `localparam ACC_CFGMEM_SIZE = ${kernel_len};`
- `hw/mage/access/cfg_dispatcher.sv.tpl:38` — `cfg_word = cfgmem_content_i[cfgmem_addr_i];`
- `hw/mage/access/agu.sv.tpl:118-126` — a PKE counter already drives `cfgmem_addr`.
- `sw/mage.h.tpl:201,271` — `mage_set_pea_control_snt()` (per-PE static vs
  time-multiplexed) and `mage_set_pke(p, k, e, len_dfg)` are already in the driver,
  gated behind `kernel_len != 1`.

**Every NTT config sets `kernel_len : 1`** (`config/dae/cfg_ntt_{1,2,4}u_3stream.hjson`),
which collapses the config memory to a single entry — hence the generated
`cfg_dispatcher.sv:34` reads `cfgmem_content_i[0]` unconditionally.

Setting `kernel_len : 8` instantiates an 8-deep per-AGE configuration memory walked by
hardware. That is exactly the "reprogram the AGEs at the end of each stage" mechanism,
*already designed and templated*, at the cost of a config change and a regeneration
rather than new RTL. **This is the highest value-per-effort experiment in the repo right
now and it should be run before any Keccak work.**

### 3.3 A fourth stream is needed for the concurrent operand

Three streams (Ping / Pong / twiddles) are fully occupied by the NTT. Feeding the second
matmul operand concurrently needs either a 4th stream or a repartition of stream 2
(the twiddle banks are replicated per CU and are the obvious place to find room).
`n_streams` and `n_age_per_stream_ds` are both hjson parameters, so this is also a
config-level change.

---

## 4. Proposed order of work

| # | step | effort | expected gain |
|---|---|---|---|
| 1 | `kernel_len > 1` experiment — measure stage-dependent cfg with the hardware config memory enabled | config + regen | removes the term that makes U4 slower than U1 |
| 2 | Quantify the `ntt*_raw` vs `ntt*` gap properly | already built, just measure | ~14k cycles at U4, software only |
| 3 | Bank-disjointness test: external writes during EXEC, verify no AGU request is dropped | one directed test | de-risks everything below |
| 4 | 4th stream + chained NTT → pointwise → accumulate → INTT in SpM | config + spell | removes most of the 18,406 scatter/gather cycles |
| 5 | Keccak core on the `ext_dmem` port (AXI→mem shim + arbiter) | RTL integration | SHAKE output lands in SpM, no CPU round-trip |
| 6 | PE logic ops (XOR/ANDN) — **only** if profiling after 1-5 shows a non-Keccak bitwise bottleneck (decode, compress, CBD) | RTL | opcode space is free: 14 of 32 encodings used |

Steps 1-4 are where the measured cycles are. Step 5 gets the stated architectural goal.
Step 6 is the only part that touches the PEA, it is last, and it is **not** about Keccak.

---

## 5. One-line summary

Keccak belongs *next to* the scratchpad, not *inside* the PE array. The 25-cycle
dedicated core already exists; what is missing is the plumbing that lets it write the
SpM directly — and, separately, the `kernel_len > 1` mode that Mage already implements
and the NTT configs never switch on.
