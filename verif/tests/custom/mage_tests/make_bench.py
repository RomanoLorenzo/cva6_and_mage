#!/usr/bin/env python3
"""Derive an mcycle-instrumented benchmark from each verified nttNu.c test.

Everything except main() is copied verbatim from the test that already passes,
so the measured flow is the verified flow. main() is replaced by a timed
version with the same phase order in all three configurations.
"""
import re, pathlib, shutil, sys

# Resolved from this file, so the generator works on any checkout (it used to be
# pinned to the lab server's home directory).
ROOT = pathlib.Path(__file__).resolve().parent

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


# ===========================================================================
# Profile-sweep variants (reports/profile-sweep.md, scripts/profile_sweep.sh)
#
#   nttp{U}u      Func: the verified nttNu.c, driver packs the config words at
#                 run time in configureStage()
#   nttp{U}u_raw  Raw : the verified nttNu_raw.c, 8 stages unrolled with
#                 precomputed words (see the report for the full difference)
#
# The same binary is run twice by profile_sweep.sh: untraced for the numbers,
# and with TRACE_FAST=1 so that T_exec can be read from the VCD of the very
# same run (scripts/profile_sweep/parse_vcd.py).
#
# Everything outside main() is copied verbatim from the verified test, as for
# nttb{U}u above. The nttb{U}u benchmarks are left untouched so that the
# numbers already published against them stay reproducible.
#
# Results go to the global array prof_report[]; scripts/profile_sweep/parse_log.py
# finds it with nm and reads the stores to it from the simulation trace.
# The layout is PROF_FIELDS below and must match the parser.
# ===========================================================================

PROF_FIELDS = [
    "magic", "variant", "hw_errs",
    "sw_ref_cyc", "sw_ref_ins",
    "sw32_o0_cyc", "sw32_o0_ins", "sw32_o0_errs",
    "sw32_o2_cyc", "sw32_o2_ins", "sw32_o2_errs",
    "swref_o2_cyc", "swref_o2_ins", "swref_o2_errs",
    "t_zeta", "t_clear", "t_cfg_static", "t_load", "t_read",
    "t_cfg_stage", "t_run",
] + [f"cfg_s{s}" for s in range(8)] \
  + [f"run_s{s}" for s in range(8)] \
  + [f"run_t0_s{s}" for s in range(8)] \
  + [f"run_t1_s{s}" for s in range(8)] \
  + ["sentinel"]
PROF_IDX = {name: i for i, name in enumerate(PROF_FIELDS)}
PROF_MAGIC = 0x50524F46  # "PROF"

PROF_HELPERS = r'''
/* ---- instrumentation (generated by make_bench.py) -------------------- */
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
static int32_t sw_buf[N];
static uint32_t cfg_s[8], run_s[8], run_t0[8], run_t1[8];
/* Read back from the simulation trace by scripts/profile_sweep/parse_log.py. */
volatile uint32_t prof_report[@NFIELDS@];

void ntt32(int32_t a[N]);
void ntt32_o2(int32_t a[N]);
void ntt_ref_o2(int32_t a[N]);
/* ---------------------------------------------------------------------- */
'''

