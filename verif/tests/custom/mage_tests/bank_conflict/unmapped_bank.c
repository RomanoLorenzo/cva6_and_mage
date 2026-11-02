// Copyright 2026 Politecnico di Torino.
// Solderpad Hardware License, Version 2.1, see LICENSE.md for details.
// SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
//
// File: unmapped_bank.c
// Description: Probe for an SpM window address that decodes to no bank.
//              At U = 1 the decoder takes the bank index from addr[14:12];
//              values 5..7 (0xF0005000-0xF0007FFF) select no bank, so
//              ext_dmem_req is all-zero and rvalid is never produced.
//              The program stores a marker, issues one load to 0xF0005000,
//              then stores a second marker. If the second marker never
//              appears in the commit trace, the load hung the bus.
//              Run with a short MAGESIM_ISS_TIMEOUT; a hang ends in the
//              testbench timeout, whose "SUCCESS" line is not meaningful.

// MAGE_CFG_HJSON = ips/Mage-and-Rogue/config/dae/cfg_ntt_1u_3stream.hjson

#include <stdint.h>

#include "mage.h"
#include "mage_cva6.h"

volatile uint32_t ub_report[4];

int main(void) {
  ub_report[0] = 0x0B0B0001U;                       // before the probe
  asm volatile("fence rw, rw" ::: "memory");
  uint32_t v = *(volatile uint32_t *)(MAGE_DATA_BASE + 5U * BANK_SIZE_BYTES);
  asm volatile("fence rw, rw" ::: "memory");
  ub_report[1] = v;
  ub_report[2] = 0x0B0B0002U;                       // after the probe
  return 0;
}
