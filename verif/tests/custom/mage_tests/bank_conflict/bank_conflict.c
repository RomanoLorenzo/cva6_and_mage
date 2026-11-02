// Copyright 2026 Politecnico di Torino.
// Solderpad Hardware License, Version 2.1, see LICENSE.md for details.
// SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
//
// File: bank_conflict.c
// Description: Directed test for concurrent external (CPU) access to the Mage
//              scratchpad while the CGRA is in EXEC (PLAN.md Phase 0, gate for
//              Phase 2). See reports/bank-conflict.md.
//
//              The kernel is the verified 8-stage NTT of ntt1u_raw.c (U = 1,
//              5 banks: Ping = banks 0/1, Pong = banks 2/3, Zetas = bank 4).
//              Its per-stage register values are copied verbatim into tables.
//              Each mode below reloads the input, re-poisons Pong, runs the
//              8 stages and compares the result bit-exactly with a C golden
//              model. In the "hammer" modes the CPU issues back-to-back SpM
//              loads or stores to one physical bank from START until DONE.
//
//              The hammered words are rows 960..1023 of the target bank. The
//              NTT never addresses these rows (it uses rows 0..127 of banks 0-3
//              and 0..255 of bank 4), and every hammer store writes the value
//              that the word is expected to hold afterwards, so the hammer does
//              not change the data the kernel uses. Any output mismatch is
//              therefore caused by the bank-level collision itself.
//
//              Modes "C*" use a variant of the same NTT in which the twiddle is
//              a PE constant instead of the Zeta stream, and AGE 4 is disabled.
//              The AGU then never touches bank 4, which gives a genuinely
//              bank-disjoint case to compare against.
//
//              Results are written to bc_report[] and extracted from the
//              commit trace by parse_bank_conflict.py. Build at -O2
//              (MAGESIM_OPT=-O2) so the hammer loop is dense.

// MAGE_CFG_HJSON = ips/Mage-and-Rogue/config/dae/cfg_ntt_1u_3stream.hjson

#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>

#include "mage.h"
#include "mage_cva6.h"
#include "mage_regs.h"

#define N                     256U
#define Q_VAL                 8380417U  // Modulus q
#define QINV_VAL              58728449U // q^(-1) mod 2^32
#define N_STAGES              8U
#define Z_CONST               25847     // Twiddle used by the constant-twiddle variant (= zetas[1])

#define RING                  64U       // Number of hammered words per bank
#define RING_ROW0             960U      // First hammered row (rows 960..1023 are unused by the NTT)
#define HAMMER_UNROLL         8U        // SpM accesses per STATUS poll

#define BLOCK_SIZE_XOR        ((1U << MAGE_BLOCK_SIZE_CPU_XOR_MODE_BIT) | 1U)
#define BLOCK_SIZE_LINEAR     0x00000000U

#define MAGE_START() do { \
  asm volatile("fence rw, rw" ::: "memory"); \
  REG_STATUS = (1U << MAGE_STATUS_START_BIT); \
} while (0)

#define STATUS_DONE()         ((REG_STATUS >> MAGE_STATUS_DONE_BIT) & 1U)

#define MAGE_WAIT_DONE() do { \
  while (!STATUS_DONE()); \
  asm volatile("fence rw, rw" ::: "memory"); \
} while (0)

/*=============================================================================
 * Test modes
 *===========================================================================*/
enum { TW_STREAM = 0, TW_CONST = 1 };
enum { HM_NONE = 0, HM_LOAD = 1, HM_STORE = 2 };
enum { TB_NONE = 0, TB_BANK4 = 1, TB_SRC = 2, TB_DST = 3 };

typedef struct {
  uint32_t tw;      // TW_STREAM or TW_CONST
  uint32_t kind;    // HM_*
  uint32_t target;  // TB_*
} mode_t;

