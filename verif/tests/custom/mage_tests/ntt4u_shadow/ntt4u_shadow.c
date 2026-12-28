// Copyright 2026 Politecnico di Torino.
// Solderpad Hardware License, Version 2.1, see LICENSE.md for details.
// SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
//
// File: ntt4u_shadow.c
// Description: Full 8-stage Radix-2 NTT verification + pipelined benchmark
//              on Mage CGRA (U = 4, 20 SpM banks) using zero-copy ping-pong
//              shadow CSRs, PULP iDMA full-image CSR bursts, and CVA6 PLIC
//              IRQ 8 interrupts to overlap Stage k+1 CSR programming with
//              Stage k execution.

// MAGE_CFG_HJSON = ips/Mage-and-Rogue/config/dae/cfg_ntt_4u_3stream.hjson

#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>

#include "mage.h"
#include "mage_cva6.h"
#include "mage_regs.h"
#include "idma_cva6.h"

#include "encoding.h"

#define NUM_PERF_PHASES 19

typedef enum {
  PHASE_INIT_SPM_WRITE      = 0,
  PHASE_CFG_STAGE_INDEP     = 1,
  PHASE_CFG_STAGE_DEP       = 2,
  PHASE_EXEC_HW             = 3,
  PHASE_FINAL_SPM_READ      = 18
} perf_phase_t;

typedef struct {
  uint32_t cycles;
  uint32_t instr;
} phase_metric_t;

static phase_metric_t perf_data[NUM_PERF_PHASES];
static uint32_t start_instret;

#define PERF_START() do { \
  write_csr(mcycle, 0); \
  start_instret = (uint32_t)read_csr(minstret); \
} while (0)

#define PERF_STOP(p) do { \
  perf_data[p].cycles = (uint32_t)read_csr(mcycle); \
  perf_data[p].instr  = (uint32_t)read_csr(minstret) - start_instret; \
} while (0)

#define PERF_MAGIC 0x50455246U // 'PERF'

#define DRAM_BASE             ((volatile uint32_t *)(0x80000000UL))
// Untouched high DRAM region avoids stale D-cache lines on HPDCACHE_WT when iDMA writes back
#define DMA_OUT_DRAM_ADDR     0x80200000UL
#define N                     256U
#define Q_VAL                 8380417U  // Modulus q
#define QINV_VAL              58728449U // q^(-1) mod 2^32
#define N_UNITS               4U        // 4 Computing Units

// CVA6 PLIC registers (Mage mage_intr_o -> ariane_peripherals.irq_sources[7] -> PLIC source ID 8)
#define PLIC_BASE             0x0C000000UL
#define PLIC_MAGE_IRQ_ID      8U
#define PLIC_PRIO(id)         (*(volatile uint32_t *)(PLIC_BASE + 4UL * (uintptr_t)(id)))
#define PLIC_ENABLE_M         (*(volatile uint32_t *)(PLIC_BASE + 0x2000UL))
#define PLIC_THRESHOLD_M      (*(volatile uint32_t *)(PLIC_BASE + 0x200000UL))
#define PLIC_CLAIM_COMPLETE_M (*(volatile uint32_t *)(PLIC_BASE + 0x200004UL))

#define MCAUSE_M_EXT_IRQ      0x8000000BUL

#define IMG_SET(img, off, val) ((img)[MAGE_DMA_CSR_WORD_IDX(off)] = (val))

/* Twiddle factors from official CRYSTALS-Dilithium repository */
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

int32_t montgomery_reduce(int64_t a);
void ntt(int32_t a[N]);
void buildZetasInterleaved(void);
void clearPongBanks(void);
uint32_t compareOutputs(const volatile int32_t *hw, const int32_t *gold, uint32_t len);
void buildAllStageImages(void);

static int32_t vec_in[N] __attribute__((aligned(64)));
static int32_t gold_out[N];
static int32_t zetas_interleaved[N_UNITS * N] __attribute__((aligned(64)));
static uint32_t stage_cfg[8][MAGE_DMA_CSR_NUM_REGS] __attribute__((aligned(64)));

static volatile uint32_t stages_done = 0U;
static volatile uint32_t next_stage_to_launch = 0U;

