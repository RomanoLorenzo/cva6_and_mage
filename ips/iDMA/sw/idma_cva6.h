// Copyright 2026 ETH Zurich, University of Bologna & Politecnico di Torino.
// SPDX-License-Identifier: SHL-0.51
//
// CVA6 SoC software driver for PULP iDMA (idma_cva6_top @ 0x6000_0000)

#ifndef IDMA_CVA6_H_
#define IDMA_CVA6_H_

#include <stdint.h>

#ifndef IDMA_BASE_ADDR
#define IDMA_BASE_ADDR 0x60000000UL
#endif

#define IDMA_REG32(off) (*(volatile uint32_t *)(IDMA_BASE_ADDR + (off)))

#define IDMA_SRC_ADDR_LO_OFFSET 0x00U
#define IDMA_SRC_ADDR_HI_OFFSET 0x04U
#define IDMA_DST_ADDR_LO_OFFSET 0x08U
#define IDMA_DST_ADDR_HI_OFFSET 0x0CU
#define IDMA_NUM_BYTES_OFFSET   0x10U
#define IDMA_CONF_OFFSET        0x18U
#define IDMA_NEXT_ID_OFFSET     0x20U
#define IDMA_DONE_ID_OFFSET     0x28U
#define IDMA_STATUS_OFFSET      0x30U

#define IDMA_CONF_DECOUPLE_AW   (1U << 0)
#define IDMA_CONF_DECOUPLE_RW   (1U << 1)

static inline uint32_t idma_memcpy_launch(uint64_t dst_addr, uint64_t src_addr,
                                          uint32_t num_bytes, uint32_t conf) {
    if (num_bytes == 0U) {
        return 0U;
    }
    __asm__ volatile("fence rw, rw" ::: "memory");
    IDMA_REG32(IDMA_SRC_ADDR_LO_OFFSET) = (uint32_t)(src_addr & 0xFFFFFFFFULL);
    IDMA_REG32(IDMA_SRC_ADDR_HI_OFFSET) = (uint32_t)(src_addr >> 32);
    IDMA_REG32(IDMA_DST_ADDR_LO_OFFSET) = (uint32_t)(dst_addr & 0xFFFFFFFFULL);
    IDMA_REG32(IDMA_DST_ADDR_HI_OFFSET) = (uint32_t)(dst_addr >> 32);
    IDMA_REG32(IDMA_NUM_BYTES_OFFSET)   = num_bytes;
    IDMA_REG32(IDMA_CONF_OFFSET)        = conf;
    __asm__ volatile("fence rw, rw" ::: "memory");

    uint32_t tid;
    do {
        tid = IDMA_REG32(IDMA_NEXT_ID_OFFSET);
    } while (tid == 0U);
    return tid;
}

static inline void idma_wait(uint32_t tid) {
    if (tid == 0U) {
        return;
    }
    while ((int32_t)(IDMA_REG32(IDMA_DONE_ID_OFFSET) - tid) < 0) {
    }
    while ((IDMA_REG32(IDMA_STATUS_OFFSET) & 0x1U) != 0U) {
    }
    __asm__ volatile("fence rw, rw" ::: "memory");
}

static inline uint32_t idma_status(void) {
    return IDMA_REG32(IDMA_STATUS_OFFSET);
}

static inline void idma_memcpy(uint64_t dst_addr, uint64_t src_addr, uint32_t num_bytes) {
    uint32_t tid = idma_memcpy_launch(dst_addr, src_addr, num_bytes, 0U);
    idma_wait(tid);
}

#endif /* IDMA_CVA6_H_ */