static const mode_t MODES[] = {
  /* 0 BASE     */ {TW_STREAM, HM_NONE,  TB_NONE },
  /* 1 RD_TW    */ {TW_STREAM, HM_LOAD,  TB_BANK4},  // AGU reads bank 4 every stage
  /* 2 WR_TW    */ {TW_STREAM, HM_STORE, TB_BANK4},
  /* 3 RD_SRC   */ {TW_STREAM, HM_LOAD,  TB_SRC  },  // bank the AGU reads in this stage
  /* 4 WR_SRC   */ {TW_STREAM, HM_STORE, TB_SRC  },
  /* 5 WR_DST   */ {TW_STREAM, HM_STORE, TB_DST  },  // bank the AGU writes in this stage
  /* 6 CBASE    */ {TW_CONST,  HM_NONE,  TB_NONE },
  /* 7 CDISJ_RD */ {TW_CONST,  HM_LOAD,  TB_BANK4},  // bank 4 is not used by the AGU here
  /* 8 CDISJ_WR */ {TW_CONST,  HM_STORE, TB_BANK4},
  /* 9 BASE2    */ {TW_STREAM, HM_NONE,  TB_NONE },  // clean run after the corrupting ones
};
#define N_MODES (sizeof(MODES) / sizeof(MODES[0]))

/*=============================================================================
 * Report (parsed from the commit trace by parse_bank_conflict.py)
 *===========================================================================*/
#define BC_MAGIC              0xBC0FF1C7U
#define BC_HDR                12U
#define BC_FIELDS             12U
// Header
#define BC_H_MAGIC            0
#define BC_H_NMODES           1
#define BC_H_MAP_ERR          2   // mirror of the XOR address map vs hardware
#define BC_H_TRAP_MASK        3   // banks hit by 8 contiguous CPU words of one "linear bank window"
#define BC_H_TRAP_B0          4   // of those 8 words, how many landed in physical bank 0
#define BC_H_TRAP_B1          5   // ... and in physical bank 1
#define BC_H_CAL_ST_CYC       6   // IDLE calibration: cycles for CAL_ITERS store iterations
#define BC_H_CAL_LD_CYC       7   // IDLE calibration: cycles for CAL_ITERS load iterations
#define BC_H_CAL_ITERS        8
#define BC_H_LOAD_ERR         9   // Ping readback errors at load time (all modes summed)
#define BC_H_DONE             10  // written last; = BC_MAGIC
// Per mode
#define BC_F_MODE             0
#define BC_F_ERRS             1   // output mismatches vs golden (0..256)
#define BC_F_FIRST_IDX        2
#define BC_F_FIRST_HW         3
#define BC_F_FIRST_GOLD       4
#define BC_F_ACCESSES         5   // SpM accesses issued by the hammer (8 stages)
#define BC_F_EXT_RD_ERR       6   // hammer loads that returned a wrong value
#define BC_F_EXT_WR_LOST      7   // hammer stores that are not in memory afterwards
#define BC_F_WIN_CYC          8   // sum over 8 stages of START->DONE (mcycle)
#define BC_F_HAM_CYC          9   // sum over 8 stages of cycles spent in the hammer loop
#define BC_F_HAM_ITERS        10  // hammer loop iterations (8 stages)
#define BC_F_SENTINEL         11  // = 0x5E000000 | mode

volatile uint32_t bc_report[BC_HDR + BC_FIELDS * 16];

#define CAL_ITERS             32U

/*=============================================================================
 * Kernel tables: copied from ntt1u_raw.c, stage by stage
 *===========================================================================*/
static const uint32_t STAGE_FLB[N_STAGES] = {
  0x0000007FU, 0x0000013FU, 0x0000031FU, 0x0000070FU,
  0x00000F07U, 0x00001F03U, 0x00003F01U, 0x00007F00U
};
static const uint32_t STAGE_STRIDE[N_STAGES] = {  // AGE 0..3; AGE 4 is always 0x100
  0x00000001U, 0x00008001U, 0x00004001U, 0x00002001U,
  0x00001001U, 0x00000801U, 0x00000401U, 0x00000201U
};
static const uint32_t STAGE_AGE[N_STAGES][5] = {
  {0x800020C0U, 0x804020C0U, 0x800000C7U, 0x804000C7U, 0x8000A040U},
  {0x800000C7U, 0x802000C7U, 0x800020C0U, 0x802020C0U, 0x80012040U},
  {0x800020C0U, 0x801020C0U, 0x800000C7U, 0x801000C7U, 0x80022040U},
  {0x800000C7U, 0x800800C7U, 0x800020C0U, 0x800820C0U, 0x80042040U},
  {0x800020C0U, 0x800420C0U, 0x800000C7U, 0x800400C7U, 0x80082040U},
  {0x800000C7U, 0x800200C7U, 0x800020C0U, 0x800220C0U, 0x80102040U},
  {0x800020C0U, 0x800120C0U, 0x800000C7U, 0x800100C7U, 0x80202040U},
  {0x800000C7U, 0x800080C7U, 0x800020C0U, 0x8000A0C0U, 0x80402040U},
};