uintptr_t handle_trap(uintptr_t cause, uintptr_t epc, uintptr_t regs[32]) {
  (void)regs;
  if (cause == MCAUSE_M_EXT_IRQ) {
    uint32_t irq_id = PLIC_CLAIM_COMPLETE_M;
    if (irq_id == PLIC_MAGE_IRQ_ID) {
      REG_SHADOW_CTRL = (1U << MAGE_SHADOW_CTRL_IRQ_ACK_BIT);
      asm volatile("fence rw, rw" ::: "memory");
      PLIC_CLAIM_COMPLETE_M = irq_id;
      stages_done = stages_done + 1U;
      if (next_stage_to_launch < 8U) {
        uint32_t s = next_stage_to_launch;
        next_stage_to_launch = s + 1U;
        idma_memcpy_launch(
            (uint64_t)MAGE_DMA_CSR_BASE_ADDR,
            (uint64_t)(uintptr_t)stage_cfg[s],
            MAGE_DMA_CSR_SIZE_BYTES,
            0U);
      }
    } else if (irq_id != 0U) {
      PLIC_CLAIM_COMPLETE_M = irq_id;
    }
    return epc;
  }
  DRAM_BASE[0] = 0xBAD00000U | (uint32_t)(cause & 0xFFFFU);
  return epc + 4U;
}

