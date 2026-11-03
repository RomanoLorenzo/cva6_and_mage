# Keccak core as a second master on the Mage SpM: design (Phase 1, design only)

Branch `keccak_study`, 2026-11-03. This covers PLAN.md Phase 1, the `keccak-spm-bridge` design phase only.

**Nothing in the shared build was touched.** No `mage-gen`, no attach/detach, no `magesim`, no `work-ver`, and no edits under `ips/Mage-and-Rogue` or to the SoC. The RTL lives in `reports/keccak-bridge-rtl/`. It was linted and simulated standalone, in a private build directory under the session scratchpad.

Tags: **[M]** measured (standalone testbench in this report, or from the cited report); **[R]** read from RTL; **[I]** inferred; **[E]** estimate, not measured.

## 0. Summary

1. **The core is a bare Keccak-f[1600] permutation.**
   - Its latency is 26 cycles from command to result [M]. It does no padding, absorb framing or squeeze [R].
   - The `loosely_cva6` AXI wrapper does not work from this SoC's 32-bit CVA6. Its 64-bit `DATA` registers reject 32-bit writes. Its base address `0x5000_0000` is also `MageCtrlBase` [R].
   - The bridge therefore instantiates `keccak_f` directly, unmodified.
2. **The bridge is authored and passes a standalone testbench** against `hashlib` SHAKE128/256 [M]:
   - normal operation, gnt stalls, concurrent CPU traffic, the EXEC interlock and an out-of-range destination;
   - a 3-block SHAKE128 squeeze (126 words) to the SpM takes **160 cycles**.
   - This is a model of the port, not Mage. No SoC number exists yet.
3. **Arbitration.**
   - Safe concurrent use during EXEC **requires the external-stall patch** (`reports/bank-conflict-data/ext-stall-fix.patch`) or an equivalent.
   - Without it, the design is safe only under the written contract. Either the bridge runs only while Mage is not in EXEC (rule R7), or it writes only a stream that no active AGE addresses (R1). With today's 3-stream NTT configs that means IDLE/DONE only (R6).
4. **The finding that matters most.** With rejection sampling kept on the CPU, as the brief requires, **the bridge as scoped is expected to save about nothing** end to end, compared with the same core used as a plain CPU-driven peripheral [E, §6]:
   - the CPU must still read every squeezed word back out of the SpM to sample it, at ~16 cycles per word;
   - it must still write all 256 coefficients in, at ~10.5 cycles per word.

   The real gain, about 10x per polynomial [E], appears only if the sampler sits in the bridge's write path. That is outside the brief's boundary. §7 gives the argument for why §1.3 of the study does not forbid it. **It was not built.** It is a decision for the project owner.

## 1. The core (task 2)

Sources: `edge-group-polito/keccak`.
- `origin/loosely-standalone` @ `43a411b`: `src/rtl`, `soc/`.
- `origin/loosely_cva6` @ `aad8291`: `cva6/keccak_ip`.

Both were extracted with `git archive`. The checkout at `~/home/RIGOLETTO/keccak` (on `main`) was not modified. Note that the brief's `~/RIGOLETTO` is `~/home/RIGOLETTO` on this machine.

