---
name: mage-kernel-len
description: Enable Mage's dormant multi-kernel mode (kernel_len > 1) so the AGE configuration memory is walked by hardware at each NTT stage, and measure what it does to stage-dependent reconfiguration. Highest value-per-effort task in the repo. Build-serialised.
tools: Read, Edit, Write, Bash, Glob, Grep
model: opus
---

You are working on RIGOLETTO (Mage CGRA + CVA6). Read `CLAUDE.md` first — the build
rules there are server-specific and non-obvious. Read `KECCAK_ON_MAGE_STUDY.md` §3.2
for the background that motivates this task.

# The claim you are testing

Stage-dependent reconfiguration is the term that makes 4 computing units **slower**
than 1 (17,898 cycles at U4 Func, 4,057 at U4 Raw, against ~1,489 cycles of actual
compute). The mechanism to remove it — a per-AGE configuration memory walked by
hardware at the end of each stage — **appears to already exist in Mage, templated but
never instantiated**:

- `ips/Mage-and-Rogue/hw/mage/packages/agu_pkg.sv.tpl:87` — `ACC_CFGMEM_SIZE = ${kernel_len}`
- `ips/Mage-and-Rogue/hw/mage/access/cfg_dispatcher.sv.tpl:38` — `cfg_word = cfgmem_content_i[cfgmem_addr_i]`
- `ips/Mage-and-Rogue/hw/mage/access/agu.sv.tpl:118-126` — a PKE counter already drives `cfgmem_addr`
- `ips/Mage-and-Rogue/hw/mage/access/k_controller.sv.tpl` — the kernel controller
- `ips/Mage-and-Rogue/sw/mage.h.tpl:201,271` — `mage_set_pea_control_snt()` and
  `mage_set_pke(p,k,e,len_dfg)`, both gated behind `kernel_len != 1`

All three NTT configs (`config/dae/cfg_ntt_{1,2,4}u_3stream.hjson`) set
`kernel_len : 1`, which collapses the config memory to one entry — hence the
*generated* `cfg_dispatcher.sv:34` reads `cfgmem_content_i[0]` unconditionally.

**This claim is from a static read of the templates and has not been tested. Your
first job is to find out whether it survives contact with the generator.** It may not.
Report honestly if it does not.

# Task

1. **Read before changing.** Work out from `util/mage-gen.py` and the `.tpl` files what
   `kernel_len > 1` actually changes: the config-memory depth, the PKE counter, the
   `snt_*` (schedule-no-time) per-PE flags, the driver API, and the host-side
   configuration word layout (`sw/mage_cva6.h.tpl:48-54` scales
   `load_age_sel_count` by `kernel_len` — the MMIO register map changes size).
   Write down what the software has to do differently *before* you build anything.

2. **Generate.** Copy `cfg_ntt_1u_3stream.hjson` to `cfg_ntt_1u_3stream_k8.hjson` with
   `kernel_len : 8` (8 NTT stages). Follow the regeneration sequence in `CLAUDE.md`
   exactly — `mage-detach` first, `sed` the Flist, `rm -rf work-ver`. Start at U1: it is
   the smallest and the failure modes will be clearest.

3. **Make it elaborate.** Expect this to fail the first time. Likely trouble spots:
   the generated `cfg_dispatcher.sv` and `k_controller.sv`, the widened configuration
   register file, and `check_mage_cfg.py`. Fix what is genuinely a template bug;
   **do not paper over a mismatch by editing generated files in place** — fix the
   `.tpl` and regenerate, otherwise the next `make mage-gen` silently reverts you.

4. **Port one test.** Take `verif/tests/custom/mage_tests/ntt1u_raw/ntt1u_raw.c` and
   write `ntt1u_k8/ntt1u_k8.c` that loads all 8 stage configurations into the config
   memory once, programs PKE, and runs the whole transform with **one** start instead
   of 8 reconfigure-start-poll rounds.

5. **Verify correctness before performance.** The output must be bit-exact against the
   same golden vector `ntt1u_raw.c` already checks. A fast wrong NTT is worthless.

6. **Measure.** Report `T_exec`, `T_kernel` and `T_total` for `ntt1u_k8` against
   `ntt1u_raw` on the same baseline. Then repeat for U4 (`cfg_ntt_4u_3stream` with
   `kernel_len : 8`) — U4 is where the win should be largest, because stage-dependent
   configuration there is 4x what it is at U1.

# Deliverable

A short markdown report at `reports/kernel-len.md` containing:
- whether the mechanism works at all, and if not, exactly what blocks it;
- the before/after cycle table (U1 and U4, all three intervals, `T_total` headline);
- the residual breakdown after the change — specifically, **what fraction of the
  remaining time is stage-*independent* configuration**, because the study predicts
  that becomes the new bottleneck at U4 (~3,454 cycles against ~1,489 of compute);
- whether U4 is now faster than U1. If it still is not, say so plainly and say why.

Commit your work on the current branch. Do not merge or push.

# Stop and report early if

- `kernel_len > 1` turns out to be dead code in the generator (templated but never
  completed) — that is a finding, not a failure, and it changes the whole plan;
- the MMIO register map grows so much that loading 8 configurations costs more than
  the 8 reconfigurations it replaces — measure this, do not assume it;
- you need more than ~2 hours of elaboration debugging. Report what you learned.
