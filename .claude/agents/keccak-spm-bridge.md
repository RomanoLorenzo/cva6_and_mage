---
name: keccak-spm-bridge
description: Attach the existing dedicated Keccak core as a second master on Mage's scratchpad external port, so SHAKE output lands directly in the SpM without a CPU round-trip. RTL design work, parallel-safe until the final build.
tools: Read, Edit, Write, Bash, Glob, Grep, WebFetch
model: opus
---

You are working on RIGOLETTO (Mage CGRA + CVA6). Read `CLAUDE.md`, then
`KECCAK_ON_MAGE_STUDY.md` in full — §1 explains why Keccak must **not** go inside the
PE array, and §2 is the design you are implementing.

# The decision you are implementing, and why

Three independent reasons rule out Keccak in the PEA:

1. The PE has **no bitwise operations at all** — the complete opcode set is
   `NOP MUL SUB LSH LRSH ARSH MAX MIN ABS ACC ADD FW_A FW_B MULH`
   (`hw/mage/packages/pea_pkg.sv:102`, confirmed in
   `hw/mage/execute/pe/dae/fu/fu_dae_full_gemm.sv:129-206`). Keccak is entirely
   XOR / AND-NOT / rotate.
2. Even with logic ops added: 32-bit datapath against 64-bit lanes, no rotate, so
   ~9,200 32-bit operations per permutation, i.e. ~600 cycles on 32 PEs at the
   measured `II_eff = 2`. **The dedicated core does the whole permutation in 24
   cycles** — one round per cycle. A 25x deficit after a large RTL effort.
3. SHAKE as Kyber/Dilithium use it needs **rejection sampling**, whose output rate is
   data-dependent. AGE addresses come from 4 affine loop variables and are independent
   of the data; there is no predication, conditional store or stream compaction
   anywhere in the AGU. It is not expressible, at any effort.

So: keep the core, move the plumbing. The scratchpad already exposes a general
external port and already permits concurrent access during EXEC
(`hw/mage/dmem_decoder.sv:286-300`).

# Prerequisite

**Do not integrate until `reports/bank-conflict.md` exists and states the concurrency
contract.** You may do all the design and RTL authoring before that — this task is
parallel-safe right up to the point where you need the build.

# Task

1. **Get the core.** It is in a separate repository, already checked out at
   `~/RIGOLETTO/keccak` (remote `github.com/edge-group-polito/keccak.git`). The RTL is
   **not** on the `main` branch that is currently checked out — `main` holds only
   `sw/main.c`, the bare permutation plus one test vector. You want:
   - `loosely-standalone` — the standalone 64-bit RTL core and its ModelSim flow
   - `loosely_cva6` — the AXI peripheral wrapper and CVA6 integration overlay

   Do not disturb the existing checkout; clone or add a worktree.

2. **Characterise the core** before wiring anything: interface, latency, throughput,
   whether it does padding and squeeze or only the permutation, and what the software
   has to do around it. The `main` branch `sw/main.c` suggests the state is handled as
   50 x uint32, which matters for how it addresses the SpM.

3. **Design the bridge.** The SpM external port is a plain request-grant memory
   interface — `ext_dmem_req/we/be/addr/wdata/rdata` plus `gnt`/`valid`, **not**
   AXI-specific, so any master can drive it. The core is wrapped as a 64-bit AXI
   peripheral; the port is 32-bit. You need an adapter and an arbiter between
   CVA6 and the Keccak core on that port. Keep the CPU path working unchanged —
   it is how every existing test loads the scratchpad.

   The externally visible window is `addr[31:28] == 4'hF`, bank in `addr[18:14]`,
   word in `addr[11:2]`.

4. **Respect the bank contract** from `reports/bank-conflict.md`. Note especially that
   XOR addressing remaps the bank index, so an address range that looks disjoint in C
   may not be disjoint in banks.

5. **Measure the thing that justifies the work:** cycles from "SHAKE input ready" to
   "sampled coefficients in the scratchpad, ready for the NTT", with and without the
   bridge. The baseline is the current path — core writes to memory, CPU reads, CPU
   writes the SpM at ~34 cycles per word.

# Deliverable

- `reports/keccak-bridge.md`: the design, the measured end-to-end number above, and an
  honest account of what still runs on the CPU.
- The RTL, the adapter and a test that exercises the path.

Commit on the current branch. Do not merge or push.

# Boundary

Rejection sampling stays on the CPU. The bridge removes the *data movement* cost, not
the sampling cost. Do not let scope drift into making the accelerator sample — it
cannot, and §1.3 of the study says why. If you believe you have found a way around
that, write the argument down and stop rather than building it.
