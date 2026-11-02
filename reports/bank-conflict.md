# Bank conflicts between the external port and the AGU during EXEC

**VERDICT: Concurrent external access to the SpM during EXEC is NOT safe in general. On a same-cycle bank collision the AGU access is silently lost, both reads and writes. Measured: 128 to 256 of 256 NTT outputs wrong, with no stall, no error and no status. It is safe, and costs 0 cycles on both sides (measured), only when the external master touches no bank that any active AGE of the running kernel uses. Disjointness must be decided per stream, or per bank only with `REG_BLOCK_SIZE[1:0] = 0`, and never from C address ranges. With today's 3-stream NTT configs (U1/U2/U4) every bank is in use in every stage, so no bank is free for overlap. Phase 2 needs a stream that no AGE of the overlapped kernel addresses. A 5-line external-stall fix removes the corruption at 0 `T_exec` cost (measured, section 5). It is provided as a patch and has not been applied.**

Branch `keccak_study`, measured 2026-11-02, PLAN.md Phase 0 (gate for Phase 2).

The RTL is the U1 build: `cfg_ntt_1u_3stream.hjson`, `ips/Mage-and-Rogue` at `3c18685` (= gitlink). Verilator 5.008, cv32a60x.

The test is `verif/tests/custom/mage_tests/bank_conflict/bank_conflict.c`, built whole-file `-O2` (`MAGESIM_OPT=-O2`).

Every `make magesim` run used `MAGE_CHECK_STRICT=1` and printed `[INFO] Mage configuration match: cfg_ntt_1u_3stream.hjson` as its first line. No warning appeared.

Tags: **[M]** measured, **[R]** read from the RTL, **[I]** inferred.

## 1. What the hardware does (task 1)

File:line refer to the generated U1 files. The `.tpl` sources have the same logic.

| question | answer |
|---|---|
| Can `state_i` be EXEC while the CPU issues to the SpM window? | **Yes [R][M].** START is a posted write to `REG_STATUS`, and nothing blocks the CPU afterwards. `mage_wrapper.sv:139` ties `slave_resp_o.gnt = 1'b1`. A variant that would have refused SpM access in EXEC (gnt/rvalid low) is commented out at `mage_wrapper.sv:124-137`. The test issued 128-168 SpM accesses per mode while the FSM was in EXEC [M, VCD]. |
| EXEC branch (`dmem_decoder.sv:203-238`) | Per bank `i`, if the decoded external request `ext_dmem_req[i]` is set, the SRAM gets the external we/be/addr/wdata, and the AGU's we/addr/wdata for that bank in that cycle are discarded. `dmem_req_o = agu | ext`, so the SRAM sees one request. **AGU write**: not performed. **AGU read**: `agu_dmem_rdata_o[i] = dmem_rdata_i[i]` unconditionally, so the AGU receives the external read's word. If the external access was a write, it receives the SRAM's held output, `sram[r_addr_q]` from the previous read (`mage_tc_sram.sv:127`) [R]. |
| Other states (`dmem_decoder.sv:246-277`, `default`) | IDLE and DONE: the external master owns every bank, and `agu_dmem_rdata_o = '0`. DONE lasts one cycle (`fsm.sv:58-61`). No hazard outside EXEC [R]. |
| Does `ext_dmem_gnt_o` / `ext_dmem_valid_o` tell anyone anything? | **No [R].** Both are `<= \|ext_dmem_req` registered one cycle (`dmem_decoder.sv:184-185`): a function of the external request only. `ext_dmem_gnt_o` is **unconnected** (`mage_wrapper.sv:120`). `valid` is the OBI `rvalid`. The AGU side has no input at all from the external port. `age_bank_o` is a flop (`age.sv:230-239`) and there is no gnt/stall anywhere in `agu`/`age`. |
| Is anything shared besides the per-bank mux? | `addr_to_bank` and `active_banks` are computed from the external address alone, and the AGU path does not use them. The SRAMs are one single-port macro per bank. No shared arbiter, no shared stall [R]. |
| `REG_BLOCK_SIZE`, `REG_STREAM_XOR_MODE` | They feed **only** the decoder's external-address map (`mage_top.sv:25-26,109,128`). They do not change what the AGU does [R]. |