static const int32_t zetas[N] = {
         0,    25847, -2608894,  -518909,   237124,  -777960,  -876248,   466468,
   1826347,  2353451,  -359251, -2091905,  3119733, -2884855,  3111497,  2680103,
   2725464,  1024112, -1079900,  3585928,  -549488, -1119584,  2619752, -2108549,
  -2118186, -3859737, -1399561, -3277672,  1757237,   -19422,  4010497,   280005,
   2706023,    95776,  3077325,  3530437, -1661693, -3592148, -2537516,  3915439,
  -3861115, -3043716,  3574422, -2867647,  3539968,  -300467,  2348700,  -539299,
  -1699267, -1643818,  3505694, -3821735,  3507263, -2140649, -1600420,  3699596,
    811944,   531354,   954230,  3881043,  3900724, -2556880,  2071892, -2797779,
  -3930395, -1528703, -3677745, -3041255, -1452451,  3475950,  2176455, -1585221,
  -1257611,  1939314, -4083598, -1000202, -3190144, -3157330, -3632928,   126922,
   3412210,  -983419,  2147896,  2715295, -2967645, -3693493,  -411027, -2477047,
   -671102, -1228525,   -22981, -1308169,  -381987,  1349076,  1852771, -1430430,
  -3343383,   264944,   508951,  3097992,    44288, -1100098,   904516,  3958618,
  -3724342,    -8578,  1653064, -3249728,  2389356,  -210977,   759969, -1316856,
    189548, -3553272,  3159746, -1851402, -2409325,  -177440,  1315589,  1341330,
   1285669, -1584928,  -812732, -1439742, -3019102, -3881060, -3628969,  3839961,
   2091667,  3407706,  2316500,  3817976, -3342478,  2244091, -2446433, -3562462,
    266997,  2434439, -1235728,  3513181, -3520352, -3759364, -1197226, -3193378,
    900702,  1859098,   909542,   819034,   495491, -1613174,   -43260,  -522500,
   -655327, -3122442,  2031748,  3207046, -3556995,  -525098,  -768622, -3595838,
    342297,   286988, -2437823,  4108315,  3437287, -3342277,  1735879,   203044,
   2842341,  2691481, -2590150,  1265009,  4055324,  1247620,  2486353,  1595974,
  -3767016,  1250494,  2635921, -3548272, -2994039,  1869119,  1903435, -1050970,
  -1333058,  1237275, -3318210, -1430225,  -451100,  1312455,  3306115, -1962642,
  -1279661,  1917081, -2546312, -1374803,  1500165,   777191,  2235880,  3406031,
   -542412, -2831860, -1671176, -1846953, -2584293, -3724270,   594136, -3776993,
  -2013608,  2432395,  2454455,  -164721,  1957272,  3369112,   185531, -1207385,
  -3183426,   162844,  1616392,  3014001,   810149,  1652634, -3694233, -1799107,
  -3038916,  3523897,  3866901,   269760,  2213111,  -975884,  1717735,   472078,
   -426683,  1723600, -1803090,  1910376, -1667432, -1104333,  -260646, -3833893,
  -2939036, -2235985,  -420899, -2286327,   183443,  -976891,  1612842, -3545687,
   -554416,  3919660,   -48306, -1362209,  3937738,  1400424,  -846154,  1976782
};

static int32_t vec_in[N];
static int32_t gold_stream[N];
static int32_t gold_const[N];
static int32_t hw_out[N];

