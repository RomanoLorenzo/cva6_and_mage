#!/usr/bin/env python3
"""Derive an mcycle-instrumented benchmark from each verified nttNu.c test.

Everything except main() is copied verbatim from the test that already passes,
so the measured flow is the verified flow. main() is replaced by a timed
version with the same phase order in all three configurations.
"""
import re, pathlib, shutil, sys

ROOT = pathlib.Path("/home/alessandra.dolmeta/RIGOLETTO/cva6_and_mage/"
                    "verif/tests/custom/mage_tests")

HELPERS = r'''
/* ---- instrumentation ------------------------------------------------- */
static inline uint32_t rd_cycle(void) {
  uint32_t c;
  asm volatile("csrr %0, mcycle" : "=r"(c));
  return c;
}
static inline uint32_t rd_instret(void) {
  uint32_t c;
  asm volatile("csrr %0, minstret" : "=r"(c));
  return c;
}
static int32_t vec_in[N];
static int32_t gold_out[N];
static int32_t hw_out[N];
/* ---------------------------------------------------------------------- */
'''

MAIN = r'''int main(void) {
  uint32_t t0, i0;
  uint32_t sw_cycles, sw_instr;
  uint32_t t_zeta, t_clear, t_cfg_static, t_load, t_read;
  uint32_t t_cfg_stage = 0U, t_run = 0U;
  uint32_t t_cfg_s0 = 0U, t_run_s0 = 0U;

  /* 1. Input vector, identical to the functional test. */
  for (uint32_t i = 0; i < N; i++) {
    vec_in[i]   = (int32_t)(i * 17U) - 123;
    gold_out[i] = vec_in[i];
  }

  /* 2. Software baseline: the reference NTT on CVA6. */
  i0 = rd_instret();
  t0 = rd_cycle();
  ntt(gold_out);
  sw_cycles = rd_cycle() - t0;
  sw_instr  = rd_instret() - i0;

  /* 3. One-off preloads, with the CPU-side mapping still off. */
  REG_BLOCK_SIZE = 0x00000000U;
  t0 = rd_cycle();
  loadZetasIntoSpM();
  t_zeta = rd_cycle() - t0;

  t0 = rd_cycle();
  clearPongBanks();
  t_clear = rd_cycle() - t0;

  /* 4. Stage-independent registers (this enables CPU XOR mode). */
  t0 = rd_cycle();
  configureStageIndependentRegs();
  t_cfg_static = rd_cycle() - t0;

  /* 5. Scatter: flat linear writes, hardware does the mapping.
   *    No read-back self-check here -- that belongs to the functional test. */
  volatile uint32_t *spm_ping = (volatile uint32_t *)MAGE_DATA_BASE;
  t0 = rd_cycle();
  for (uint32_t a = 0; a < N; a++) {
    spm_ping[a] = (uint32_t)vec_in[a];
  }
  asm volatile("fence w, w" ::: "memory");
  t_load = rd_cycle() - t0;

  /* 6. Eight layers: reconfiguration and execution timed separately. */
  for (uint32_t stage = 0; stage < 8U; stage++) {
    t0 = rd_cycle();
    configureStage(stage);
    uint32_t d_cfg = rd_cycle() - t0;

    t0 = rd_cycle();
    mage_start();
    mage_wait_done();
    uint32_t d_run = rd_cycle() - t0;

    t_cfg_stage += d_cfg;
    t_run       += d_run;
    if (stage == 0U) { t_cfg_s0 = d_cfg; t_run_s0 = d_run; }
  }

  /* 7. Gather: flat linear reads. */
  t0 = rd_cycle();
  for (uint32_t a = 0; a < N; a++) {
    hw_out[a] = (int32_t)spm_ping[a];
  }
  asm volatile("fence r, r" ::: "memory");
  t_read = rd_cycle() - t0;

  /* 8. Correctness still has to hold, or the cycle counts mean nothing. */
  uint32_t cmperrs = compareOutputs(hw_out, gold_out, N);

  DRAM_BASE[0]  = (cmperrs == 0) ? 0xCAFE000%dU : 0xDEADBEEFU;
  DRAM_BASE[1]  = cmperrs;
  DRAM_BASE[2]  = sw_cycles;        /* software NTT, cycles                */
  DRAM_BASE[3]  = sw_instr;         /* software NTT, retired instructions  */
  DRAM_BASE[4]  = t_run;            /* 8x START->DONE: streaming + polling */
  DRAM_BASE[5]  = t_cfg_stage;      /* 8x configureStage()                 */
  DRAM_BASE[6]  = t_load;           /* scatter 256 coefficients            */
  DRAM_BASE[7]  = t_read;           /* gather 256 coefficients             */
  DRAM_BASE[8]  = t_zeta;           /* twiddle preload, one-off            */
  DRAM_BASE[9]  = t_clear;          /* Pong poison, test-only              */
  DRAM_BASE[10] = t_cfg_static;     /* stage-independent config, one-off   */
  DRAM_BASE[11] = t_run + t_cfg_stage;                      /* T_kernel    */
  DRAM_BASE[12] = t_run + t_cfg_stage + t_load + t_read;    /* T_total     */
  DRAM_BASE[13] = t_run_s0;         /* layer 0 only, START->DONE           */
  DRAM_BASE[14] = t_cfg_s0;         /* layer 0 only, reconfiguration       */
  DRAM_BASE[15] = 0x5A5A5A5AU;      /* end-of-report sentinel              */

  return (int)cmperrs;
}
'''


def build(u: int) -> pathlib.Path:
    src = ROOT / f"ntt{u}u" / f"ntt{u}u.c"
    dst_dir = ROOT / f"nttb{u}u"
    dst_dir.mkdir(exist_ok=True)
    dst = dst_dir / f"nttb{u}u.c"

    text = src.read_text()

    # Drop file-scope arrays that the new main() re-declares in HELPERS.
    text = re.sub(r"^static int32_t (vec_in|gold_out|hw_out|stage_gold|cur_hw)"
                  r"\[N\];\n", "", text, flags=re.M)

    # Replace main() -- from its opening line to the first column-0 '}'.
    m = re.search(r"^int main\(void\) \{$", text, flags=re.M)
    assert m, f"main() not found in {src}"
    end = re.search(r"^\}$", text[m.start():], flags=re.M)
    assert end, f"end of main() not found in {src}"
    text = text[:m.start()] + (MAIN % u) + text[m.start() + end.end():]

    # Insert the instrumentation helpers just before the twiddle table.
    anchor = "/* Twiddle factors"
    assert anchor in text
    text = text.replace(anchor, HELPERS.strip() + "\n\n" + anchor, 1)

    # Keep the configuration tag, but point the header comment at this file.
    text = text.replace(f"// File: ntt{u}u.c",
                        f"// File: nttb{u}u.c")
    text = text.replace(
        "// Description: Full 8-stage Radix-2 NTT verification test",
        "// Description: mcycle-instrumented Full 8-stage Radix-2 NTT benchmark")

    dst.write_text(text)
    return dst


if __name__ == "__main__":
    for u in (1, 2, 4):
        p = build(u)
        print(f"wrote {p} ({len(p.read_text().splitlines())} lines)")