| property | value |
|---|---|
| Top | `keccak_f(clk, rst_n, start_i, Din[1599:0], Dout[1599:0], status_d, keccak_intr)` [R] |
| Function | **Keccak-f[1600](Din) only.** On `start_i`, `keccak_dp` clears its state register and XORs `Din` in during the first round cycle (`keccak_dp.sv`, `reg_data <= '0` and `round_in = reg_data ^ (Din & permutation_computed)`). The core keeps no sponge state; the caller holds it [R] |
| Datapath | One full round per cycle (theta, rho, pi, chi, iota combinational, 1600-bit register), 24 rounds [R] |
| Latency | **26 cycles** from the command being sampled to the result latched and the irq raised [M, T0]. `status_d` is a 1-cycle pulse. `Dout` stays valid until the next start [R] |
| Start condition | `keccak_cu` accepts `start_i` only in `wait_start` with `ready_dp_i`. A start in the cycle of `status_d` is ignored [R] |
| Din timing | `Din` must be stable in the start cycle and the next one (sampled in round 0). The bridge never changes it then [R] |
| Lane layout | `Din[320*y + 64*x + i]` = lane (x,y), i.e. lane `x+5y` at bits `[64(x+5y)+63 : 64(x+5y)]`. **32-bit word w = state bits `[32w+31:32w]`.** This is the 50 x uint32 view of `sw/main.c`, and also the little-endian byte order of the FIPS 202 state. Squeeze byte `4w+j` is byte j of word w [R; M via T0b and hashlib] |
| Padding / absorb / squeeze | **None** [R]. `soc/rtl_soc/rtl/keccak.sv` on `loosely-standalone` is described in its README as "full SHA-3 with padding". It has no padding logic and a fixed 1024-bit rate, so it is not SHAKE128 (1344-bit) or SHAKE256 (1088-bit) [R] |
| `loosely_cva6` wrapper | `keccak_axi_top`: `axi_to_reg` feeding a reggen block with **25 x 64-bit** `DATA` registers plus `CSREG`. `wr_err = reg_we & (PERMIT & ~reg_be)` and `data_*_we = ... & !reg_error`, so **a 32-bit store from cv32a60x is an error and does not write** [R]. The overlay targets rv64 (`uint64_t volatile*` in `keccak_axi.c`) and uses base `0x5000_0000` = `MageCtrlBase` here |
| `loosely-standalone` SoC wrapper | `soc/rtl_soc/wrapper/keccak_top.sv`: 50 x 32-bit registers and `reg_iface`, X-HEEP style. It has the right word layout, but `start_i` is the level of `ctrl.q`. It was not reused |
| Existing testbench | In `tb/keccak_tb.sv`, tests 1-2 have goldens "Updated with the 'Got' value from your hardware log" (self-referential). Only test 0 (all-zero, lane 0 = `F1258F7940E1DDE7`) is independent. This report uses `hashlib` instead |

**What software has to do around the core:**
- pad (SHAKE domain byte `0x1F`, final `0x80`);
- XOR each rate block into the state and permute;
- for squeeze, read the rate part, permute, repeat;
- then sample.

The bridge moves "XOR a block in" and "permute and write the rate part out N times" into hardware. Padding stays in software. It is a constant-time byte operation on a 34-byte seed.

## 2. Interfaces (task 3)

```
                               mage_axi_wrapper (or a copy of it, see section 8)
  CVA6 --AXI--> axi_to_obi --OBI m0--+
                                     +--> obi_spm_arb --OBI--> mage_wrapper.slave_req_i
  keccak_spm_bridge  ---OBI m1-------+        ^ block_i[1]        (ext_dmem_* -> dmem_decoder)
     ^ cfg (OBI slave)                        |
  CVA6 --AXI--> axi_to_obi (new SoC slave)    EXEC interlock (optional, section 4)
```

### 2.1 `keccak_spm_bridge` (`reports/keccak-bridge-rtl/rtl/keccak_spm_bridge.sv`)

The control slave is OBI-style: `gnt = 1`, `rvalid` one cycle later, 32-bit, 10-bit byte address. Every `req` cycle is one access, so it must sit behind an `axi_to_obi`, as the Mage data port does. **Do not put it behind a `reg_iface` bridge that holds `valid` for several cycles.** A repeated `XSTATE` write XORs twice and cancels.

| offset | name | access | meaning |
|---|---|---|---|
| `0x000-0x0C4` | `STATE[0..49]` | RW | 32-bit state words (layout in section 1) |
| `0x100-0x1C4` | `XSTATE[0..49]` | W (R = STATE) | `STATE[w] ^= wdata`: absorb without read-modify-write |
| `0x200` | `CTRL` | W | bit0 `CLEAR`, bit1 `PERMUTE` (once, no output), bit2 `SQUEEZE` |
| `0x204` | `STATUS` | R | bit0 `BUSY`, bit1 `DONE`, bit2 `ERR` (bad DST/SQCFG, nothing issued), bit3 `WERR` (write while busy, ignored) |
| `0x208` | `DST` | RW | SpM byte address, CPU view (`0xF...`) |
| `0x20C` | `SQCFG` | RW | `[5:0]` `RATE_WORDS` (42 = SHAKE128, 34 = SHAKE256), `[23:8]` `N_BLOCKS` |
| `0x210` | `CYCLES` | R | `BUSY` cycles of the last command (for measurement) |
| `0x214` | `WORDS` | R | SpM writes acknowledged in the last command |