/* Hammer rings: physical (bank, row) -> CPU address under the XOR map */
typedef struct {
  volatile uint32_t *addr[RING];
  uint32_t val[RING];
  uint32_t k;        // next ring index; persists across stages so every entry is reached
} ring_t;
static ring_t ring_b0, ring_b2, ring_b4;

static inline uint32_t rd_mcycle(void) {
  uint32_t v;
  asm volatile("csrr %0, mcycle" : "=r"(v) :: "memory");
  return v;
}

/*=============================================================================
 * Golden models
 *===========================================================================*/
static int32_t montgomery_reduce(int64_t a) {
  int32_t t;
  t = (int64_t)(int32_t)a * (int64_t)QINV_VAL;
  t = (a - (int64_t)t * (int64_t)Q_VAL) >> 32;
  return t;
}

/* Official Dilithium forward NTT; with use_const the twiddle is Z_CONST everywhere */
static void ntt_ref(int32_t a[N], int use_const) {
  unsigned int len, start, j, k;
  int32_t zeta, t;

  k = 0;
  for (len = 128; len > 0; len >>= 1) {
    for (start = 0; start < N; start = j + len) {
      zeta = zetas[++k];
      if (use_const) zeta = Z_CONST;
      for (j = start; j < start + len; ++j) {
        t = montgomery_reduce((int64_t)zeta * a[j + len]);
        a[j + len] = a[j] - t;
        a[j] = a[j] + t;
      }
    }
  }
}

/*=============================================================================
 * Address map mirror (U = 1)
 *
 * Mirrors dmem_decoder.sv for REG_BLOCK_SIZE = XOR|1 and STREAM_XOR_MODE = 0b011:
 *   streams 0/1 (banks 0-1, 2-3): CPU word offset o inside the stream window,
 *     row = o >> 1, bank-in-stream = (o & 1) ^ parity(row)
 *   stream 2 (bank 4): linear, row = word offset
 * Returns the CPU address that reaches physical (bank, row).
 *===========================================================================*/
static volatile uint32_t *phys_to_cpu(uint32_t bank, uint32_t row) {
  if (bank == 4U) {
    return (volatile uint32_t *)(MAGE_DATA_BASE + 4U * BANK_SIZE_BYTES + row * 4U);
  }
  uint32_t k_s = bank & ~1U;          // first bank of the stream
  uint32_t j   = bank & 1U;           // bank inside the stream
  uint32_t par = (uint32_t)__builtin_parity(row & 0x3FFU);
  uint32_t o   = (row << 1) | (j ^ par);
  return (volatile uint32_t *)(MAGE_DATA_BASE + (k_s * 1024U + o) * 4U);
}

static void ring_init(ring_t *r, uint32_t bank) {
  for (uint32_t i = 0; i < RING; i++) {
    uint32_t row = RING_ROW0 + i;
    r->addr[i] = phys_to_cpu(bank, row);
    r->val[i]  = 0xB0000000U | (bank << 24) | row;
  }
  r->k = 0;
}

/* Fill the ring with val (for loads) or ~val (for stores, so lost stores are visible) */
static void ring_fill(ring_t *r, int inverted) {
  r->k = 0;
  for (uint32_t i = 0; i < RING; i++) {
    *r->addr[i] = inverted ? ~r->val[i] : r->val[i];
  }
  asm volatile("fence w, w" ::: "memory");
}

static uint32_t ring_check(const ring_t *r) {
  uint32_t lost = 0;
  for (uint32_t i = 0; i < RING; i++) {
    if (*r->addr[i] != r->val[i]) lost++;
  }
  return lost;
}

/*=============================================================================
 * Hammer loops. 8 SpM accesses, then one STATUS poll. Return iterations.
 * With max_iters != 0 the STATUS poll is still issued but ignored (calibration).
 *===========================================================================*/
static uint32_t __attribute__((noinline)) hammer_store(ring_t *r, uint32_t max_iters) {
  uint32_t it = 0, k = r->k;
  for (;;) {
    for (uint32_t u = 0; u < HAMMER_UNROLL; u++) {
      uint32_t i = (k + u) & (RING - 1U);
      *r->addr[i] = r->val[i];
    }
    k += HAMMER_UNROLL;
    it++;
    uint32_t done = STATUS_DONE();
    if (max_iters != 0U) {
      if (it >= max_iters) break;
    } else if (done) {
      break;
    }
  }
  r->k = k;
  return it;
}