# Appended at the end of the file: these need zetas[], which is defined after
# the point where the helpers above are inserted.
PROF_BASELINES = r'''

/* ---- 32-bit-only software baselines (generated by make_bench.py) ------ */
/*
 * Montgomery reduction of the 64-bit product a*b using 32-bit operations only:
 * mul gives the low word, mulh the high word. This is the same arithmetic as
 * the PE mapping (MUL, MULH, MUL, MULH, SUB). It is exact: the low word of t*Q
 * equals the low word of a*b by construction, so a*b - t*Q has a zero low word
 * and its high word is mulh(a,b) - mulh(t,Q) with no borrow.
 * Inline asm keeps it 32-bit at -O0, where a C (int64_t) cast would not be.
 */
#define MONT32(res, a, b) do {                                         \
    int32_t lo_, hi_, t_, th_;                                         \
    asm("mul  %0, %1, %2" : "=r"(lo_) : "r"(a), "r"(b));            \
    asm("mulh %0, %1, %2" : "=r"(hi_) : "r"(a), "r"(b));            \
    t_ = (int32_t)((uint32_t)lo_ * QINV_VAL);                          \
    asm("mulh %0, %1, %2" : "=r"(th_) : "r"(t_), "r"((int32_t)Q_VAL)); \
    (res) = hi_ - th_;                                                 \
  } while (0)

int32_t montgomery_reduce32(int32_t a, int32_t b) {
  int32_t r;
  MONT32(r, a, b);
  return r;
}

/* Same loop nest and call structure as ntt(), same (-O0) compile flags. */
void ntt32(int32_t a[N]) {
  unsigned int len, start, j, k;
  int32_t zeta, t;

  k = 0;
  for (len = 128; len > 0; len >>= 1) {
    for (start = 0; start < N; start = j + len) {
      zeta = zetas[++k];
      for (j = start; j < start + len; ++j) {
        t = montgomery_reduce32(zeta, a[j + len]);
        a[j + len] = a[j] - t;
        a[j] = a[j] + t;
      }
    }
  }
}

/* 32-bit-only and compiled at -O2 (the test itself is built at -O0). */
__attribute__((optimize("O2"), noinline))
void ntt32_o2(int32_t a[N]) {
  unsigned int len, start, j, k;
  int32_t zeta, t;

  k = 0;
  for (len = 128; len > 0; len >>= 1) {
    for (start = 0; start < N; start = j + len) {
      zeta = zetas[++k];
      for (j = start; j < start + len; ++j) {
        MONT32(t, zeta, a[j + len]);
        a[j + len] = a[j] - t;
        a[j] = a[j] + t;
      }
    }
  }
}

/* The reference int64_t arithmetic, unchanged, compiled at -O2. Separates the
 * cost of the 64-bit arithmetic from the cost of -O0. */
__attribute__((optimize("O2"), noinline))
void ntt_ref_o2(int32_t a[N]) {
  unsigned int len, start, j, k;
  int32_t zeta, t, m;
  int64_t p;

  k = 0;
  for (len = 128; len > 0; len >>= 1) {
    for (start = 0; start < N; start = j + len) {
      zeta = zetas[++k];
      for (j = start; j < start + len; ++j) {
        p = (int64_t)zeta * a[j + len];
        m = (int64_t)(int32_t)p * (int64_t)QINV_VAL;
        t = (p - (int64_t)m * (int64_t)Q_VAL) >> 32;
        a[j + len] = a[j] - t;
        a[j] = a[j] + t;
      }
    }
  }
}
'''

PROF_SW_EXTRA = r'''
  /* Extra software baselines. Run after the accelerated path so that the
   * accelerated path sees the same history as in nttb{U}u. */
  for (uint32_t i = 0; i < N; i++) sw_buf[i] = vec_in[i];
  i0 = rd_instret();
  t0 = rd_cycle();
  ntt32(sw_buf);
  t1 = rd_cycle();
  sw32_o0_cyc = t1 - t0;
  sw32_o0_ins = rd_instret() - i0;
  sw32_o0_errs = compareOutputs(sw_buf, gold_out, N);

  for (uint32_t i = 0; i < N; i++) sw_buf[i] = vec_in[i];
  i0 = rd_instret();
  t0 = rd_cycle();
  ntt32_o2(sw_buf);
  t1 = rd_cycle();
  sw32_o2_cyc = t1 - t0;
  sw32_o2_ins = rd_instret() - i0;
  sw32_o2_errs = compareOutputs(sw_buf, gold_out, N);

  for (uint32_t i = 0; i < N; i++) sw_buf[i] = vec_in[i];
  i0 = rd_instret();
  t0 = rd_cycle();
  ntt_ref_o2(sw_buf);
  t1 = rd_cycle();
  swref_o2_cyc = t1 - t0;
  swref_o2_ins = rd_instret() - i0;
  swref_o2_errs = compareOutputs(sw_buf, gold_out, N);
'''