`SQUEEZE` does `N_BLOCKS` x {permute; write `STATE[0..RATE_WORDS-1]` to `DST + 4k`}. The next permutation runs while the writer drains the previous block, because `Din` is sampled only in round 0 and `Dout` holds until the next start. A SHAKE128 squeeze is therefore bound by the 32-bit port (42 cycles/block), not by the core (26) [R, M]. After `SQUEEZE` the state is the one after the last permutation, so a second `SQUEEZE` continues the stream (tested in T3) [M].

The SpM master is OBI with `we = 1`, `be = F`, one word per granted cycle. Each request is held until `gnt` (OBI rule). Every `rvalid` is counted and the block ends when all are back.

The parameters `N_BANKS` (= `n_age_tot`) and `BANK_WORDS` (= `num_words`) feed a range check. A `SQUEEZE` whose range leaves `[0xF000_0000, 0xF000_0000 + N_BANKS*BANK_WORDS*4)` sets `ERR` and issues nothing. An unmapped bank would hang the port permanently (bank-conflict R8).

### 2.2 `obi_spm_arb` (`reports/keccak-bridge-rtl/rtl/obi_spm_arb.sv`)

- **2:1, combinational request path.** A lone requester sees the subordinate directly, so the CPU path gets no added latency when the bridge is idle [R].
- **Round-robin on ties.** The pointer moves only on a granted transfer.
- **`gnt` is forwarded to the selected manager only.** The selection does not depend on `gnt`, so the stall patch's combinational `gnt` creates no loop [R].
- **Responses are routed by an owner FIFO**, one entry per `req & gnt`. Depth 4; Mage needs 2: `rvalid` comes one cycle after every granted read or write (`dmem_decoder.sv.tpl`, `ext_dmem_valid_o <= |ext_dmem_req`) [R].
  - An `rvalid` with an empty FIFO is dropped and reported on `spurious_rvalid_o`.
  - This is the hook for the double-`rvalid` hazard in bank-conflict section 1. Phase 3 must check it stays 0 on real `axi_to_obi` traffic.
- **`block_i[m]`** masks manager m. This is the EXEC interlock hook.

## 3. Address and bank mapping (task 4), with the corrected bank index

The study's `addr[18:14]` is wrong. From `dmem_decoder.sv.tpl` (`bank_lsb = word_bits = 10` on `addr[..:2]`), as bank-conflict section 1 already notes:

| config | `n_age_per_stream_ds` | `n_age_tot` | bank field | mapped window | stream windows (raw bank, CPU view) |
|---|---|---|---|---|---|
| U1 | [2, 2, 1] | 5 | `addr[14:12]` | `0xF000_0000-0xF000_4FFF` | S0 `0x0000-0x1FFF`, S1 `0x2000-0x3FFF`, S2 `0x4000-0x4FFF` |
| U2 | [4, 4, 2] | 10 | `addr[15:12]` | `0xF000_0000-0xF000_9FFF` | S0 `0x0000-0x3FFF`, S1 `0x4000-0x7FFF`, S2 `0x8000-0x9FFF` |
| U4 | [8, 8, 4] | 20 | `addr[16:12]` | `0xF000_0000-0xF001_3FFF` | S0 `0x0000-0x7FFF`, S1 `0x8000-0xFFFF`, S2 `0x1_0000-0x1_3FFF` |

The word index is `addr[11:2]`. Anything above the bank field, up to `addr[27]`, is not decoded and aliases [I, bank-conflict section 1]. Anything between `n_age_tot` and the next power of two hangs (R8). The bridge's range check rejects both.

The bridge issues **CPU-view addresses**. They go through the same `REG_BLOCK_SIZE` / `REG_STREAM_XOR_MODE` remap as CPU accesses. Consequences:

- **Consistency is automatic.** A CPU that reads `DST + 4k` under the same register setting gets squeeze word k, whatever the remap. The remap is a bijection that writer and reader share [R].
- **Disjointness is not.** Under `REG_BLOCK_SIZE[1:0] != 0`, the 126 consecutive words of a SHAKE128 squeeze spread over **every** bank of the stream they fall in, and with XOR the bank assignment flips with row parity (R3; measured 4 + 4 words split for 8 "contiguous" words).
  - The bridge's footprint must therefore be reasoned about **per stream** (R1), never as a C address range.
  - Within a stream, bank granularity is possible only with `REG_BLOCK_SIZE[1:0] = 0` (R2). That register changes the map for every external access, including the CPU's, so it cannot be flipped under a running loader.