static uint32_t __attribute__((noinline)) hammer_load(ring_t *r, uint32_t max_iters, uint32_t *rd_err) {
  uint32_t it = 0, k = r->k, e = 0;
  for (;;) {
    for (uint32_t u = 0; u < HAMMER_UNROLL; u++) {
      uint32_t i = (k + u) & (RING - 1U);
      e += (*r->addr[i] != r->val[i]) ? 1U : 0U;
    }
    k += HAMMER_UNROLL;
    it++;
    uint32_t done = STATUS_DONE();
    if (max_iters != 0U) {
      if (it >= max_iters) break;
    } else if (done) {
      break;
    }
  }
  r->k = k;
  *rd_err += e;
  return it;
}

/*=============================================================================
 * SpM setup helpers (as in ntt1u_raw.c)
 *===========================================================================*/
static uint32_t loadSamplesIntoSpM(const int32_t *invect, uint32_t len) {
  uint32_t errs = 0;
  volatile uint32_t *spm_ping = (volatile uint32_t *)MAGE_DATA_BASE;
  for (uint32_t a = 0; a < len; a++) {
    spm_ping[a] = (uint32_t)invect[a];
  }
  asm volatile("fence w, w" ::: "memory");
  for (uint32_t a = 0; a < len; a++) {
    if (spm_ping[a] != (uint32_t)invect[a]) errs++;
  }
  asm volatile("fence r, r" ::: "memory");
  return errs;
}

static void loadZetasIntoSpM(void) {
  volatile uint32_t *spm_zeta = (volatile uint32_t *)(MAGE_DATA_BASE + 4 * BANK_SIZE_BYTES);
  for (uint32_t i = 0; i < N; i++) {
    spm_zeta[i] = (uint32_t)zetas[i];
  }
  asm volatile("fence w, w" ::: "memory");
}

/* Linear addressing must be active */
static void clearPongBanks(void) {
  for (uint32_t b = 2; b < 4; b++) {
    volatile uint32_t *bank = (volatile uint32_t *)(MAGE_DATA_BASE + b * BANK_SIZE_BYTES);
    for (uint32_t i = 0; i < (N / 2U); i++) {
      bank[i] = 0x55AA55AAU;
    }
  }
  asm volatile("fence w, w" ::: "memory");
}

static void readSamplesFromSpM(int32_t *outvect, uint32_t len) {
  volatile uint32_t *spm_ping = (volatile uint32_t *)MAGE_DATA_BASE;
  for (uint32_t a = 0; a < len; a++) {
    outvect[a] = (int32_t)spm_ping[a];
  }
  asm volatile("fence r, r" ::: "memory");
}