### Two additional hazards found

1. **External reads hold the bank for 2 cycles [M].** Over the whole run the raw OBI `req` was high for 12,580 cycles for 6,290 read transactions, and for 8,282 cycles for 8,282 writes (maximum run 2). So each read is two SRAM reads and two collision opportunities.
   It also means two `rvalid` pulses per read reach the AXI-to-OBI bridge. The data was still correct in every check, but whoever builds a second master on this port (`keccak-spm-bridge`) should look at it. Root cause not investigated.
2. **An address in the 1 MB window that decodes to no bank hangs the bus permanently [M].** At U1, `addr[14:12] = 5..7`, i.e. `0xF0005000-0xF0007FFF`. `ext_dmem_req = 0`, so `rvalid` never comes.
   `unmapped_bank.c` committed the store before the probe, then nothing more for 2,000,000 cycles (testbench limit, `tohost` never written). The trace is in `bank-conflict-data/unmapped_bank.*`.
   By the same logic [I], bits above the bank field are ignored: at U1, `addr[18:15]` is not decoded, so `0xF0008000` aliases `0xF0000000`. This alias was not tested.

Side note: the study puts the bank index at `addr[18:14]`. It is `addr[12 + bank_bits - 1 : 12]`, i.e. `[14:12]` at U1, `[15:12]` at U2 and `[16:12]` at U4 (`dmem_decoder.sv.tpl:48-52`, `bank_lsb = word_bits = 10` in `addr[..:2]`).

## 2. The directed test (task 2)

`bank_conflict.c` runs the verified U1 NTT of `ntt1u_raw.c`: same per-stage register values, copied into tables, and the same stage-independent configuration.

It runs the NTT ten times. Each time it reloads the input, re-poisons Pong and compares all 256 outputs bit-exactly with the C golden model.

Banks at U1: Ping = 0/1, Pong = 2/3, Zetas = 4. **Every stage uses all five** (Ping and Pong alternate as source and destination, and bank 4 is read in every stage).

In the hammer modes, the CPU loops from START until DONE: 8 SpM accesses, then one STATUS poll. All accesses go to a 64-word ring in **rows 960-1023** of one physical bank.
- The NTT never addresses those rows: it uses rows 0-127 of banks 0-3 and rows 0-255 of bank 4.
- Every hammer store writes the value the word must hold afterwards.

So the hammer never changes data the kernel uses. A mismatch can only come from the bank-level collision. The ring addresses come from `phys_to_cpu()`, a mirror of the decoder's XOR map, and the program validates that mirror against the hardware first (`map_err = 0`).

`C*` modes run a variant of the kernel in which:
- PE(1,0) and PE(1,1) take the twiddle from a PE constant (`Z = 25847`) instead of the Zeta stream;
- AGE 4 is disabled (`REG_CFG_MAGE_AGE(4) = 0`, bit 31 = valid).

It has its own C golden model (`ntt_ref(.., use_const = 1)`), and it passed (CBASE, 0 errors). The VCD confirms that the AGU **never requests bank 4** in these runs (0 of 2,144 EXEC cycles). This gives a genuinely bank-disjoint case with the same AGU traffic on banks 0-3.

### Results, unmodified RTL [M]

Program report (`bank-conflict-data/pristine_untraced.txt`). The traced run of the same ELF is identical in every field.