# Stage loop of the Func flow: identical calls to nttb{U}u, per-stage storage.
FUNC_STAGES = r'''  for (uint32_t stage = 0; stage < 8U; stage++) {
    t0 = rd_cycle();
    configureStage(stage);
    t1 = rd_cycle();
    cfg_s[stage] = t1 - t0;

    t0 = rd_cycle();
    mage_start();
    mage_wait_done();
    t1 = rd_cycle();
    run_s[stage] = t1 - t0;
    run_t0[stage] = t0;
    run_t1[stage] = t1;
  }
'''


def raw_stages(main_text: str, src: pathlib.Path) -> str:
    """Wrap each unrolled stage block of nttNu_raw.c with the same timers."""
    pat = re.compile(r"(  /\* =+ STAGE (\d) [^\n]*\*/\n)(.*?)"
                     r"  MAGE_START\(\);\n  MAGE_WAIT_DONE\(\);\n", re.S)
    blocks = pat.findall(main_text)
    assert [int(b[1]) for b in blocks] == list(range(8)), \
        f"expected 8 STAGE blocks in {src}"
    out = []
    for header, s, body in blocks:
        out.append(header)
        out.append("  t0 = rd_cycle();\n")
        out.append(body.rstrip() + "\n")
        out.append(f"  t1 = rd_cycle();\n  cfg_s[{s}] = t1 - t0;\n\n")
        out.append("  t0 = rd_cycle();\n  MAGE_START();\n  MAGE_WAIT_DONE();\n"
                   f"  t1 = rd_cycle();\n  run_s[{s}] = t1 - t0;\n"
                   f"  run_t0[{s}] = t0;\n  run_t1[{s}] = t1;\n\n")
    return "".join(out)


def prof_main(u: int, raw: bool, stages: str) -> str:
    """Timed main(), same phase order as MAIN above."""
    variant = u | (0x100 if raw else 0)
    m = []
    m.append("int main(void) {\n")
    m.append("  uint32_t t0, t1, i0;\n")
    m.append("  uint32_t sw_ref_cyc = 0U, sw_ref_ins = 0U;\n")
    m.append("  uint32_t sw32_o0_cyc = 0U, sw32_o0_ins = 0U, sw32_o0_errs = 0U;\n")
    m.append("  uint32_t sw32_o2_cyc = 0U, sw32_o2_ins = 0U, sw32_o2_errs = 0U;\n")
    m.append("  uint32_t swref_o2_cyc = 0U, swref_o2_ins = 0U, swref_o2_errs = 0U;\n")
    m.append("  uint32_t t_zeta = 0U, t_clear = 0U, t_cfg_static, t_load = 0U, t_read = 0U;\n")
    m.append("  uint32_t t_cfg_stage = 0U, t_run = 0U, cmperrs = 0U;\n\n")
    m.append(r'''  /* 1. Input vector, identical to the functional test. */
  for (uint32_t i = 0; i < N; i++) {
    vec_in[i]   = (int32_t)(i * 17U) - 123;
    gold_out[i] = vec_in[i];
  }

  /* 2. Software baseline: the reference NTT on CVA6 (as in nttb{U}u). */
  i0 = rd_instret();
  t0 = rd_cycle();
  ntt(gold_out);
  t1 = rd_cycle();
  sw_ref_cyc = t1 - t0;
  sw_ref_ins = rd_instret() - i0;

  /* 3. One-off preloads, with the CPU-side mapping still off. */
  REG_BLOCK_SIZE = 0x00000000U;
  t0 = rd_cycle();
  loadZetasIntoSpM();
  t_zeta = rd_cycle() - t0;

  t0 = rd_cycle();
  clearPongBanks();
  t_clear = rd_cycle() - t0;

''')
    m.append(r'''  /* 4. Stage-independent registers (this enables CPU XOR mode). */
  t0 = rd_cycle();
  configureStageIndependentRegs();
  t_cfg_static = rd_cycle() - t0;

''')
    m.append(r'''  /* 5. Scatter: flat linear writes, hardware does the mapping. */
  volatile uint32_t *spm_ping = (volatile uint32_t *)MAGE_DATA_BASE;
  t0 = rd_cycle();
  for (uint32_t a = 0; a < N; a++) {
    spm_ping[a] = (uint32_t)vec_in[a];
  }
  asm volatile("fence w, w" ::: "memory");
  t_load = rd_cycle() - t0;

''')
    m.append("  /* 6. Eight layers: reconfiguration and START->DONE timed separately. */\n")
    m.append(stages)
    m.append(r'''  for (uint32_t s = 0; s < 8U; s++) {
    t_cfg_stage += cfg_s[s];
    t_run       += run_s[s];
  }

''')
    m.append(r'''  /* 7. Gather: flat linear reads. */
  t0 = rd_cycle();
  for (uint32_t a = 0; a < N; a++) {
    hw_out[a] = (int32_t)spm_ping[a];
  }
  asm volatile("fence r, r" ::: "memory");
  t_read = rd_cycle() - t0;

  /* 8. Correctness still has to hold, or the cycle counts mean nothing. */
  cmperrs = compareOutputs(hw_out, gold_out, N);
''')
    m.append(PROF_SW_EXTRA)
    m.append("\n  /* Report. Field order: PROF_FIELDS in make_bench.py. */\n")
    vals = {
        "magic": f"0x{PROF_MAGIC:08X}U", "variant": f"0x{variant:X}U",
        "hw_errs": "cmperrs", "sentinel": "0x5A5A5A5AU",
    }
    for name in PROF_FIELDS:
        if name in vals:
            v = vals[name]
        elif re.fullmatch(r"(cfg|run)_s\d", name):
            v = f"{name[:-3]}_s[{name[-1]}]"
        elif re.fullmatch(r"run_t[01]_s\d", name):
            v = f"{name[:6]}[{name[-1]}]"
        else:
            v = name
        m.append(f"  prof_report[{PROF_IDX[name]:2d}] = {v};\n")
    m.append("\n  DRAM_BASE[0] = (cmperrs == 0) ? 0xCAFE0000U : 0xDEADBEEFU;\n")
    m.append("  DRAM_BASE[1] = cmperrs;\n")
    m.append("  return (int)(cmperrs + sw32_o0_errs + sw32_o2_errs + swref_o2_errs);\n")
    m.append("}\n")
    return "".join(m)