/* Identical register values to ntt1u_raw.c configureStageIndependentRegs() */
static void configureStageIndependentRegs(void) {
  REG_GEN_CFG = (1U << 18) | 1U;
  REG_BLOCK_SIZE = BLOCK_SIZE_XOR;
  REG_STREAM_XOR_MODE = (1U << 1) | (1U << 0);
  REG_ILB_HWL = 0x00000000U;
  REG_INC_HWL = 0x01010101U;
  for (int i = 0; i < 5; i++) {
    REG_STRIDE_MODE(i) = 0x00000000U;
  }
  REG_ACC_HWLP_SEL_0 = 0x00000000U;
  REG_LOAD_AGE_SEL(0) = 0x00000044U;
  REG_PEA_DMEM_SEL(0) = 0x00000044U;
  REG_OUT_PEA_SEL = (3U << 6) | (3U << 4) | (3U << 2) | (3U << 0);
  mage_set_pe_constant(QINV_VAL, 0, 1);
  mage_set_pe_constant(Q_VAL,    0, 2);
  REG_CFG_PE(0, 1) = MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_MUL,  MAGE_PE_MUX_SW,       MAGE_PE_MUX_CONST, 0, MAGE_D_PE_INPUT, 0, MAGE_PE_MUX_DOWN, MAGE_DELAY_DEPTH_1);
  REG_CFG_PE(0, 2) = MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_MULH, MAGE_PE_MUX_LEFT,     MAGE_PE_MUX_CONST, 0, MAGE_D_DELAY_OP, MAGE_D_LEFT, 0, MAGE_DELAY_DEPTH_1);
  REG_CFG_PE(1, 2) = MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_SUB,  MAGE_PE_MUX_DELAY_OP, MAGE_PE_MUX_UP,   MAGE_D_UP, MAGE_D_DELAY_OP, MAGE_D_LEFT, 0, MAGE_DELAY_DEPTH_1);
  REG_CFG_PE(0, 3) = MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_ADD,  MAGE_PE_MUX_DELAY_OP, MAGE_PE_MUX_SW,   MAGE_D_SW, MAGE_D_PE_OP_NONE, 0, 0, MAGE_DELAY_DEPTH_1);
  REG_CFG_PE(1, 3) = MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_SUB,  MAGE_PE_MUX_DELAY_OP, MAGE_PE_MUX_LEFT, MAGE_D_LEFT, MAGE_D_PE_OP_NONE, 0, 0, MAGE_DELAY_DEPTH_1);
  /* Constant-twiddle variant: PE(1,0)/PE(1,1) take the twiddle from their constant */
  mage_set_pe_constant((uint32_t)Z_CONST, 1, 0);
  mage_set_pe_constant((uint32_t)Z_CONST, 1, 1);
  asm volatile("fence w, w" ::: "memory");
}

/* Per-stage registers: same values and order as ntt1u_raw.c, except in TW_CONST */
static void configureStage(uint32_t s, uint32_t tw) {
  uint32_t in  = (s & 1U) ? MAGE_PE_MUX_MEM_IN_1 : MAGE_PE_MUX_MEM_IN_0;
  uint32_t twm = (tw == TW_CONST) ? MAGE_PE_MUX_CONST : MAGE_PE_MUX_MEM_IN_2;

  REG_FLB_HWL = STAGE_FLB[s];
  REG_STRIDES(0) = STAGE_STRIDE[s];
  REG_STRIDES(1) = STAGE_STRIDE[s];
  REG_STRIDES(2) = STAGE_STRIDE[s];
  REG_STRIDES(3) = STAGE_STRIDE[s];
  REG_STRIDES(4) = 0x00000100U;
  REG_CFG_MAGE_AGE(0) = STAGE_AGE[s][0];
  REG_CFG_MAGE_AGE(1) = STAGE_AGE[s][1];
  REG_CFG_MAGE_AGE(2) = STAGE_AGE[s][2];
  REG_CFG_MAGE_AGE(3) = STAGE_AGE[s][3];
  REG_CFG_MAGE_AGE(4) = (tw == TW_CONST) ? 0x00000000U : STAGE_AGE[s][4];  // bit 31 = valid
  REG_CFG_PE(0, 0) = MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_NOP,  in, 0,   0, MAGE_D_PE_INPUT, 0, in, MAGE_DELAY_DEPTH_1);
  REG_CFG_PE(1, 0) = MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_MUL,  in, twm, 0, MAGE_D_DELAY_OP, MAGE_D_UP,   0, MAGE_DELAY_DEPTH_1);
  REG_CFG_PE(1, 1) = MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_MULH, in, twm, 0, MAGE_D_DELAY_OP, MAGE_D_LEFT, 0, MAGE_DELAY_DEPTH_1);
}

/*=============================================================================
 * Address-map checks (task 4): mirror vs hardware, and the "C-disjoint" trap
 *===========================================================================*/