| mode | kernel | CPU traffic during EXEC | wrong outputs / 256 | CPU-side read errors | CPU stores lost |
|---|---|---|---:|---:|---:|
| BASE | NTT | none | **0** | - | - |
| RD_TW | NTT | loads, bank 4 (AGU reads Zetas) | **256** | 0 | - |
| WR_TW | NTT | stores, bank 4 | **128** | - | 0 |
| RD_SRC | NTT | loads, the bank the AGU reads in that stage (0 / 2) | **256** | 0 | - |
| WR_SRC | NTT | stores, the bank the AGU reads | **256** | - | 0 |
| WR_DST | NTT | stores, the bank the AGU writes (2 / 0) | **256** | - | 0 |
| CBASE | const-twiddle NTT, AGE 4 off | none | **0** | - | - |
| CDISJ_RD | const-twiddle NTT | loads, bank 4 (not used by the AGU) | **0** | 0 | - |
| CDISJ_WR | const-twiddle NTT | stores, bank 4 | **0** | - | 0 |
| BASE2 | NTT | none (after all the above) | **0** | - | - |

Collision counts from the VCD of the traced run (`vcd_collisions.py`; per mode, summed over 8 stages = 2,144 EXEC cycles) [M]:

| mode | external bank-cycles in EXEC | collisions (AGU and external, same bank, same cycle) | AGU writes lost | AGU reads corrupted |
|---|---:|---:|---:|---:|
| RD_TW | 162 | 77 | 0 | 77 |
| WR_TW | 126 | 48 | 0 | 48 |
| RD_SRC | 166 | 77 | 0 | 77 |
| WR_SRC | 123 | 54 | 0 | 54 |
| WR_DST | 122 | 62 | **62** | 0 |
| CDISJ_RD | 161 | **0** | 0 | 0 |
| CDISJ_WR | 125 | **0** | 0 | 0 |

The reading in the brief is **confirmed**:
- The external master always wins.
- The AGU loses with no indication anywhere: the FSM finished every stage in the normal 268 cycles, STATUS reported DONE, and the CPU side saw only correct data (0 read errors, 0 lost stores).
- **A single lost access corrupts the result**: in the NTT a wrong value propagates through the remaining stages, so 48 corrupted twiddle reads gave 128 wrong outputs.
- **Reads are as dangerous as writes**, and **the same bank in a different row is still a collision**: rows 960+ were never part of the computation.

The address-map trap (task 4) is also measured. Under the NTT's XOR map, the program wrote 8 contiguous CPU words inside what the linear map calls "bank 1" (`0xF0001000 + 4*[776..783]`). **4 landed in physical bank 0 and 4 in physical bank 1** [M].

## 3. Cost of concurrency that does not collide (task 3)

| quantity | without CPU traffic | with CPU traffic, disjoint bank | with CPU traffic, colliding | source |
|---|---|---|---|---|
| **`T_exec`** per stage (FSM in EXEC) | 268 | **268** | 268 | [M] VCD, all 80 episodes |
| AGU requests per bank, 8 stages | 1,024 | 1,024 (banks 0-3) | 1,024 | [M] VCD |
| CPU store-to-store interval in the hammer loop (steady state) | 12 cycles (IDLE) | 12 cycles (mode of the histogram, EXEC phase) | 12 | [M] commit trace `trace_hart_0.dasm` |
| CPU load-to-load interval | 18 cycles (IDLE) | 18 | 18 | [M] commit trace |

**Concurrent access to a disjoint bank costs the CGRA 0 cycles and the external master 0 cycles.**
- This is structural [R]: EXEC length is set by the HWLP counters, the AGU has no input from the external side, and every mux is per bank.
- It is also measured: `T_exec` was the same to the cycle with colliding traffic too. That is the same fact seen from the other side: the AGU never waits, which is exactly why it loses data.

What does grow is the **START->DONE window** (an mcycle sum over 8 stages): 2,658 for BASE vs 3,282-4,033 in the hammer modes [M].
- This is CPU time: the CPU notices DONE only between bursts of 8 accesses.
- It is a property of using the CPU as the mover, not a hardware cost.

A DMA or Keccak master on a disjoint stream would leave `T_kernel` untouched [I].

