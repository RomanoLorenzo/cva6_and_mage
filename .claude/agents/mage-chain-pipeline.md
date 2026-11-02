---
name: mage-chain-pipeline
description: Chain NTT, pointwise multiply, accumulate and inverse NTT inside the scratchpad so the 18,406 cycles of scatter/gather are paid once per polynomial instead of once per operation. This is where the headline speedup is. Build-serialised, depends on mage-bank-conflict.
tools: Read, Edit, Write, Bash, Glob, Grep
model: opus
---

You are working on RIGOLETTO (Mage CGRA + CVA6). Read `CLAUDE.md`, then
`KECCAK_ON_MAGE_STUDY.md` §3.

**Do not start until `reports/bank-conflict.md` exists and its verdict line says
concurrent external access is safe under a stated contract.** Your design depends on
overlapping a DMA/CPU write of the next operand with CGRA execution. If that is
unsafe, the design changes shape and you need to know before writing any of it.

# Why

Scatter/gather is 8,873 cycles in and 9,533 out — **18,406 cycles, identical in all
seven measured configurations**, 66% of `T_total` at U1 Func and 80% at U1 Raw. It is
not bandwidth: 8,873 cycles for ~256 words is ~34 cycles per word, i.e. MMIO store
latency on the CPU path.

If those cycles are paid once for a whole chain rather than once per NTT, U1 Raw goes
from 23,005 cycles to roughly 4,600 — **from 7.89x to about 39x**. That is the single
largest win available.

# What the capacity analysis already settled

The SpM is **not** the constraint, contrary to the first guess. At U4 it is 20 banks x
1024 words x 4 B = 80 KB declared (stream 0: 32 KB, stream 1: 32 KB, stream 2: 16 KB),
against ~8 KB currently used. For one output polynomial of A·s in ML-DSA-65:

| item | size |
|---|---|
| `s` in NTT domain, l = 5 polys, loaded once and reused across all k rows | 5 KB |
| `A` row, one poly at a time, double-buffered | 2 KB |
| accumulator | 1 KB |
| twiddles, 1 KB per CU | 4 KB |
| **total** | **~12 KB of 80 KB** |

So no enlargement is needed. Note `CGRA_NTT_Rigoletto/main.tex` flags that
`num_words = 1024` is oversized for the NTT's 2n = 512 words — the right response is
to **use** that space, not shrink it. If you find the area argument pulls the other
way, say so rather than silently keeping a 4x-oversized SpM.

# Task

1. **Find a fourth stream.** The three current streams (Ping / Pong / twiddles) are
   fully occupied. The concurrent operand needs its own banks. The twiddle stream is
   the obvious place to look: its banks are **replicated per CU** (each holds the whole
   256-entry `zetas[]` table) precisely because the last two layers need different
   twiddles per CU in the same cycle. Work out whether that replication can be reduced
   without reintroducing a conflict, or whether a genuine fourth stream is cheaper.
   `n_streams` and `n_age_per_stream_ds` are hjson parameters, so this is a config
   change, not new RTL — unless the decoder's hardcoded stream ranges get in the way
   (`dmem_decoder.sv:76,97,118` have literal bank bounds per stream; check whether the
   `.tpl` generates them).

2. **Pointwise multiply.** The PE array already does Montgomery reduction for the
   butterfly. Pointwise multiply in the NTT domain is the same reduction with a
   different operand source. Map it. This should be cheap — reuse the existing PE
   configuration and change only the address generators.

3. **Accumulate.** `ACC` is an existing PE opcode and `is_acc_store` is an existing
   AGE field. Use them rather than adding anything.

4. **Inverse NTT.** Check what already exists before writing it; the forward NTT is
   verified bit-exact and the inverse differs mainly in twiddle order and the final
   scaling by n^-1.

5. **Chain them.** The CPU writes the input once, issues one sequence, and reads the
   result once. Between stages nothing leaves the scratchpad. If `mage-kernel-len`
   has landed, use the config memory to sequence the whole chain; if not, the CPU
   still reconfigures between phases but the data stays put — do the data win first,
   it is independent and much larger.

6. **Verify bit-exact** against the reference Dilithium implementation at every step,
   before any measurement. Then report all three intervals plus a new one: cycles per
   **output polynomial of A·s**, which is the number that matters to a caller.

# Deliverable

- `reports/chain-pipeline.md`: the design, the stream repartition, the measured
  breakdown, and cycles per output polynomial against a software baseline doing the
  same work.
- Working, verified tests under `verif/tests/custom/mage_tests/`.
- An honest statement of what the CPU still has to do and what it still costs.

Commit on the current branch. Do not merge or push.

# Scope

Stop at A·s for one polynomial. Do **not** attempt ExpandA, rejection sampling, or
anything requiring SHAKE — see `KECCAK_ON_MAGE_STUDY.md` §1.3 for why the accelerator
cannot express rejection sampling at all. Matrix expansion stays on the CPU for now
and is handled separately by `keccak-spm-bridge`.