static void mapChecks(void) {
  static const uint32_t probe_bank[10] = {0, 1, 2, 3, 4, 0, 1, 2, 3, 4};
  static const uint32_t probe_row[10]  = {900, 901, 902, 903, 904, 1023, 1022, 1021, 1020, 1019};
  uint32_t err = 0;

  /* Write with the linear map (physical bank, row), read back through the mirror */
  REG_BLOCK_SIZE = BLOCK_SIZE_LINEAR;
  asm volatile("fence rw, rw" ::: "memory");
  for (uint32_t i = 0; i < 10; i++) {
    MAGE_BANK(probe_bank[i])[probe_row[i]] = 0xA5000000U | (probe_bank[i] << 16) | probe_row[i];
  }
  asm volatile("fence rw, rw" ::: "memory");
  REG_BLOCK_SIZE = BLOCK_SIZE_XOR;
  asm volatile("fence rw, rw" ::: "memory");
  for (uint32_t i = 0; i < 10; i++) {
    if (*phys_to_cpu(probe_bank[i], probe_row[i]) != (0xA5000000U | (probe_bank[i] << 16) | probe_row[i])) err++;
  }

  /*
   * Trap: under the XOR map, write 8 contiguous CPU words that all lie in what
   * the linear map calls "bank 1" (0xF0001000 + 4*o, o = 776..783 -> rows 900..903
   * of stream 0). Then read banks 0 and 1 linearly and count where they landed.
   */
  volatile uint32_t *win = (volatile uint32_t *)(MAGE_DATA_BASE + 1U * BANK_SIZE_BYTES);
  for (uint32_t o = 0; o < 8; o++) {
    win[776U + o] = 0x7A000000U | o;
  }
  asm volatile("fence rw, rw" ::: "memory");
  REG_BLOCK_SIZE = BLOCK_SIZE_LINEAR;
  asm volatile("fence rw, rw" ::: "memory");
  uint32_t n0 = 0, n1 = 0;
  for (uint32_t row = 900; row < 904; row++) {
    for (uint32_t b = 0; b < 2; b++) {
      uint32_t v = MAGE_BANK(b)[row];
      if ((v & 0xFF000000U) == 0x7A000000U) {
        if (b == 0) n0++; else n1++;
      }
    }
  }
  REG_BLOCK_SIZE = BLOCK_SIZE_XOR;
  asm volatile("fence rw, rw" ::: "memory");

  bc_report[BC_H_MAP_ERR]   = err;
  bc_report[BC_H_TRAP_MASK] = (n0 ? 1U : 0U) | (n1 ? 2U : 0U);
  bc_report[BC_H_TRAP_B0]   = n0;
  bc_report[BC_H_TRAP_B1]   = n1;
}

/*=============================================================================
 * One full 8-stage run in a given mode
 *===========================================================================*/
static void runMode(uint32_t m, uint32_t *load_err) {
  const mode_t *md = &MODES[m];
  volatile uint32_t *rep = &bc_report[BC_HDR + BC_FIELDS * m];
  uint32_t ext_rd_err = 0, iters = 0, win = 0, ham = 0;

  /* Fresh Pong poison (linear map), fresh input in Ping (XOR map) */
  REG_BLOCK_SIZE = BLOCK_SIZE_LINEAR;
  asm volatile("fence rw, rw" ::: "memory");
  clearPongBanks();
  REG_BLOCK_SIZE = BLOCK_SIZE_XOR;
  asm volatile("fence rw, rw" ::: "memory");
  *load_err += loadSamplesIntoSpM(vec_in, N);

  /* Ring contents: stores start from ~val so that a lost store is visible */
  int inv = (md->kind == HM_STORE);
  ring_fill(&ring_b0, inv);
  ring_fill(&ring_b2, inv);
  ring_fill(&ring_b4, inv);

  for (uint32_t s = 0; s < N_STAGES; s++) {
    ring_t *r = 0;
    if (md->target == TB_BANK4) r = &ring_b4;
    else if (md->target == TB_SRC) r = (s & 1U) ? &ring_b2 : &ring_b0;  // even: Ping->Pong
    else if (md->target == TB_DST) r = (s & 1U) ? &ring_b0 : &ring_b2;

    configureStage(s, md->tw);
    uint32_t t0 = rd_mcycle();
    MAGE_START();
    /* Wait until the FSM has left the previous DONE (STATUS.done clears in EXEC) */
    while (STATUS_DONE());
    uint32_t h0 = rd_mcycle();
    if (md->kind == HM_STORE) iters += hammer_store(r, 0);
    else if (md->kind == HM_LOAD) iters += hammer_load(r, 0, &ext_rd_err);
    uint32_t h1 = rd_mcycle();
    MAGE_WAIT_DONE();
    uint32_t t1 = rd_mcycle();
    win += t1 - t0;
    ham += h1 - h0;
  }

  readSamplesFromSpM(hw_out, N);
  const int32_t *gold = (md->tw == TW_CONST) ? gold_const : gold_stream;
  uint32_t errs = 0, fi = 0xFFFFFFFFU;
  for (uint32_t i = 0; i < N; i++) {
    if (hw_out[i] != gold[i]) {
      if (errs == 0) fi = i;
      errs++;
    }
  }

  uint32_t lost = 0;
  if (md->kind == HM_STORE) {
    /* Each ring entry is written at least once when iters * 8 >= RING */
    lost = ring_check(&ring_b4) * (md->target == TB_BANK4);
    if (md->target == TB_SRC || md->target == TB_DST) lost = ring_check(&ring_b0) + ring_check(&ring_b2);
  }

  rep[BC_F_MODE]        = m;
  rep[BC_F_ERRS]        = errs;
  rep[BC_F_FIRST_IDX]   = fi;
  rep[BC_F_FIRST_HW]    = (fi < N) ? (uint32_t)hw_out[fi] : 0U;
  rep[BC_F_FIRST_GOLD]  = (fi < N) ? (uint32_t)gold[fi] : 0U;
  rep[BC_F_ACCESSES]    = iters * HAMMER_UNROLL;
  rep[BC_F_EXT_RD_ERR]  = ext_rd_err;
  rep[BC_F_EXT_WR_LOST] = lost;
  rep[BC_F_WIN_CYC]     = win;
  rep[BC_F_HAM_CYC]     = ham;
  rep[BC_F_HAM_ITERS]   = iters;
  rep[BC_F_SENTINEL]    = 0x5E000000U | m;
}