int main(void) {
  clear_csr(mcountinhibit, 1);

  for (uint32_t i = 0; i < N; i++) {
    vec_in[i] = (int32_t)(i * 17U) - 123;
    gold_out[i] = vec_in[i];
  }
  ntt(gold_out);

  buildAllStageImages();
  buildZetasInterleaved();

  // Initialize PLIC for Mage interrupt (one-time SoC boot init, outside timing)
  PLIC_PRIO(PLIC_MAGE_IRQ_ID) = 1U;
  PLIC_ENABLE_M               = (1U << PLIC_MAGE_IRQ_ID);
  PLIC_THRESHOLD_M            = 0U;
  set_csr(mie, MIP_MEIP);
  clear_csr(mstatus, MSTATUS_MIE);

  // Clean hardware reset state & debug sentinel on Pong banks (outside timing)
  REG_SHADOW_CTRL = 0x00000000U;
  REG_BLOCK_SIZE  = 0x00000000U;
  clearPongBanks();
  mage_perf_reset();

  uint64_t zeta_src_addr = (uint64_t)(uintptr_t)zetas_interleaved;
  uint64_t zeta_dst_addr = (uint64_t)MAGE_BANK_ADDR(16);
  uint64_t src_addr      = (uint64_t)(uintptr_t)vec_in;
  uint64_t spm_addr      = (uint64_t)MAGE_DATA_BASE;
  uint64_t dst_addr      = (uint64_t)DMA_OUT_DRAM_ADDR;

  // Phase 1: Stage-independent configuration (XOR/interleaved SpM mode on Bank 0 + shadow CSRs)
  PERF_START();
  REG_STREAM_XOR_MODE = (1U << 1) | (1U << 0);
  REG_BLOCK_SIZE      = (1U << MAGE_BLOCK_SIZE_CPU_XOR_MODE_BIT) | 3U;
  mage_shadow_enable(0U);
  PERF_STOP(PHASE_CFG_STAGE_INDEP);

  // Phase 0: Initial SpM write (interleaved zetas into Banks 16..19 + vec_in into Ping) via iDMA
  PERF_START();
  idma_memcpy_launch(zeta_dst_addr, zeta_src_addr, N_UNITS * N * sizeof(uint32_t), 0U);
  uint32_t tid_spm = idma_memcpy_launch(spm_addr, src_addr, N * sizeof(uint32_t), 0U);
  idma_wait(tid_spm);
  PERF_STOP(PHASE_INIT_SPM_WRITE);

  // Phases 2 & 3: Overlapped 8-stage execution split via hardware EXEC_CYCLE_CNT
  PERF_START();
  stages_done          = 0U;
  next_stage_to_launch = 2U;
  uint32_t tid0 = idma_memcpy_launch(
      (uint64_t)MAGE_DMA_CSR_BASE_ADDR,
      (uint64_t)(uintptr_t)stage_cfg[0],
      MAGE_DMA_CSR_SIZE_BYTES,
      0U);
  idma_wait(tid0);
  idma_memcpy_launch(
      (uint64_t)MAGE_DMA_CSR_BASE_ADDR,
      (uint64_t)(uintptr_t)stage_cfg[1],
      MAGE_DMA_CSR_SIZE_BYTES,
      0U);
  while (1) {
    clear_csr(mstatus, MSTATUS_MIE);
    if (stages_done >= 8U) {
      break;
    }
    asm volatile("wfi");
    set_csr(mstatus, MSTATUS_MIE);
  }
  asm volatile("fence rw, rw" ::: "memory");
  uint32_t pipeline_cycles = (uint32_t)read_csr(mcycle);
  uint32_t pipeline_instr  = (uint32_t)read_csr(minstret) - start_instret;
  uint32_t hw_exec_cycles  = mage_perf_get_exec_cycles();
  perf_data[PHASE_EXEC_HW].cycles       = hw_exec_cycles;
  perf_data[PHASE_EXEC_HW].instr        = 0U;
  perf_data[PHASE_CFG_STAGE_DEP].cycles = (pipeline_cycles > hw_exec_cycles) ? (pipeline_cycles - hw_exec_cycles) : 0U;
  perf_data[PHASE_CFG_STAGE_DEP].instr  = pipeline_instr;

  // Phase 18: Final SpM sample readback via PULP iDMA
  PERF_START();
  idma_memcpy(dst_addr, spm_addr, N * sizeof(uint32_t));
  PERF_STOP(PHASE_FINAL_SPM_READ);

  mage_shadow_disable();

  volatile int32_t *hw_out = (volatile int32_t *)(uintptr_t)DMA_OUT_DRAM_ADDR;
  uint32_t total_errors = compareOutputs(hw_out, gold_out, N);
  if (stages_done != 8U) {
    total_errors += 1000U;
  }

  DRAM_BASE[0] = (total_errors == 0U) ? (0xCAFE0000U | N_UNITS) : 0xDEADBEEFU;
  DRAM_BASE[1] = total_errors;
  DRAM_BASE[2] = (uint32_t)hw_out[0];
  DRAM_BASE[3] = (uint32_t)gold_out[0];
  DRAM_BASE[4] = (uint32_t)hw_out[1];
  DRAM_BASE[5] = (uint32_t)gold_out[1];
  DRAM_BASE[6] = stages_done;
  DRAM_BASE[7] = hw_exec_cycles;

  DRAM_BASE[10] = PERF_MAGIC;
  for (int i = 0; i < NUM_PERF_PHASES; i++) {
    DRAM_BASE[12 + 2 * i]     = perf_data[i].cycles;
    DRAM_BASE[12 + 2 * i + 1] = perf_data[i].instr;
  }

  return (int)total_errors;
}

int32_t montgomery_reduce(int64_t a) {
  int32_t t;
  t = (int64_t)(int32_t)a * (int64_t)QINV_VAL;
  t = (a - (int64_t)t * (int64_t)Q_VAL) >> 32;
  return t;
}

void ntt(int32_t a[N]) {
  unsigned int len, start, j, k;
  int32_t zeta, t;

  k = 0;
  for (len = 128; len > 0; len >>= 1) {
    for (start = 0; start < N; start = j + len) {
      zeta = zetas[++k];
      for (j = start; j < start + len; ++j) {
        t = montgomery_reduce((int64_t)zeta * a[j + len]);
        a[j + len] = a[j] - t;
        a[j] = a[j] + t;
      }
    }
  }
}

void buildZetasInterleaved(void) {
  for (uint32_t i = 0; i < N; i++) {
    for (uint32_t cu = 0; cu < N_UNITS; cu++) {
      zetas_interleaved[N_UNITS * i + cu] = zetas[i];
    }
  }
  asm volatile("fence rw, rw" ::: "memory");
}

void clearPongBanks(void) {
  for (uint32_t b = 8; b < 16; b++) {
    volatile uint32_t *bank = MAGE_BANK(b);
    for (uint32_t i = 0; i < (N / 8U); i++) {
      bank[i] = 0x55AA55AAU;
    }
  }
  asm volatile("fence w, w" ::: "memory");
}