**For the chained pipeline:** double-buffering on banks that the running kernel does not use is free in hardware, so the plan works. The precondition is that such banks exist, and today they do not (section 4, rule R6).

## 4. The contract (task 4), unmodified RTL

Notation: `B_s` = number of banks of stream `s`; `b_s = log2(B_s)`; `k_s` = first bank of `s`; `bank_bits = ceil(log2(n_age_tot))`. Per config:

| config | `n_age_per_stream_ds` | bank field |
|---|---|---|
| U1 | [2, 2, 1] | `addr[14:12]` |
| U2 | [4, 4, 2] | `addr[15:12]` |
| U4 | [8, 8, 4] | `addr[16:12]` |

### Where a CPU/external address lands [R; mirror validated at U1 [M]]

Let `raw = addr[12+bank_bits-1:12]` and `w = addr[11:2]`. Stream membership: `s` such that `k_s <= raw < k_s + B_s`. **This step does not depend on any register.**

| `REG_BLOCK_SIZE[1:0]` | `REG_BLOCK_SIZE[2] && REG_STREAM_XOR_MODE[s]` | physical bank | row |
|---|---|---|---|
| `00` | ignored | `raw` | `w` |
| `!= 00`, stream with `B_s = 1` | ignored | `k_s` | `w` |
| `!= 00`, `B_s > 1` | 0 | `k_s + (o mod B_s)` | `o >> b_s` |
| `!= 00`, `B_s > 1` | 1 | `k_s + ((o mod B_s) XOR (parity(o >> b_s) << (b_s-1)))` | `o >> b_s` |

Notes on this table:
- `o` = word offset inside the stream window = `(raw - k_s)*1024 + w`.
- `REG_BLOCK_SIZE[1:0]` values 1, 2 and 3 behave **identically** in the decoder. The interleave width is always the stream's own bank count; the drivers' "log2(B)" value is only a convention.
- No `raw >= n_age_tot` maps to a bank: such an access hangs the bus.

### Rules

- **R1 (stream granularity, always valid).** During EXEC, an external master may access stream `s` only if no AGE that is valid in the running configuration maps to any bank of `s`. This holds under every `REG_BLOCK_SIZE` / `REG_STREAM_XOR_MODE` setting, because stream selection happens before any remapping.
- **R2 (bank granularity).** Disjointness *within* a stream is possible only if:
  - `REG_BLOCK_SIZE[1:0] = 0` while the concurrent access happens, so the CPU address encodes the physical bank; or
  - the master computes addresses with an exact mirror of the table above (as `phys_to_cpu()` in the test does).

  The register only affects the external map, so it can be changed between stages without touching the kernel. It does change where every other external access goes, and loaders that assume the XOR layout must not run while it is 0.
- **R3 (the trap).** Under `REG_BLOCK_SIZE[1:0] != 0`, any two consecutive words of a multi-bank stream are in **different banks**, and with XOR the row-to-bank assignment flips with parity.
  - "The first half of Ping" or "the bank-1 window" is **not** a bank set (measured: 4 + 4 words).
  - A double-buffer split defined by C address ranges *inside* one stream is unsafe in hardware even when it looks disjoint in C.
  - Split by stream, or by physical bank with R2.
- **R4.** Reads count. A read of an AGU bank corrupts the AGU's read (RD_TW, RD_SRC: 256/256 wrong).
- **R5.** Rows do not count. Banks are single-port: an unused row of a used bank is still a collision (every row used in section 2 was unused by the kernel).
- **R6.** With `cfg_ntt_{1,2,4}u_3stream`, every stage of the NTT uses all three streams: Ping and Pong as source and destination, plus the twiddle stream. That was measured at U1; at U2/U4 the same stream structure is inferred [I]. **No bank is free during EXEC.**
  Overlap in Phase 2 therefore needs either a 4th stream that no AGE of the overlapped kernel addresses, or a kernel that leaves one stream unused for its whole duration.
  The const-twiddle trick in this test shows that the second option is possible in principle, but it changes the mapping.