int main(void) {
  uint32_t load_err = 0, fail = 0;

  for (uint32_t i = 0; i < N; i++) {
    vec_in[i] = (int32_t)(i * 17U) - 123;
    gold_stream[i] = vec_in[i];
    gold_const[i] = vec_in[i];
  }
  ntt_ref(gold_stream, 0);
  ntt_ref(gold_const, 1);

  bc_report[BC_H_MAGIC]  = BC_MAGIC;
  bc_report[BC_H_NMODES] = N_MODES;

  REG_BLOCK_SIZE = BLOCK_SIZE_LINEAR;
  loadZetasIntoSpM();
  configureStageIndependentRegs();   // leaves the XOR map active

  ring_init(&ring_b0, 0);
  ring_init(&ring_b2, 2);
  ring_init(&ring_b4, 4);

  mapChecks();

  /* IDLE calibration of the hammer loop (FSM in IDLE, no AGU traffic) */
  uint32_t dummy = 0;
  ring_fill(&ring_b4, 0);
  uint32_t c0 = rd_mcycle();
  hammer_store(&ring_b4, CAL_ITERS);
  uint32_t c1 = rd_mcycle();
  hammer_load(&ring_b4, CAL_ITERS, &dummy);
  uint32_t c2 = rd_mcycle();
  bc_report[BC_H_CAL_ST_CYC] = c1 - c0;
  bc_report[BC_H_CAL_LD_CYC] = c2 - c1;
  bc_report[BC_H_CAL_ITERS]  = CAL_ITERS;

  for (uint32_t m = 0; m < N_MODES; m++) {
    runMode(m, &load_err);
  }
  bc_report[BC_H_LOAD_ERR] = load_err;
  bc_report[BC_H_DONE] = BC_MAGIC;

  /* The program passes if the clean and disjoint modes are bit-exact. The
     colliding modes are expected to fail; their counts are the measurement. */
  fail += bc_report[BC_HDR + BC_FIELDS * 0 + BC_F_ERRS];
  fail += bc_report[BC_HDR + BC_FIELDS * 6 + BC_F_ERRS];
  fail += bc_report[BC_HDR + BC_FIELDS * 7 + BC_F_ERRS];
  fail += bc_report[BC_HDR + BC_FIELDS * 8 + BC_F_ERRS];
  fail += bc_report[BC_HDR + BC_FIELDS * 9 + BC_F_ERRS];
  fail += bc_report[BC_H_MAP_ERR] + load_err + dummy;
  return (int)fail;
}
