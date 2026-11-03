// Generated register defines for mage

#ifndef _MAGE_REG_DEFS_
#define _MAGE_REG_DEFS_

#ifdef __cplusplus
extern "C" {
#endif
// Register width
#define MAGE_PARAM_REG_WIDTH 32

// MAGE-CGRA status
#define MAGE_STATUS_REG_OFFSET 0x0
#define MAGE_STATUS_START_BIT 0
#define MAGE_STATUS_DONE_BIT 1

// General Configuration Bits
#define MAGE_GEN_CFG_REG_OFFSET 0x4
#define MAGE_GEN_CFG_II_MASK 0xf
#define MAGE_GEN_CFG_II_OFFSET 0
#define MAGE_GEN_CFG_II_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_GEN_CFG_II_MASK, .index = MAGE_GEN_CFG_II_OFFSET })
#define MAGE_GEN_CFG_S_N_T_AGU_BIT 4
#define MAGE_GEN_CFG_S_N_T_PEA_BIT 5
#define MAGE_GEN_CFG_S_N_T_PEA_SEL_OUT_REGS_BIT 6
#define MAGE_GEN_CFG_S_N_T_LOAD_STREAM_BIT 7
#define MAGE_GEN_CFG_S_N_T_STREAM_STREAM_BIT 8

// Initial Loop Bounds for Hardware Loops
#define MAGE_ILB_HWL_REG_OFFSET 0x8
#define MAGE_ILB_HWL_ILB_0_MASK 0xff
#define MAGE_ILB_HWL_ILB_0_OFFSET 0
#define MAGE_ILB_HWL_ILB_0_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_ILB_HWL_ILB_0_MASK, .index = MAGE_ILB_HWL_ILB_0_OFFSET })
#define MAGE_ILB_HWL_ILB_1_MASK 0xff
#define MAGE_ILB_HWL_ILB_1_OFFSET 8
#define MAGE_ILB_HWL_ILB_1_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_ILB_HWL_ILB_1_MASK, .index = MAGE_ILB_HWL_ILB_1_OFFSET })
#define MAGE_ILB_HWL_ILB_2_MASK 0xff
#define MAGE_ILB_HWL_ILB_2_OFFSET 16
#define MAGE_ILB_HWL_ILB_2_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_ILB_HWL_ILB_2_MASK, .index = MAGE_ILB_HWL_ILB_2_OFFSET })
#define MAGE_ILB_HWL_ILB_3_MASK 0xff
#define MAGE_ILB_HWL_ILB_3_OFFSET 24
#define MAGE_ILB_HWL_ILB_3_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_ILB_HWL_ILB_3_MASK, .index = MAGE_ILB_HWL_ILB_3_OFFSET })

// Interleaving Block Size and CPU XOR Mode
#define MAGE_BLOCK_SIZE_REG_OFFSET 0xc
#define MAGE_BLOCK_SIZE_BS_MASK 0x3
#define MAGE_BLOCK_SIZE_BS_OFFSET 0
#define MAGE_BLOCK_SIZE_BS_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_BLOCK_SIZE_BS_MASK, .index = MAGE_BLOCK_SIZE_BS_OFFSET })
#define MAGE_BLOCK_SIZE_CPU_XOR_MODE_BIT 2

// Final Loop Bounds for Hardware Loops
#define MAGE_FLB_HWL_REG_OFFSET 0x10
#define MAGE_FLB_HWL_FLB_0_MASK 0xff
#define MAGE_FLB_HWL_FLB_0_OFFSET 0
#define MAGE_FLB_HWL_FLB_0_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_FLB_HWL_FLB_0_MASK, .index = MAGE_FLB_HWL_FLB_0_OFFSET })
#define MAGE_FLB_HWL_FLB_1_MASK 0xff
#define MAGE_FLB_HWL_FLB_1_OFFSET 8
#define MAGE_FLB_HWL_FLB_1_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_FLB_HWL_FLB_1_MASK, .index = MAGE_FLB_HWL_FLB_1_OFFSET })
#define MAGE_FLB_HWL_FLB_2_MASK 0xff
#define MAGE_FLB_HWL_FLB_2_OFFSET 16
#define MAGE_FLB_HWL_FLB_2_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_FLB_HWL_FLB_2_MASK, .index = MAGE_FLB_HWL_FLB_2_OFFSET })
#define MAGE_FLB_HWL_FLB_3_MASK 0xff
#define MAGE_FLB_HWL_FLB_3_OFFSET 24
#define MAGE_FLB_HWL_FLB_3_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_FLB_HWL_FLB_3_MASK, .index = MAGE_FLB_HWL_FLB_3_OFFSET })

// Increments for Hardware Loops
#define MAGE_INC_HWL_REG_OFFSET 0x14
#define MAGE_INC_HWL_INC_0_MASK 0xff
#define MAGE_INC_HWL_INC_0_OFFSET 0
#define MAGE_INC_HWL_INC_0_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_INC_HWL_INC_0_MASK, .index = MAGE_INC_HWL_INC_0_OFFSET })
#define MAGE_INC_HWL_INC_1_MASK 0xff
#define MAGE_INC_HWL_INC_1_OFFSET 8
#define MAGE_INC_HWL_INC_1_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_INC_HWL_INC_1_MASK, .index = MAGE_INC_HWL_INC_1_OFFSET })
#define MAGE_INC_HWL_INC_2_MASK 0xff
#define MAGE_INC_HWL_INC_2_OFFSET 16
#define MAGE_INC_HWL_INC_2_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_INC_HWL_INC_2_MASK, .index = MAGE_INC_HWL_INC_2_OFFSET })
#define MAGE_INC_HWL_INC_3_MASK 0xff
#define MAGE_INC_HWL_INC_3_OFFSET 24
#define MAGE_INC_HWL_INC_3_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_INC_HWL_INC_3_MASK, .index = MAGE_INC_HWL_INC_3_OFFSET })

// Per-stream XOR addressing mode enable for NTT (1 bit per stream)
#define MAGE_STREAM_XOR_MODE_REG_OFFSET 0x18
#define MAGE_STREAM_XOR_MODE_STREAM_XOR_MODE_MASK 0x7
#define MAGE_STREAM_XOR_MODE_STREAM_XOR_MODE_OFFSET 0
#define MAGE_STREAM_XOR_MODE_STREAM_XOR_MODE_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STREAM_XOR_MODE_STREAM_XOR_MODE_MASK, .index = MAGE_STREAM_XOR_MODE_STREAM_XOR_MODE_OFFSET })

// Each bit controls the control mode of each pe, static or time-multiplexed
#define MAGE_PEA_CONTROL_SNT_REG_OFFSET 0x1c

// Configuration for AGEs strides (common parameters)
// Configuration for AGEs strides
#define MAGE_STRIDES_0_REG_OFFSET 0x20
#define MAGE_STRIDES_0_S0_0_MASK 0xff
#define MAGE_STRIDES_0_S0_0_OFFSET 0
#define MAGE_STRIDES_0_S0_0_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_0_S0_0_MASK, .index = MAGE_STRIDES_0_S0_0_OFFSET })
#define MAGE_STRIDES_0_S1_0_MASK 0xff
#define MAGE_STRIDES_0_S1_0_OFFSET 8
#define MAGE_STRIDES_0_S1_0_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_0_S1_0_MASK, .index = MAGE_STRIDES_0_S1_0_OFFSET })
#define MAGE_STRIDES_0_S2_0_MASK 0xff
#define MAGE_STRIDES_0_S2_0_OFFSET 16
#define MAGE_STRIDES_0_S2_0_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_0_S2_0_MASK, .index = MAGE_STRIDES_0_S2_0_OFFSET })
#define MAGE_STRIDES_0_S3_0_MASK 0xff
#define MAGE_STRIDES_0_S3_0_OFFSET 24
#define MAGE_STRIDES_0_S3_0_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_0_S3_0_MASK, .index = MAGE_STRIDES_0_S3_0_OFFSET })

// Configuration for AGEs strides
#define MAGE_STRIDES_1_REG_OFFSET 0x24
#define MAGE_STRIDES_1_S0_1_MASK 0xff
#define MAGE_STRIDES_1_S0_1_OFFSET 0
#define MAGE_STRIDES_1_S0_1_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_1_S0_1_MASK, .index = MAGE_STRIDES_1_S0_1_OFFSET })
#define MAGE_STRIDES_1_S1_1_MASK 0xff
#define MAGE_STRIDES_1_S1_1_OFFSET 8
#define MAGE_STRIDES_1_S1_1_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_1_S1_1_MASK, .index = MAGE_STRIDES_1_S1_1_OFFSET })
#define MAGE_STRIDES_1_S2_1_MASK 0xff
#define MAGE_STRIDES_1_S2_1_OFFSET 16
#define MAGE_STRIDES_1_S2_1_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_1_S2_1_MASK, .index = MAGE_STRIDES_1_S2_1_OFFSET })
#define MAGE_STRIDES_1_S3_1_MASK 0xff
#define MAGE_STRIDES_1_S3_1_OFFSET 24
#define MAGE_STRIDES_1_S3_1_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_1_S3_1_MASK, .index = MAGE_STRIDES_1_S3_1_OFFSET })

// Configuration for AGEs strides
#define MAGE_STRIDES_2_REG_OFFSET 0x28
#define MAGE_STRIDES_2_S0_2_MASK 0xff
#define MAGE_STRIDES_2_S0_2_OFFSET 0
#define MAGE_STRIDES_2_S0_2_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_2_S0_2_MASK, .index = MAGE_STRIDES_2_S0_2_OFFSET })
#define MAGE_STRIDES_2_S1_2_MASK 0xff
#define MAGE_STRIDES_2_S1_2_OFFSET 8
#define MAGE_STRIDES_2_S1_2_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_2_S1_2_MASK, .index = MAGE_STRIDES_2_S1_2_OFFSET })
#define MAGE_STRIDES_2_S2_2_MASK 0xff
#define MAGE_STRIDES_2_S2_2_OFFSET 16
#define MAGE_STRIDES_2_S2_2_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_2_S2_2_MASK, .index = MAGE_STRIDES_2_S2_2_OFFSET })
#define MAGE_STRIDES_2_S3_2_MASK 0xff
#define MAGE_STRIDES_2_S3_2_OFFSET 24
#define MAGE_STRIDES_2_S3_2_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_2_S3_2_MASK, .index = MAGE_STRIDES_2_S3_2_OFFSET })

// Configuration for AGEs strides
#define MAGE_STRIDES_3_REG_OFFSET 0x2c
#define MAGE_STRIDES_3_S0_3_MASK 0xff
#define MAGE_STRIDES_3_S0_3_OFFSET 0
#define MAGE_STRIDES_3_S0_3_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_3_S0_3_MASK, .index = MAGE_STRIDES_3_S0_3_OFFSET })
#define MAGE_STRIDES_3_S1_3_MASK 0xff
#define MAGE_STRIDES_3_S1_3_OFFSET 8
#define MAGE_STRIDES_3_S1_3_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_3_S1_3_MASK, .index = MAGE_STRIDES_3_S1_3_OFFSET })
#define MAGE_STRIDES_3_S2_3_MASK 0xff
#define MAGE_STRIDES_3_S2_3_OFFSET 16
#define MAGE_STRIDES_3_S2_3_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_3_S2_3_MASK, .index = MAGE_STRIDES_3_S2_3_OFFSET })
#define MAGE_STRIDES_3_S3_3_MASK 0xff
#define MAGE_STRIDES_3_S3_3_OFFSET 24
#define MAGE_STRIDES_3_S3_3_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_3_S3_3_MASK, .index = MAGE_STRIDES_3_S3_3_OFFSET })

// Configuration for AGEs strides
#define MAGE_STRIDES_4_REG_OFFSET 0x30
#define MAGE_STRIDES_4_S0_4_MASK 0xff
#define MAGE_STRIDES_4_S0_4_OFFSET 0
#define MAGE_STRIDES_4_S0_4_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_4_S0_4_MASK, .index = MAGE_STRIDES_4_S0_4_OFFSET })
#define MAGE_STRIDES_4_S1_4_MASK 0xff
#define MAGE_STRIDES_4_S1_4_OFFSET 8
#define MAGE_STRIDES_4_S1_4_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_4_S1_4_MASK, .index = MAGE_STRIDES_4_S1_4_OFFSET })
#define MAGE_STRIDES_4_S2_4_MASK 0xff
#define MAGE_STRIDES_4_S2_4_OFFSET 16
#define MAGE_STRIDES_4_S2_4_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_4_S2_4_MASK, .index = MAGE_STRIDES_4_S2_4_OFFSET })
#define MAGE_STRIDES_4_S3_4_MASK 0xff
#define MAGE_STRIDES_4_S3_4_OFFSET 24
#define MAGE_STRIDES_4_S3_4_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_STRIDES_4_S3_4_MASK, .index = MAGE_STRIDES_4_S3_4_OFFSET })

// Per-IV addressing mode selection for AGEs strides: 0 = linear (Si * i), 1
// = tiled ((i >> log2(Si)) * (i % Si)), with Si constrained to be a power of
// two and the stride field holding log2(Si) in tiled mode (common
// parameters)
// Per-IV addressing mode selection for AGEs strides: 0 = linear (Si * i), 1
// = tiled ((i >> log2(Si)) * (i % Si)), with Si constrained to be a power of
// two and the stride field holding log2(Si) in tiled mode
#define MAGE_STRIDE_MODE_0_REG_OFFSET 0x34
#define MAGE_STRIDE_MODE_0_M0_0_BIT 0
#define MAGE_STRIDE_MODE_0_M1_0_BIT 1
#define MAGE_STRIDE_MODE_0_M2_0_BIT 2
#define MAGE_STRIDE_MODE_0_M3_0_BIT 3

// Per-IV addressing mode selection for AGEs strides: 0 = linear (Si * i), 1
// = tiled ((i >> log2(Si)) * (i % Si)), with Si constrained to be a power of
// two and the stride field holding log2(Si) in tiled mode
#define MAGE_STRIDE_MODE_1_REG_OFFSET 0x38
#define MAGE_STRIDE_MODE_1_M0_1_BIT 0
#define MAGE_STRIDE_MODE_1_M1_1_BIT 1
#define MAGE_STRIDE_MODE_1_M2_1_BIT 2
#define MAGE_STRIDE_MODE_1_M3_1_BIT 3

// Per-IV addressing mode selection for AGEs strides: 0 = linear (Si * i), 1
// = tiled ((i >> log2(Si)) * (i % Si)), with Si constrained to be a power of
// two and the stride field holding log2(Si) in tiled mode
#define MAGE_STRIDE_MODE_2_REG_OFFSET 0x3c
#define MAGE_STRIDE_MODE_2_M0_2_BIT 0
#define MAGE_STRIDE_MODE_2_M1_2_BIT 1
#define MAGE_STRIDE_MODE_2_M2_2_BIT 2
#define MAGE_STRIDE_MODE_2_M3_2_BIT 3

// Per-IV addressing mode selection for AGEs strides: 0 = linear (Si * i), 1
// = tiled ((i >> log2(Si)) * (i % Si)), with Si constrained to be a power of
// two and the stride field holding log2(Si) in tiled mode
#define MAGE_STRIDE_MODE_3_REG_OFFSET 0x40
#define MAGE_STRIDE_MODE_3_M0_3_BIT 0
#define MAGE_STRIDE_MODE_3_M1_3_BIT 1
#define MAGE_STRIDE_MODE_3_M2_3_BIT 2
#define MAGE_STRIDE_MODE_3_M3_3_BIT 3

// Per-IV addressing mode selection for AGEs strides: 0 = linear (Si * i), 1
// = tiled ((i >> log2(Si)) * (i % Si)), with Si constrained to be a power of
// two and the stride field holding log2(Si) in tiled mode
#define MAGE_STRIDE_MODE_4_REG_OFFSET 0x44
#define MAGE_STRIDE_MODE_4_M0_4_BIT 0
#define MAGE_STRIDE_MODE_4_M1_4_BIT 1
#define MAGE_STRIDE_MODE_4_M2_4_BIT 2
#define MAGE_STRIDE_MODE_4_M3_4_BIT 3

// Configuration for AGEs accumulation slection for hwlp rf
#define MAGE_ACC_HWLP_SEL_0_REG_OFFSET 0x48
#define MAGE_ACC_HWLP_SEL_0_S0_MASK 0xf
#define MAGE_ACC_HWLP_SEL_0_S0_OFFSET 0
#define MAGE_ACC_HWLP_SEL_0_S0_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_ACC_HWLP_SEL_0_S0_MASK, .index = MAGE_ACC_HWLP_SEL_0_S0_OFFSET })
#define MAGE_ACC_HWLP_SEL_0_S1_MASK 0xf
#define MAGE_ACC_HWLP_SEL_0_S1_OFFSET 4
#define MAGE_ACC_HWLP_SEL_0_S1_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_ACC_HWLP_SEL_0_S1_MASK, .index = MAGE_ACC_HWLP_SEL_0_S1_OFFSET })
#define MAGE_ACC_HWLP_SEL_0_S2_MASK 0xf
#define MAGE_ACC_HWLP_SEL_0_S2_OFFSET 8
#define MAGE_ACC_HWLP_SEL_0_S2_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_ACC_HWLP_SEL_0_S2_MASK, .index = MAGE_ACC_HWLP_SEL_0_S2_OFFSET })
#define MAGE_ACC_HWLP_SEL_0_S3_MASK 0xf
#define MAGE_ACC_HWLP_SEL_0_S3_OFFSET 12
#define MAGE_ACC_HWLP_SEL_0_S3_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_ACC_HWLP_SEL_0_S3_MASK, .index = MAGE_ACC_HWLP_SEL_0_S3_OFFSET })
#define MAGE_ACC_HWLP_SEL_0_S4_MASK 0xf
#define MAGE_ACC_HWLP_SEL_0_S4_OFFSET 16
#define MAGE_ACC_HWLP_SEL_0_S4_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_ACC_HWLP_SEL_0_S4_MASK, .index = MAGE_ACC_HWLP_SEL_0_S4_OFFSET })
#define MAGE_ACC_HWLP_SEL_0_S5_MASK 0xf
#define MAGE_ACC_HWLP_SEL_0_S5_OFFSET 20
#define MAGE_ACC_HWLP_SEL_0_S5_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_ACC_HWLP_SEL_0_S5_MASK, .index = MAGE_ACC_HWLP_SEL_0_S5_OFFSET })
#define MAGE_ACC_HWLP_SEL_0_S6_MASK 0xf
#define MAGE_ACC_HWLP_SEL_0_S6_OFFSET 24
#define MAGE_ACC_HWLP_SEL_0_S6_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_ACC_HWLP_SEL_0_S6_MASK, .index = MAGE_ACC_HWLP_SEL_0_S6_OFFSET })
#define MAGE_ACC_HWLP_SEL_0_S7_MASK 0xf
#define MAGE_ACC_HWLP_SEL_0_S7_OFFSET 28
#define MAGE_ACC_HWLP_SEL_0_S7_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_ACC_HWLP_SEL_0_S7_MASK, .index = MAGE_ACC_HWLP_SEL_0_S7_OFFSET })

// Length of Prologue, Kernel and Epilogue execution stage, and number of
// times for Kernel to be repeated
#define MAGE_PKE_REG_OFFSET 0x4c
#define MAGE_PKE_LEN_P_MASK 0xf
#define MAGE_PKE_LEN_P_OFFSET 0
#define MAGE_PKE_LEN_P_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_PKE_LEN_P_MASK, .index = MAGE_PKE_LEN_P_OFFSET })
#define MAGE_PKE_LEN_K_MASK 0xf
#define MAGE_PKE_LEN_K_OFFSET 4
#define MAGE_PKE_LEN_K_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_PKE_LEN_K_MASK, .index = MAGE_PKE_LEN_K_OFFSET })
#define MAGE_PKE_LEN_E_MASK 0xf
#define MAGE_PKE_LEN_E_OFFSET 8
#define MAGE_PKE_LEN_E_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_PKE_LEN_E_MASK, .index = MAGE_PKE_LEN_E_OFFSET })
#define MAGE_PKE_LEN_DFG_MASK 0xf
#define MAGE_PKE_LEN_DFG_OFFSET 12
#define MAGE_PKE_LEN_DFG_FIELD \
  ((bitfield_field32_t) { .mask = MAGE_PKE_LEN_DFG_MASK, .index = MAGE_PKE_LEN_DFG_OFFSET })

// Configuration for MAGE-CGRA PE 00 (common parameters)
#define MAGE_CFG_PE_00_CFG_PE_00_FIELD_WIDTH 32
#define MAGE_CFG_PE_00_CFG_PE_00_FIELDS_PER_REG 1
#define MAGE_CFG_PE_00_MULTIREG_COUNT 8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_00_0_REG_OFFSET 0x50

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_00_1_REG_OFFSET 0x54

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_00_2_REG_OFFSET 0x58

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_00_3_REG_OFFSET 0x5c

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_00_4_REG_OFFSET 0x60

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_00_5_REG_OFFSET 0x64

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_00_6_REG_OFFSET 0x68

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_00_7_REG_OFFSET 0x6c

// Configuration for MAGE-CGRA PE 00 (common parameters)
#define MAGE_CFG_PE_01_CFG_PE_01_FIELD_WIDTH 32
#define MAGE_CFG_PE_01_CFG_PE_01_FIELDS_PER_REG 1
#define MAGE_CFG_PE_01_MULTIREG_COUNT 8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_01_0_REG_OFFSET 0x70

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_01_1_REG_OFFSET 0x74

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_01_2_REG_OFFSET 0x78

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_01_3_REG_OFFSET 0x7c

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_01_4_REG_OFFSET 0x80

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_01_5_REG_OFFSET 0x84

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_01_6_REG_OFFSET 0x88

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_01_7_REG_OFFSET 0x8c

// Configuration for MAGE-CGRA PE 00 (common parameters)
#define MAGE_CFG_PE_02_CFG_PE_02_FIELD_WIDTH 32
#define MAGE_CFG_PE_02_CFG_PE_02_FIELDS_PER_REG 1
#define MAGE_CFG_PE_02_MULTIREG_COUNT 8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_02_0_REG_OFFSET 0x90

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_02_1_REG_OFFSET 0x94

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_02_2_REG_OFFSET 0x98

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_02_3_REG_OFFSET 0x9c

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_02_4_REG_OFFSET 0xa0

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_02_5_REG_OFFSET 0xa4

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_02_6_REG_OFFSET 0xa8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_02_7_REG_OFFSET 0xac

// Configuration for MAGE-CGRA PE 00 (common parameters)
#define MAGE_CFG_PE_03_CFG_PE_03_FIELD_WIDTH 32
#define MAGE_CFG_PE_03_CFG_PE_03_FIELDS_PER_REG 1
#define MAGE_CFG_PE_03_MULTIREG_COUNT 8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_03_0_REG_OFFSET 0xb0

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_03_1_REG_OFFSET 0xb4

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_03_2_REG_OFFSET 0xb8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_03_3_REG_OFFSET 0xbc

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_03_4_REG_OFFSET 0xc0

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_03_5_REG_OFFSET 0xc4

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_03_6_REG_OFFSET 0xc8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_03_7_REG_OFFSET 0xcc

// Configuration for MAGE-CGRA PE 00 (common parameters)
#define MAGE_CFG_PE_10_CFG_PE_10_FIELD_WIDTH 32
#define MAGE_CFG_PE_10_CFG_PE_10_FIELDS_PER_REG 1
#define MAGE_CFG_PE_10_MULTIREG_COUNT 8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_10_0_REG_OFFSET 0xd0

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_10_1_REG_OFFSET 0xd4

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_10_2_REG_OFFSET 0xd8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_10_3_REG_OFFSET 0xdc

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_10_4_REG_OFFSET 0xe0

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_10_5_REG_OFFSET 0xe4

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_10_6_REG_OFFSET 0xe8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_10_7_REG_OFFSET 0xec

// Configuration for MAGE-CGRA PE 00 (common parameters)
#define MAGE_CFG_PE_11_CFG_PE_11_FIELD_WIDTH 32
#define MAGE_CFG_PE_11_CFG_PE_11_FIELDS_PER_REG 1
#define MAGE_CFG_PE_11_MULTIREG_COUNT 8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_11_0_REG_OFFSET 0xf0

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_11_1_REG_OFFSET 0xf4

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_11_2_REG_OFFSET 0xf8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_11_3_REG_OFFSET 0xfc

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_11_4_REG_OFFSET 0x100

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_11_5_REG_OFFSET 0x104

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_11_6_REG_OFFSET 0x108

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_11_7_REG_OFFSET 0x10c

// Configuration for MAGE-CGRA PE 00 (common parameters)
#define MAGE_CFG_PE_12_CFG_PE_12_FIELD_WIDTH 32
#define MAGE_CFG_PE_12_CFG_PE_12_FIELDS_PER_REG 1
#define MAGE_CFG_PE_12_MULTIREG_COUNT 8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_12_0_REG_OFFSET 0x110

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_12_1_REG_OFFSET 0x114

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_12_2_REG_OFFSET 0x118

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_12_3_REG_OFFSET 0x11c

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_12_4_REG_OFFSET 0x120

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_12_5_REG_OFFSET 0x124

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_12_6_REG_OFFSET 0x128

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_12_7_REG_OFFSET 0x12c

// Configuration for MAGE-CGRA PE 00 (common parameters)
#define MAGE_CFG_PE_13_CFG_PE_13_FIELD_WIDTH 32
#define MAGE_CFG_PE_13_CFG_PE_13_FIELDS_PER_REG 1
#define MAGE_CFG_PE_13_MULTIREG_COUNT 8

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_13_0_REG_OFFSET 0x130

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_13_1_REG_OFFSET 0x134

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_13_2_REG_OFFSET 0x138

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_13_3_REG_OFFSET 0x13c

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_13_4_REG_OFFSET 0x140

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_13_5_REG_OFFSET 0x144

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_13_6_REG_OFFSET 0x148

// Configuration for MAGE-CGRA PE 00
#define MAGE_CFG_PE_13_7_REG_OFFSET 0x14c

// Selector for output of MAGE PEA Rows (common parameters)
#define MAGE_OUT_PEA_SEL_OUT_PEA_SEL_FIELD_WIDTH 32
#define MAGE_OUT_PEA_SEL_OUT_PEA_SEL_FIELDS_PER_REG 1
#define MAGE_OUT_PEA_SEL_MULTIREG_COUNT 2

// Selector for output of MAGE PEA Rows
#define MAGE_OUT_PEA_SEL_0_REG_OFFSET 0x150

// Selector for output of MAGE PEA Rows
#define MAGE_OUT_PEA_SEL_1_REG_OFFSET 0x154

// Selector of Load AGE for PE_GROUP i and PE_ID j (common parameters)
#define MAGE_LOAD_AGE_SEL_LOAD_AGE_SEL_FIELD_WIDTH 32
#define MAGE_LOAD_AGE_SEL_LOAD_AGE_SEL_FIELDS_PER_REG 1
#define MAGE_LOAD_AGE_SEL_MULTIREG_COUNT 3

// Selector of Load AGE for PE_GROUP i and PE_ID j
#define MAGE_LOAD_AGE_SEL_0_REG_OFFSET 0x158

// Selector of Load AGE for PE_GROUP i and PE_ID j
#define MAGE_LOAD_AGE_SEL_1_REG_OFFSET 0x15c

// Selector of Load AGE for PE_GROUP i and PE_ID j
#define MAGE_LOAD_AGE_SEL_2_REG_OFFSET 0x160

// Selector of which (PE_GROUP i and PE_ID j) to connect to (BANK_GROUP i and
// BANK_ID j) (common parameters)
#define MAGE_PEA_DMEM_SEL_PEA_DMEM_SEL_FIELD_WIDTH 32
#define MAGE_PEA_DMEM_SEL_PEA_DMEM_SEL_FIELDS_PER_REG 1
#define MAGE_PEA_DMEM_SEL_MULTIREG_COUNT 3

// Selector of which (PE_GROUP i and PE_ID j) to connect to (BANK_GROUP i and
// BANK_ID j)
#define MAGE_PEA_DMEM_SEL_0_REG_OFFSET 0x164

// Selector of which (PE_GROUP i and PE_ID j) to connect to (BANK_GROUP i and
// BANK_ID j)
#define MAGE_PEA_DMEM_SEL_1_REG_OFFSET 0x168

// Selector of which (PE_GROUP i and PE_ID j) to connect to (BANK_GROUP i and
// BANK_ID j)
#define MAGE_PEA_DMEM_SEL_2_REG_OFFSET 0x16c

// Configuration for AGE 0 (common parameters)
#define MAGE_CFG_MAGE_AGE_0_AGE_INST_FIELD_WIDTH 32
#define MAGE_CFG_MAGE_AGE_0_AGE_INST_FIELDS_PER_REG 1
#define MAGE_CFG_MAGE_AGE_0_MULTIREG_COUNT 8

// Configuration for AGE 0
#define MAGE_CFG_MAGE_AGE_0_0_REG_OFFSET 0x170

// Configuration for AGE 0
#define MAGE_CFG_MAGE_AGE_0_1_REG_OFFSET 0x174

// Configuration for AGE 0
#define MAGE_CFG_MAGE_AGE_0_2_REG_OFFSET 0x178

// Configuration for AGE 0
#define MAGE_CFG_MAGE_AGE_0_3_REG_OFFSET 0x17c

// Configuration for AGE 0
#define MAGE_CFG_MAGE_AGE_0_4_REG_OFFSET 0x180

// Configuration for AGE 0
#define MAGE_CFG_MAGE_AGE_0_5_REG_OFFSET 0x184

// Configuration for AGE 0
#define MAGE_CFG_MAGE_AGE_0_6_REG_OFFSET 0x188

// Configuration for AGE 0
#define MAGE_CFG_MAGE_AGE_0_7_REG_OFFSET 0x18c

// Configuration for AGE 1 (common parameters)
#define MAGE_CFG_MAGE_AGE_1_AGE_INST_FIELD_WIDTH 32
#define MAGE_CFG_MAGE_AGE_1_AGE_INST_FIELDS_PER_REG 1
#define MAGE_CFG_MAGE_AGE_1_MULTIREG_COUNT 8

// Configuration for AGE 1
#define MAGE_CFG_MAGE_AGE_1_0_REG_OFFSET 0x190

// Configuration for AGE 1
#define MAGE_CFG_MAGE_AGE_1_1_REG_OFFSET 0x194

// Configuration for AGE 1
#define MAGE_CFG_MAGE_AGE_1_2_REG_OFFSET 0x198

// Configuration for AGE 1
#define MAGE_CFG_MAGE_AGE_1_3_REG_OFFSET 0x19c

// Configuration for AGE 1
#define MAGE_CFG_MAGE_AGE_1_4_REG_OFFSET 0x1a0

// Configuration for AGE 1
#define MAGE_CFG_MAGE_AGE_1_5_REG_OFFSET 0x1a4

// Configuration for AGE 1
#define MAGE_CFG_MAGE_AGE_1_6_REG_OFFSET 0x1a8

// Configuration for AGE 1
#define MAGE_CFG_MAGE_AGE_1_7_REG_OFFSET 0x1ac

// Configuration for AGE 2 (common parameters)
#define MAGE_CFG_MAGE_AGE_2_AGE_INST_FIELD_WIDTH 32
#define MAGE_CFG_MAGE_AGE_2_AGE_INST_FIELDS_PER_REG 1
#define MAGE_CFG_MAGE_AGE_2_MULTIREG_COUNT 8

// Configuration for AGE 2
#define MAGE_CFG_MAGE_AGE_2_0_REG_OFFSET 0x1b0

// Configuration for AGE 2
#define MAGE_CFG_MAGE_AGE_2_1_REG_OFFSET 0x1b4

// Configuration for AGE 2
#define MAGE_CFG_MAGE_AGE_2_2_REG_OFFSET 0x1b8

// Configuration for AGE 2
#define MAGE_CFG_MAGE_AGE_2_3_REG_OFFSET 0x1bc

// Configuration for AGE 2
#define MAGE_CFG_MAGE_AGE_2_4_REG_OFFSET 0x1c0

// Configuration for AGE 2
#define MAGE_CFG_MAGE_AGE_2_5_REG_OFFSET 0x1c4

// Configuration for AGE 2
#define MAGE_CFG_MAGE_AGE_2_6_REG_OFFSET 0x1c8

// Configuration for AGE 2
#define MAGE_CFG_MAGE_AGE_2_7_REG_OFFSET 0x1cc

// Configuration for AGE 3 (common parameters)
#define MAGE_CFG_MAGE_AGE_3_AGE_INST_FIELD_WIDTH 32
#define MAGE_CFG_MAGE_AGE_3_AGE_INST_FIELDS_PER_REG 1
#define MAGE_CFG_MAGE_AGE_3_MULTIREG_COUNT 8

// Configuration for AGE 3
#define MAGE_CFG_MAGE_AGE_3_0_REG_OFFSET 0x1d0

// Configuration for AGE 3
#define MAGE_CFG_MAGE_AGE_3_1_REG_OFFSET 0x1d4

// Configuration for AGE 3
#define MAGE_CFG_MAGE_AGE_3_2_REG_OFFSET 0x1d8

// Configuration for AGE 3
#define MAGE_CFG_MAGE_AGE_3_3_REG_OFFSET 0x1dc

// Configuration for AGE 3
#define MAGE_CFG_MAGE_AGE_3_4_REG_OFFSET 0x1e0

// Configuration for AGE 3
#define MAGE_CFG_MAGE_AGE_3_5_REG_OFFSET 0x1e4

// Configuration for AGE 3
#define MAGE_CFG_MAGE_AGE_3_6_REG_OFFSET 0x1e8

// Configuration for AGE 3
#define MAGE_CFG_MAGE_AGE_3_7_REG_OFFSET 0x1ec

// Configuration for AGE 4 (common parameters)
#define MAGE_CFG_MAGE_AGE_4_AGE_INST_FIELD_WIDTH 32
#define MAGE_CFG_MAGE_AGE_4_AGE_INST_FIELDS_PER_REG 1
#define MAGE_CFG_MAGE_AGE_4_MULTIREG_COUNT 8

// Configuration for AGE 4
#define MAGE_CFG_MAGE_AGE_4_0_REG_OFFSET 0x1f0

// Configuration for AGE 4
#define MAGE_CFG_MAGE_AGE_4_1_REG_OFFSET 0x1f4

// Configuration for AGE 4
#define MAGE_CFG_MAGE_AGE_4_2_REG_OFFSET 0x1f8

// Configuration for AGE 4
#define MAGE_CFG_MAGE_AGE_4_3_REG_OFFSET 0x1fc

// Configuration for AGE 4
#define MAGE_CFG_MAGE_AGE_4_4_REG_OFFSET 0x200

// Configuration for AGE 4
#define MAGE_CFG_MAGE_AGE_4_5_REG_OFFSET 0x204

// Configuration for AGE 4
#define MAGE_CFG_MAGE_AGE_4_6_REG_OFFSET 0x208

// Configuration for AGE 4
#define MAGE_CFG_MAGE_AGE_4_7_REG_OFFSET 0x20c

// PEs constants (common parameters)
#define MAGE_PEA_CONSTANTS_CONSTANT_FIELD_WIDTH 32
#define MAGE_PEA_CONSTANTS_CONSTANT_FIELDS_PER_REG 1
#define MAGE_PEA_CONSTANTS_MULTIREG_COUNT 8

// PEs constants
#define MAGE_PEA_CONSTANTS_0_REG_OFFSET 0x210

// PEs constants
#define MAGE_PEA_CONSTANTS_1_REG_OFFSET 0x214

// PEs constants
#define MAGE_PEA_CONSTANTS_2_REG_OFFSET 0x218

// PEs constants
#define MAGE_PEA_CONSTANTS_3_REG_OFFSET 0x21c

// PEs constants
#define MAGE_PEA_CONSTANTS_4_REG_OFFSET 0x220

// PEs constants
#define MAGE_PEA_CONSTANTS_5_REG_OFFSET 0x224

// PEs constants
#define MAGE_PEA_CONSTANTS_6_REG_OFFSET 0x228

// PEs constants
#define MAGE_PEA_CONSTANTS_7_REG_OFFSET 0x22c

#ifdef __cplusplus
}  // extern "C"
#endif
#endif  // _MAGE_REG_DEFS_
// End generated register defines for mage