- **R7.** Between stages (FSM in IDLE) every bank is safe. Ordering is the master's responsibility: it must see `DONE` before touching the kernel's banks. The `STATUS.done` bit is sticky until the next EXEC entry (`peripheral_regs.sv:85-86`), so a poll right after START can still see the previous DONE. The test waits for `done == 0` after START for this reason.
- **R8.** Never issue to `raw >= n_age_tot` (permanent hang). Avoid the aliased upper address bits.
- **R9 (data, not banks).** Even with R1-R8 satisfied, a master that writes data the *running* kernel will read creates a data race at the semantic level. Double-buffer: write buffer N+1 on a disjoint stream while the kernel uses buffer N, and swap only across a DONE.

## 5. The fix (task 5)

The silent drop is confirmed, so the brief asks for a fix. Options, cheapest first:

| option | what it does | size | prevents corruption | cost |
|---|---|---|---|---|
| **A. External stall** | In EXEC, if the decoded external bank is requested by the AGU this cycle, drive OBI `gnt` low and do not forward the request. The bridge keeps it pending and retries. | 3 assigns in the decoder template, 2 lines in the wrapper template | **yes (measured)** | the external master waits; `T_exec` unchanged (measured) |
| B. Sticky error bit | Set a STATUS bit on `EXEC && \|(ext_req & agu_req)`; the driver checks it after DONE and reruns. | needs a register-map change (`mage_regs.hjson` → reggen) plus the same detection logic | no: detects only | a kernel rerun on every hit; driver changes |
| C. Full arbitration, AGU stalls | freeze every AGE, the HWLP and every PE pipeline on a conflict | large: the dataflow is statically scheduled and has no stall path today | yes | `T_exec` grows; large verification effort |

**Recommendation: A.** The AGU is the party that cannot wait, so it must get priority. The external master is an OBI/AXI master that already supports `gnt = 0`.
- A prevents the corruption, where B only reports it.
- B costs about as much RTL as A (it needs the same detection logic plus a register) and still loses the data.
- C is a redesign.

### A was implemented and measured, then reverted

The patch is `reports/bank-conflict-data/ext-stall-fix.patch`, against `hw/mage/dmem_decoder.sv.tpl` and `hw/mage_wrapper.sv.tpl`. The core:

```systemverilog
assign ext_conflict   = (state_i == EXEC) && (|(ext_dmem_req_dec & agu_dmem_req_i));
assign ext_dmem_req   = ext_conflict ? '0 : ext_dmem_req_dec;   // gates mux, rvalid, rdata
assign ext_dmem_gnt_o = ~ext_conflict;                         // was: registered, unconnected
// mage_wrapper: assign slave_resp_o.gnt = ext_dmem_gnt;          (was 1'b1)
```

It was regenerated with the full CLAUDE.md flow: detach, `mage-gen` U1, `Flist.mage` sed, attach (`--status` MATCH), `rm -rf work-ver`. The same test ELF source was then rerun on the traced model [M]:

| mode | wrong outputs, without fix | **with fix** | `T_exec`/stage with fix | external request cycles in EXEC | of which stalled |
|---|---:|---:|---:|---:|---:|
| BASE / CBASE / BASE2 | 0 | **0** | 268 | 0 | 0 |
| RD_TW | 256 | **0** | 268 | 280 | 134 |
| WR_TW | 128 | **0** | 268 | 131 | 6 |
| RD_SRC | 256 | **0** | 268 | 283 | 133 |
| WR_SRC | 256 | **0** | 268 | 135 | 12 |
| WR_DST | 256 | **0** | 268 | 146 | 21 |
| CDISJ_RD / CDISJ_WR | 0 | **0** | 268 | 162 / 125 | **0** / **0** |