def build_profile(u: int, raw: bool) -> pathlib.Path:
    stem = f"ntt{u}u_raw" if raw else f"ntt{u}u"
    src = ROOT / stem / f"{stem}.c"
    name = f"nttp{u}u" + ("_raw" if raw else "")
    dst_dir = ROOT / name
    dst_dir.mkdir(exist_ok=True)
    dst = dst_dir / f"{name}.c"

    text = src.read_text()
    text = re.sub(r"^static int32_t (vec_in|gold_out|hw_out|stage_gold|cur_hw)"
                  r"\[N\];\n", "", text, flags=re.M)

    m = re.search(r"^int main\(void\) \{$", text, flags=re.M)
    assert m, f"main() not found in {src}"
    end = re.search(r"^\}$", text[m.start():], flags=re.M)
    assert end, f"end of main() not found in {src}"
    old_main = text[m.start():m.start() + end.end()]
    stages = raw_stages(old_main, src) if raw else FUNC_STAGES
    text = text[:m.start()] + prof_main(u, raw, stages) \
        + text[m.start() + end.end():]

    anchor = "static const int32_t zetas[N] = {"
    assert anchor in text, f"zetas[] not found in {src}"
    helpers = PROF_HELPERS.strip().replace("@NFIELDS@", str(len(PROF_FIELDS)))
    text = text.replace(anchor, helpers + "\n\n" + anchor, 1)
    text = text.rstrip() + "\n" + PROF_BASELINES

    text = text.replace(f"// File: {stem}.c", f"// File: {name}.c")
    text = text.replace(
        "// Description: Full 8-stage Radix-2 NTT verification test",
        "// Description: [generated by make_bench.py from " + stem + ".c, do not edit]\n"
        "//              mcycle-instrumented Full 8-stage Radix-2 NTT "
        + "profile benchmark", 1)

    dst.write_text(text)
    return dst


if __name__ == "__main__":
    for u in (1, 2, 4):
        p = build(u)
        print(f"wrote {p} ({len(p.read_text().splitlines())} lines)")
    for u in (1, 2, 4):
        for raw in (False, True):
            p = build_profile(u, raw)
            print(f"wrote {p} ({len(p.read_text().splitlines())} lines)")
