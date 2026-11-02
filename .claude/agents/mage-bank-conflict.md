---
name: mage-bank-conflict
description: Prove or disprove that an external master writing the scratchpad during EXEC silently drops AGU requests on a bank collision, and define the safe concurrency contract. This de-risks both the chained pipeline and the Keccak integration. Build-serialised, small RTL change possible.
tools: Read, Edit, Write, Bash, Glob, Grep
model: opus
---

You are working on RIGOLETTO (Mage CGRA + CVA6). Read `CLAUDE.md` first, then
`KECCAK_ON_MAGE_STUDY.md` §2 for context.

# The hazard

`hw/mage/dmem_decoder.sv:286-300` documents in a comment that during EXEC both the
CGRA and the external system may access the banks, "However: ! The CGRA and the
external systems MUST interact with different sets of banks".

The mux appears to enforce nothing:

```systemverilog
dmem_req_o      = agu_dmem_req_i | ext_dmem_req;
dmem_we_o[i]    = (ext_dmem_req[i] == 1'b1) ? ext_dmem_we[i]    : agu_dmem_we_i[i];
dmem_addr_o[i]  = (ext_dmem_req[i] == 1'b1) ? addr_to_bank      : agu_dmem_addr_i[i];
dmem_wdata_o[i] = (ext_dmem_req[i] == 1'b1) ? ext_dmem_wdata_i  : agu_dmem_wdata_i[i];
```

Read literally: on a collision the external master wins and the AGU request is
**dropped with no stall, no backpressure and no error**. If that is right, every
scheme that overlaps DMA/Keccak writes with CGRA execution is silently
data-corrupting unless bank disjointness is guaranteed by construction.

Everything downstream in `PLAN.md` — the chained pipeline, the Keccak integration —
assumes concurrent access is safe. **This agent is the gate. Do not let the others
proceed on an assumption.**

# Task

1. **Confirm the reading from the RTL**, including whether `state_i` can even be EXEC
   while the CPU issues to the SpM window, and what the other states do (the study
   only examined the EXEC branch). Check whether `ext_dmem_gnt_o`/`ext_dmem_valid_o`
   carry any information the AGU side could use.

2. **Write a directed test** that forces the collision: start a CGRA kernel with a
   known-good golden output, and have the CPU hammer a bank that the AGU is actively
   reading. Compare against the same kernel run with no concurrent access. Use a
   kernel whose output is already verified bit-exact (`ntt1u_raw`) so a mismatch is
   unambiguous.

3. **Quantify the non-colliding case too.** Even with disjoint banks, measure whether
   concurrent external access costs the CGRA anything — contention on a shared
   address decoder, on `active_banks`, or on the SRAM wrapper. This is the number the
   chained-pipeline design needs: if overlapping a DMA write with execution is free,
   the double-buffering plan works; if it costs 30%, it does not.

4. **Define the contract.** Write down precisely which bank sets may be touched
   concurrently, under which `reg_block_size_i` and `reg_stream_xor_mode_i` settings.
   Note that the XOR addressing mode remaps the bank index
   (`dmem_decoder.sv:76-84`) — so "disjoint in the address map" is **not** the same as
   "disjoint in banks", and a scheme that looks safe in C may collide in hardware.
   This subtlety is the most likely place for a real bug.

5. **If and only if** the silent drop is confirmed, propose the minimal fix. Options
   to evaluate, cheapest first: a stall on the external side (assert gnt low when the
   AGU wants that bank); a sticky error/status bit the driver can poll; full
   arbitration. Recommend one with a reason. Implement it only if it is genuinely
   small and you have measured the cost of not having it.

# Deliverable

- `reports/bank-conflict.md`: what the hardware actually does, the test that shows it,
  the measured cost of safe concurrency, and the written contract from step 4.
- The directed test committed under `verif/tests/custom/mage_tests/`.
- A clear verdict line at the top: **is concurrent external access safe, and under
  what conditions.** Downstream work reads only that line.

Commit on the current branch. Do not merge or push.