- VCD: 0 collisions in all 80 episodes, and `T_exec` 268 in all of them.
- **Cost to the external side** (commit trace): stores unchanged (mode 12 cycles). Loads to a bank the AGU uses went from 18 to 20 cycles about a third of the time, because the AGU of this kernel uses each bank every other cycle. Disjoint traffic is never stalled.
- **Cost of not having the fix:** every colliding mode produced a wrong NTT (128-256/256), measured above.

Caveats on A:
- (i) If a kernel drives a bank every cycle, the external master starves until DONE. This is bounded and cannot deadlock (EXEC always ends) [I].
- (ii) A makes the bank access safe, not the data (R9 still applies).
- (iii) The fix assumes the AGU consumes a read in the cycle after requesting it and does not rely on the SRAM output holding. This held here: 146-150 external reads were granted on AGU banks in AGU-idle cycles and the output was bit-exact. It is not proven for every kernel.
- (iv) `gnt` becomes combinational from the AGE flops through the decoder into the AXI-to-OBI bridge. No synthesis or timing was run.
- (v) It does not fix the unmapped-bank hang. A one-line change (`valid <= ext_dmem_req_i` for an in-window address that decodes to no bank) would, but it was not implemented or tested.

**Why the fix is not applied.** It changes shared RTL in the `ips/Mage-and-Rogue` submodule. Applying it means a submodule commit and a gitlink bump, and it would change the RTL under the Phase 1/2 agents. That is a decision for the project owner, not the gate agent. Phase 2 can proceed under the contract of section 4 without it.
`keccak-spm-bridge` (Phase 3) should **not** proceed without A or an equivalent arbiter. A free-running master cannot know the AGU schedule, so R1 can only be met by configuration discipline.

The tree was restored: templates were checked out, U1 regenerated, and `dmem_decoder.sv`, `mage_wrapper.sv` and `Flist.mage` compared byte-identical to the pre-experiment copies. `work-ver` was deleted, and the untraced rerun reproduced the first run's report exactly.

## 6. Reproduce

```bash
cd $CVA6_DIR/verif/sim
export MAGE_CHECK_STRICT=1
make magesim TAR=bank_conflict/bank_conflict.c MAGESIM_OPT=-O2 MAGESIM_ISS_TIMEOUT=1800
T=../tests/custom/mage_tests/bank_conflict
python3 $T/parse_bank_conflict.py --log out_<date>/veri-testharness_sim/bank_conflict.cv32a60x.log \
        --elf out_<date>/directed_tests/bank_conflict.o
# Traced: rm -rf ../../work-ver; export TRACE_FAST=1; mkfifo verilator.vcd;
#         python3 $T/vcd_collisions.py verilator.vcd --json out.json & ; make magesim ... ; wait
# Unmapped-bank probe (expect a hang: FAILED after 2,000,013 cycles):
make magesim TAR=bank_conflict/unmapped_bank.c MAGESIM_OPT=-O2 MAGESIM_ISS_TIMEOUT=120
```

The program's exit code counts only the modes that must pass (BASE, CBASE, CDISJ_*, BASE2, map, load). So `SUCCESS` means the disjoint cases are clean, and the colliding modes' counts are read from the report.

Data in `reports/bank-conflict-data/`:
- `pristine_*` and `fix_*`: the program reports and the VCD collision JSON;
- `bank_conflict.elf`;
- `ext-stall-fix.patch`;
- the unmapped-bank trace tails.

Simulated length: 367,119 cycles unmodified, 364,895 with the fix (both `tohost = 0`, report complete with end magic, so not truncated).

## 7. Limitations

- One kernel (U1 NTT) and one configuration. U2/U4 statements come from the template and are marked [R]/[I]. The address mirror was validated only at U1.
- The CPU is the external master. Its access rate (one every 12-18 cycles) is far below a DMA's. A denser master gets more collisions without the fix and more stall cycles with it. The disjoint-case cost stays 0 by construction [R].
- The 2-cycle read request and the double `rvalid` were observed, not explained.
- Fix A was measured for function and `T_exec` only. No area, timing or formal check.