uint32_t compareOutputs(const volatile int32_t *hw, const int32_t *gold, uint32_t len) {
  uint32_t errs = 0;
  for (uint32_t i = 0; i < len; i++) {
    if (hw[i] != gold[i]) {
      errs++;
    }
  }
  return errs;
}

void buildAllStageImages(void) {
  uint32_t sel_val[2] = {0U, 0U};
  for (uint32_t s = 0; s < 20U; s++) {
    uint32_t rel_age = (s < 8U) ? s : (s < 16U) ? (s - 8U) : (s - 16U);
    uint32_t bit_pos = s * 3U;
    if (bit_pos < 32U) {
      sel_val[0] |= (rel_age << bit_pos);
      if (bit_pos + 3U > 32U) {
        sel_val[1] |= (rel_age >> (32U - bit_pos));
      }
    } else {
      sel_val[1] |= (rel_age << (bit_pos - 32U));
    }
  }

  for (uint32_t stage = 0; stage < 8U; stage++) {
    uint32_t *img = stage_cfg[stage];
    for (uint32_t w = 0; w < MAGE_DMA_CSR_NUM_REGS; w++) {
      img[w] = 0U;
    }

    IMG_SET(img, MAGE_GEN_CFG_REG_OFFSET,         (1U << 18) | 1U);
    IMG_SET(img, MAGE_ILB_HWL_REG_OFFSET,         0x00000000U);
    IMG_SET(img, MAGE_BLOCK_SIZE_REG_OFFSET,      (1U << MAGE_BLOCK_SIZE_CPU_XOR_MODE_BIT) | 3U);
    IMG_SET(img, MAGE_INC_HWL_REG_OFFSET,         0x01010101U);
    IMG_SET(img, MAGE_STREAM_XOR_MODE_REG_OFFSET, (1U << 1) | (1U << 0));
    IMG_SET(img, MAGE_ACC_HWLP_SEL_0_REG_OFFSET,  0x00000000U);
    IMG_SET(img, MAGE_ACC_HWLP_SEL_1_REG_OFFSET,  0x00000000U);
    IMG_SET(img, MAGE_ACC_HWLP_SEL_2_REG_OFFSET,  0x00000000U);
    IMG_SET(img, MAGE_LOAD_AGE_SEL_0_REG_OFFSET,  sel_val[0]);
    IMG_SET(img, MAGE_LOAD_AGE_SEL_1_REG_OFFSET,  sel_val[1]);
    IMG_SET(img, MAGE_PEA_DMEM_SEL_0_REG_OFFSET,  sel_val[0]);
    IMG_SET(img, MAGE_PEA_DMEM_SEL_1_REG_OFFSET,  sel_val[1]);
    IMG_SET(img, MAGE_OUT_PEA_SEL_REG_OFFSET,     0xFFFFFFFFU);

    for (uint32_t cu = 0; cu < N_UNITS; cu++) {
      IMG_SET(img, MAGE_PEA_CONSTANTS_0_REG_OFFSET + (((2U * cu) * MAGE_PEA_COLS + 1U) * 4U), QINV_VAL);
      IMG_SET(img, MAGE_PEA_CONSTANTS_0_REG_OFFSET + (((2U * cu) * MAGE_PEA_COLS + 2U) * 4U), Q_VAL);
    }

    for (uint32_t cu = 0; cu < N_UNITS; cu++) {
      uint32_t r0 = 2U * cu;
      uint32_t r1 = 2U * cu + 1U;
      IMG_SET(img, MAGE_CFG_PE_00_REG_OFFSET + ((r0 * MAGE_PEA_COLS + 1U) * 4U),
              MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_MUL,  MAGE_PE_MUX_SW,       MAGE_PE_MUX_CONST, 0, MAGE_D_PE_INPUT, 0, MAGE_PE_MUX_DOWN, MAGE_DELAY_DEPTH_1));
      IMG_SET(img, MAGE_CFG_PE_00_REG_OFFSET + ((r0 * MAGE_PEA_COLS + 2U) * 4U),
              MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_MULH, MAGE_PE_MUX_LEFT,     MAGE_PE_MUX_CONST, 0, MAGE_D_DELAY_OP, MAGE_D_LEFT, 0, MAGE_DELAY_DEPTH_1));
      IMG_SET(img, MAGE_CFG_PE_00_REG_OFFSET + ((r1 * MAGE_PEA_COLS + 2U) * 4U),
              MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_SUB,  MAGE_PE_MUX_DELAY_OP, MAGE_PE_MUX_UP,   MAGE_D_UP, MAGE_D_DELAY_OP, MAGE_D_LEFT, 0, MAGE_DELAY_DEPTH_1));
      IMG_SET(img, MAGE_CFG_PE_00_REG_OFFSET + ((r0 * MAGE_PEA_COLS + 3U) * 4U),
              MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_ADD,  MAGE_PE_MUX_DELAY_OP, MAGE_PE_MUX_SW,   MAGE_D_SW, MAGE_D_PE_OP_NONE, 0, 0, MAGE_DELAY_DEPTH_1));
      IMG_SET(img, MAGE_CFG_PE_00_REG_OFFSET + ((r1 * MAGE_PEA_COLS + 3U) * 4U),
              MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_SUB,  MAGE_PE_MUX_DELAY_OP, MAGE_PE_MUX_LEFT, MAGE_D_LEFT, MAGE_D_PE_OP_NONE, 0, 0, MAGE_DELAY_DEPTH_1));
    }

    uint32_t p = 7U - stage;
    uint32_t J = 1U << p;
    bool is_ping_load = ((stage & 1U) == 0U);

    uint32_t flb_reg;
    uint32_t s0, s1, z0, z1;
    uint32_t base_upper[N_UNITS], base_lower[N_UNITS], base_zeta[N_UNITS];

    if (p >= 2U) {
      uint32_t L0 = J / 4U;
      uint32_t L1 = 128U / J;
      flb_reg = ((L1 - 1U) << 8) | (L0 - 1U);
      s0 = 4U;
      s1 = (stage == 0U) ? 0U : (2U * J);
      z0 = 0U;
      z1 = 1U;
      for (uint32_t cu = 0; cu < N_UNITS; cu++) {
        base_upper[cu] = cu;
        base_lower[cu] = J + cu;
        base_zeta[cu]  = 1U << stage;
      }
    } else if (p == 1U) {
      flb_reg = 31U;
      s0 = 8U; s1 = 0U;
      z0 = 2U; z1 = 0U;
      base_upper[0] = 0U; base_lower[0] = 2U; base_zeta[0] = 64U;
      base_upper[1] = 1U; base_lower[1] = 3U; base_zeta[1] = 64U;
      base_upper[2] = 4U; base_lower[2] = 6U; base_zeta[2] = 65U;
      base_upper[3] = 5U; base_lower[3] = 7U; base_zeta[3] = 65U;
    } else {
      flb_reg = 31U;
      s0 = 8U; s1 = 0U;
      z0 = 4U; z1 = 0U;
      base_upper[0] = 0U; base_lower[0] = 1U; base_zeta[0] = 128U;
      base_upper[1] = 2U; base_lower[1] = 3U; base_zeta[1] = 129U;
      base_upper[2] = 4U; base_lower[2] = 5U; base_zeta[2] = 130U;
      base_upper[3] = 6U; base_lower[3] = 7U; base_zeta[3] = 131U;
    }

    IMG_SET(img, MAGE_FLB_HWL_REG_OFFSET, flb_reg);

    uint32_t ping_pong_stride = (s0 & 0xFFU) | ((s1 & 0xFFU) << 8);
    uint32_t zeta_stride      = (z0 & 0xFFU) | ((z1 & 0xFFU) << 8);
    for (uint32_t i = 0; i < 16U; i++) {
      IMG_SET(img, MAGE_STRIDES_0_REG_OFFSET + i * 4U, ping_pong_stride);
    }
    for (uint32_t i = 16U; i < 20U; i++) {
      IMG_SET(img, MAGE_STRIDES_0_REG_OFFSET + i * 4U, zeta_stride);
    }

    uint32_t n_banks_val = 3U;
    for (uint32_t cu = 0; cu < N_UNITS; cu++) {
      uint32_t load_u  = (1U << 31) | (base_upper[cu] << 15) | (1U << 13) | (n_banks_val << 7) | (4U << 4) | (0U << 0);
      uint32_t load_l  = (1U << 31) | (base_lower[cu] << 15) | (1U << 13) | (n_banks_val << 7) | (4U << 4) | (0U << 0);
      uint32_t store_u = (1U << 31) | (base_upper[cu] << 15) | (0U << 13) | (n_banks_val << 7) | (4U << 4) | (7U << 0);
      uint32_t store_l = (1U << 31) | (base_lower[cu] << 15) | (0U << 13) | (n_banks_val << 7) | (4U << 4) | (7U << 0);
      uint32_t load_z  = (1U << 31) | (base_zeta[cu]  << 15) | (1U << 13) | ((cu & 3U) << 9) | (0U << 7) | (4U << 4) | (0U << 0);

      if (is_ping_load) {
        IMG_SET(img, MAGE_CFG_MAGE_AGE_0_REG_OFFSET + (2U * cu) * 4U,           load_u);
        IMG_SET(img, MAGE_CFG_MAGE_AGE_0_REG_OFFSET + (2U * cu + 1U) * 4U,      load_l);
        IMG_SET(img, MAGE_CFG_MAGE_AGE_0_REG_OFFSET + (8U + 2U * cu) * 4U,      store_u);
        IMG_SET(img, MAGE_CFG_MAGE_AGE_0_REG_OFFSET + (8U + 2U * cu + 1U) * 4U, store_l);
      } else {
        IMG_SET(img, MAGE_CFG_MAGE_AGE_0_REG_OFFSET + (8U + 2U * cu) * 4U,      load_u);
        IMG_SET(img, MAGE_CFG_MAGE_AGE_0_REG_OFFSET + (8U + 2U * cu + 1U) * 4U, load_l);
        IMG_SET(img, MAGE_CFG_MAGE_AGE_0_REG_OFFSET + (2U * cu) * 4U,           store_u);
        IMG_SET(img, MAGE_CFG_MAGE_AGE_0_REG_OFFSET + (2U * cu + 1U) * 4U,      store_l);
      }
      IMG_SET(img, MAGE_CFG_MAGE_AGE_0_REG_OFFSET + (16U + cu) * 4U, load_z);
    }

    uint32_t mem_in_sample = is_ping_load ? MAGE_PE_MUX_MEM_IN_0 : MAGE_PE_MUX_MEM_IN_1;
    for (uint32_t cu = 0; cu < N_UNITS; cu++) {
      uint32_t r0 = 2U * cu;
      uint32_t r1 = 2U * cu + 1U;
      IMG_SET(img, MAGE_CFG_PE_00_REG_OFFSET + ((r0 * MAGE_PEA_COLS + 0U) * 4U),
              MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_NOP,  mem_in_sample, 0, 0, MAGE_D_PE_INPUT, 0, mem_in_sample, MAGE_DELAY_DEPTH_1));
      IMG_SET(img, MAGE_CFG_PE_00_REG_OFFSET + ((r1 * MAGE_PEA_COLS + 0U) * 4U),
              MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_MUL,  mem_in_sample, MAGE_PE_MUX_MEM_IN_2, 0, MAGE_D_DELAY_OP, MAGE_D_UP,   0, MAGE_DELAY_DEPTH_1));
      IMG_SET(img, MAGE_CFG_PE_00_REG_OFFSET + ((r1 * MAGE_PEA_COLS + 1U) * 4U),
              MAGE_BUILD_PE_CFG_EXT(MAGE_PE_OP_MULH, mem_in_sample, MAGE_PE_MUX_MEM_IN_2, 0, MAGE_D_DELAY_OP, MAGE_D_LEFT, 0, MAGE_DELAY_DEPTH_1));
    }

    IMG_SET(img, MAGE_STATUS_REG_OFFSET, (1U << MAGE_STATUS_START_BIT));
  }
  asm volatile("fence rw, rw" ::: "memory");
}