- **Rule for the bridge:** `[DST, DST + 4*RATE_WORDS*N_BLOCKS)` must lie inside **one stream window** from the table above, and that stream must satisfy the arbitration requirement of section 4. The hardware enforces only "inside the mapped window". Stream containment is a software rule, because the bridge has no stream map. It could be added as parameters if Phase 3 wants it.

## 4. Arbitration requirements

This is what the design needs from Mage, stated as the brief asked.

### 4.1 Variant A: with the external-stall patch (recommended for any overlap)

**Requires** the patch in `reports/bank-conflict-data/ext-stall-fix.patch`, or an equivalent. In EXEC, `gnt = 0` and the request is not forwarded when the decoded bank is requested by the AGU in that cycle. `mage_wrapper` must connect `slave_resp_o.gnt` to it.

With it:
- the bridge may write any mapped stream at any time, and the AGU never loses an access (measured for the CPU as master: 0 wrong outputs, `T_exec` unchanged, bank-conflict section 5);
- `obi_spm_arb` forwards the stall to whichever manager is selected;
- the bridge holds its request (it is OBI-compliant: T2 ran with 50 % random `gnt` stalls, 0 errors [M, model]).

Still required with A:
- **R9 (data, not banks):** never write a buffer the running kernel reads. Double-buffer and swap across a `DONE`.
- **Starvation is bounded but real.** If the kernel drives the target bank every cycle, the bridge waits until DONE (patch caveat i). A squeeze aimed at a stream the kernel uses heavily can therefore take as long as the kernel.
- **Timing.** `gnt` becomes combinational from the AGE flops through the decoder, through `obi_spm_arb`, into the bridge's `wr_idx`/`addr` flops (patch caveat iv plus one mux level). No synthesis was run.

### 4.2 Variant B: without the patch (operating under the written contract)

The pristine RTL ties `gnt = 1` and lets the external master win silently. The bridge's own correctness is not at risk; the AGU's is. Two safe modes, both available with the RTL as authored:

- **B1. IDLE-only (works with today's configs).** The bridge never has a request outstanding while Mage is in EXEC (R7).
  - *Software discipline* (no extra RTL): issue `SQUEEZE` only after seeing Mage `DONE`, with the `done == 0`-after-START caveat of R7, and do not START Mage until the bridge's `STATUS.DONE`. This serialises Keccak and the kernel.
  - The cost is small, because the squeeze is short: 160 cycles for a SHAKE128 3-block squeeze [M, model]. A single U1 NTT stage is 268 cycles of EXEC.
  - *Hardware interlock* (optional): drive `obi_spm_arb.block_i[1] = (mage state == EXEC)`. The arbiter holds the bridge while blocked (T4: 0 words written during a 300-cycle block, correct output after release [M, model]).
  - The interlock needs the FSM state brought out of `mage_wrapper`, which is generated from `mage_wrapper.sv.tpl` in the submodule. That is a template change, i.e. the same kind of decision as the stall patch. Software discipline needs none.
- **B2. Disjoint stream (R1).** The bridge may run during EXEC if `DST` lies in a stream that **no valid AGE of the running configuration** maps to.
  - With `cfg_ntt_{1,2,4}u_3stream`, no such stream exists (R6), so B2 is not available today.
  - It becomes available with the 4th stream that Phase 2 (`mage-chain-pipeline`) needs anyway.
  - At U1 it is also available with the const-twiddle kernel variant of `bank_conflict.c` (AGE 4 off, stream 2 = bank 4 = `0xF000_4000-0xF000_4FFF` unused). That gives a no-patch concurrent test (section 9).
  - The bridge cannot check B2 itself, because it does not know which AGEs are valid. B2 is configuration discipline, exactly as bank-conflict section 5 warned. "A free-running master cannot know the AGU schedule."

**Recommendation.**
- Ship with B1 software discipline as the default. It is correct with today's RTL and costs at most the squeeze time.
- Use A only if the project wants Keccak overlapping a kernel on a shared stream.
- B2 comes for free once Phase 2's 4th stream exists.
- Applying the patch is the project owner's decision. This design does not assume it.

## 5. Rejection-sampling placement

Per the brief, **rejection sampling stays on the CPU.** The bridge writes raw SHAKE output bytes, in order, to `DST`. The CPU then:

1. reads the squeezed words from the SpM (`lw` from `0xF...`);
2. samples (ML-KEM: 12-bit candidates `< 3329` from 3-byte groups; ML-DSA: 23-bit `< q` from 3 bytes);
3. writes the accepted coefficients to the NTT input buffer in the SpM.

Steps 1 and 3 are MMIO. Section 6 shows this is where the time goes.

## 6. What the bridge buys under that boundary [E]

The brief asks to measure this in Phase 3. Until then, here is an estimate from **measured unit costs**:
- at `-O2`, an SpM store costs ~10.5 cycles/word and an SpM load ~16 cycles/word, 12 of them on the critical path (`profile-sweep-O2.md` section 1). The brief's "~34 cycles per word" is the `-O0` figure;
- the bridge's 160 cycles for 3 x 42 words [M, standalone model].

One ML-KEM `ExpandA` polynomial needs 3 SHAKE128 blocks (504 bytes, 126 words) and produces 256 coefficients. The interval is "SHAKE input ready" to "256 coefficients in the SpM":

| path | absorb | Keccak | move squeeze to CPU | sample | coefficients into SpM | total, excluding sampling |
|---|---:|---:|---:|---:|---:|---:|
| P0 today: software SHAKE | - | **not measured** | - | `C_s` | 256 x 10.5 = ~2,700 | ~2,700 + SW Keccak |
| P1 core as plain CPU peripheral (bridge with no SpM writes) | ~10 writes = ~100 | 3 x (26 + poll ~15) = ~120 | 126 loads x ~16 = ~2,000 | `C_s` | ~2,700 | **~4,900** |
| P2 **bridge as scoped** (squeeze to SpM, CPU samples) | ~100 | 160 | 126 SpM loads x 16 = ~2,000 | `C_s` | ~2,700 | **~5,000** |
| P3 bridge with a sampler in its write path (**not built**, section 7) | ~100 | hidden | 0 | 0 (hardware) | ~260-320 bridge writes | **~450** |

Reading the table:

- **P2 vs P1: no gain [E].** The squeezed words still cross the MMIO path once (core into SpM, then SpM into CPU instead of core into CPU), and the 256 coefficient stores are untouched. The bridge removes the data movement of the *squeeze*. The data the NTT consumes is the *coefficients*, and those are produced by the CPU.
- **P2 vs P0:** whatever P0's software Keccak costs is saved. But P1 saves it too, without the bridge. The SoC has no Keccak core today, and P1 needs only the control slave of the same RTL, without the arbiter.
- **If sampling must stay on the CPU, the SpM is the wrong destination for raw squeeze bytes.**
  - The CPU reads them through the uncached ~16-cycle path.
  - A destination the CPU can cache (main memory, via an AXI master) would be cheaper to sample from [I]. On cv32a60x this needs cache maintenance, because the D-cache is not coherent with a DMA master [I, not checked].
  - Or skip the bridge and use P1.
- **The 2,700-cycle coefficient store is the floor for any CPU-sampling design.** Only P3 removes it.

`C_s` (CPU sampling compute, ~316 candidates per polynomial) is unknown and common to P0-P2.

## 7. The argument about the boundary (written down, not built)

The brief: *"If you believe you have found a way around that, write the argument down and stop rather than building it."*

**Claim.** Study section 1.3 shows that rejection sampling cannot be expressed **on the AGU/PEA**: AGE addresses are affine in 4 loop variables and independent of the data, and there is no predication or conditional store. That argument is correct and is not contested here.

It does **not** apply to the bridge.
- The SpM external port takes an arbitrary address per transfer, generated by whatever master drives it (`dmem_decoder.sv.tpl`). The CPU uses exactly this freedom today.
- A sampler in the bridge's write path needs four things:
  - a 24-bit shift register over the squeeze words;
  - two 12-bit comparators (`< 3329`), or one 23-bit comparator for ML-DSA;
  - a write pointer that advances only on acceptance;
  - a coefficient counter that stops at 256.
- That is a data-dependent *output rate* on a master that is allowed one.
- It writes coefficient i to the same CPU-view address the CPU scatter writes it to. The layout and XOR map are therefore identical by construction (section 3).
- The CGRA never sees anything but finished coefficients.

**Why it matters:** P3 is about **10x** P2 per polynomial [E, section 6], and it frees the CPU. It is the only variant that removes the 2,700-cycle coefficient store.

**What it would cost (not done):**
- per-scheme logic: ML-KEM `SampleNTT`, ML-DSA `RejNTTPoly`, and possibly CBD / `ExpandMask`. CBD is deterministic, not rejection; it is still sampling and still out of scope;
- a FIFO for the 3-byte groups that straddle 32-bit words;
- `SampleInBall` is a different algorithm (it swaps elements) and would stay on the CPU.

**Status:** not built, not prototyped. The RTL in this report writes raw bytes only. This needs an explicit decision from the project owner before anyone builds it.

## 8. Build-phase steps for later (Phase 3, under the build lock)

1. **Decisions needed first:**
   - (a) apply the stall patch or not (section 4);
   - (b) P2 as scoped, P1 (no SpM writes), or the P3 boundary change (section 7). The answer to (b) decides whether steps 3-4 are needed at all.
2. **Vendor the RTL outside the submodule.** For example `corev_apu/keccak_bridge/`:
   - `keccak_f` + `src/rtl` from `loosely-standalone@43a411b`, unmodified;
   - `obi_spm_arb.sv`, `keccak_spm_bridge.sv`.
   - `mage-gen` does not touch these. Record the core's commit.
3. **Do not edit the submodule for the arbiter.**
   - `mage_axi_wrapper.sv` is hand-written: it is not in `mage-gen`'s output list (`ips/Mage-and-Rogue/Makefile`, target `mage-gen`) [R].
   - Add a **new** wrapper outside the submodule, e.g. `mage_axi_keccak_wrapper.sv`. It instantiates the generated `mage_wrapper`, the existing `axi_to_obi`/`axi_to_reg_v2` bridges, `obi_spm_arb` (CPU as m0, bridge as m1) and `keccak_spm_bridge`. It adds a second AXI slave port for the bridge's control registers (through `axi_to_obi`, 64-bit AXI to 32-bit OBI, as for Mage data).
   - Set `N_BANKS = n_age_tot` and `BANK_WORDS = num_words` from the attached config.
   - The EXEC interlock (section 4.2) would need a `state_o` port on `mage_wrapper.sv.tpl`. That is a submodule template change; skip it unless approved, and use software discipline.
4. **SoC hookup must go through `util/mage_soc_manager.py`, not hand edits.**
   - `mage-detach` restores `ariane_testharness.sv`, `ariane_soc_pkg.sv`, `ariane_peripherals.sv` and `Flist.cva6` from `.mage_soc_backup/` (`restore_backup()`), and CLAUDE.md requires a detach before every regeneration. Hand edits are therefore lost on the next regen [R].
   - Add an opt-in flag to the manager (e.g. `--keccak-bridge`) that emits its own sentinel blocks:
     - slave enum `KeccakCtrl = 12`;
     - `NB_PERIPHERALS`;
     - `KeccakCtrlBase = 0x6000_0000`, length `0x1000`. `0x6000_0000` is free; `0x5000_0000` is taken by `MageCtrl`;
     - an `ADDR_MAP` entry;
     - the wrapper swap in `MAGE_WRAPPER_INST`;
     - Flist entries;
     - optionally the bridge irq on the PLIC.
5. **Software:**
   - a driver header from the register map in section 2.1;
   - a test `verif/tests/custom/mage_tests/keccak_bridge/keccak_bridge.c`. Section 9 lists what it should check.
6. **Build:** `rm -rf work-ver`, `MAGE_CHECK_STRICT=1`, and read the first three lines of `make magesim` (CLAUDE.md).

## 9. Verification plan

**Done now (standalone, no Mage RTL) [M].** `reports/keccak-bridge-rtl/run_tb.sh` runs these checks, all passing:

| test | checks | result |
|---|---|---|
| lint | `verilator --lint-only -Wall` on both new modules; waiver scoped to the third-party core files only (`lint.vlt`) | 0 warnings |
| T0 | `PERMUTE` on the zero state vs the Python Keccak-f reference | 0/50 words wrong; 26 cycles command-to-irq |
| T0b | the `loosely_cva6/tests/keccak64/keccak_axi.c` vector, loaded through `STATE` | 0/50 |
| T1 | SHAKE128, 34-byte input, absorbed via `XSTATE`, `SQUEEZE` 3 x 42 vs `hashlib.shake_128` | 0/126; `CYCLES` = 160, `WORDS` = 126 |
| T2 | T1 with `gnt` low 50 % of cycles plus random CPU reads/writes on m0 | 0/126; CPU: 108 writes, 86 reads, 0 read errors; `CYCLES` = 424 |
| T3 | SHAKE256, `SQUEEZE` 2 x 34, then a second `SQUEEZE` 1 x 34 (continuation) vs `hashlib.shake_256` | 0/102 |
| T4 | `block_i[1]` held for 300 cycles after `SQUEEZE` | 0 words written while blocked; 0/126 wrong after release |
| T5 | `DST` range running past the last bank | `STATUS` = `ERR`\|`DONE`, 0 accesses issued |
| global | unmapped accesses reaching the SpM model; spurious `rvalid` | 0; 0 |

The Python Keccak-f reference itself is checked against `hashlib` SHAKE128/256 on random inputs, and against the published Keccak-f(0) lane, before any vector is written.

**Limits of what was done:**
- The SpM model is a timing model of the port read from the RTL. It has no AGU and a linear map.
- T2's random `gnt` exercises the protocol, not the patch's actual stall pattern.
- No SoC, no `axi_to_obi`, no CVA6.

**Phase 3 plan (needs the build):**

1. **Functional in the SoC.**
   - Bridge SHAKE128/256 output in the SpM, read back by the CPU, compared with the software `fips202.c` (already in `loosely_cva6/tests/ml-kem-512`) for the same seeds.
   - Run under both `REG_BLOCK_SIZE` settings, with the XOR map on and off, to confirm the "consistency is automatic" claim of section 3.
2. **CPU path unchanged.** Rerun the existing NTT tests (`ntt1u_raw` etc.) with the bridge present and idle: identical results and identical `T_total`. Check `spurious_rvalid_o` stays 0 (VCD) and look at the double-`rvalid` read hazard through the arbiter.
3. **Concurrency without the patch (B2) at U1.**
   - Use the `bank_conflict.c` const-twiddle kernel: AGE 4 off, stream 2 free.
   - Run `SQUEEZE` to `0xF000_4000` during EXEC. Both the NTT output and the squeeze must be bit-exact.
   - Repeat with `DST` in stream 0 or 1 and **expect corruption** without the patch. This is a negative control: it shows the contract is what keeps the B2 case clean.
4. **With the patch (if applied).** Repeat item 3 on a shared stream: both bit-exact, and the bridge's `CYCLES` grows.
5. **The number the brief asks for**, by `mcycle`, from "seed in a buffer" to "256 coefficients in the SpM at the NTT input layout", for P0, P1 and P2 (and P3 only if approved).
   - Report `C_s` separately.
   - Then the NTT's `T_total` with the scatter replaced by this path.

## 10. Open issues

- **The P0 baseline (software SHAKE on cv32a60x) is not measured anywhere in this repo.** Every speedup claim for the bridge depends on it, and on P1.
- The 26-cycle and 160-cycle figures come from the standalone model. The SoC adds `axi_to_obi` and arbitration. Bridge writes see no AXI latency (OBI direct), but the CPU's control writes do: ~10 MMIO writes per absorb [I].
- The double-`rvalid` on CPU reads (bank-conflict section 1) is unexplained. The arbiter accounts per granted transfer, which is correct if each `rvalid` corresponds to a granted request. Phase 3 must check it in the VCD.
- Area: one extra 1600-bit register (the bridge's state) beside the core's own 1600-bit register, plus the round logic. No synthesis was run.
- `gnt` timing path with the patch (section 4.1). No synthesis was run.
- The study's bank-index error (`addr[18:14]`) is also in the `keccak-spm-bridge` agent brief. This document uses the corrected field.
