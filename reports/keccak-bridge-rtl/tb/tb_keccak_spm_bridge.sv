// Copyright 2026 Politecnico di Torino.
// SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
//
// File: tb_keccak_spm_bridge.sv
// Description: Standalone testbench for keccak_spm_bridge + obi_spm_arb.
//
//   bridge (m1) --+
//                 +--> obi_spm_arb --> SpM model
//   CPU gen (m0) -+
//
// The SpM model reproduces the Mage external-port timing read from the RTL
// (dmem_decoder.sv.tpl): rvalid registered one cycle after a granted request,
// for reads and writes; no rvalid at all for an address that decodes to no bank.
// gnt is either always 1 (pristine Mage) or randomly low (models the external
// stall patch: gnt low while the AGU owns the addressed bank).
// The address map is modelled as linear (REG_BLOCK_SIZE[1:0] = 0). The bridge
// does not depend on the map: it issues CPU-view addresses.
//
// This is NOT a model of the AGU and does not measure anything about Mage.

`timescale 1ns / 1ps

module tb_keccak_spm_bridge;

  `include "tb_vectors.svh"

  localparam int unsigned N_BANKS = 5;  // U1: n_age_tot = 5
  localparam int unsigned BANK_WORDS = 1024;
  localparam int unsigned SPM_WORDS = N_BANKS * BANK_WORDS;
  localparam logic [31:0] BASE = 32'hF000_0000;
  // CPU scratch traffic area: last 64 words of bank 4 (disjoint from bridge output)
  localparam int unsigned CPU_W0 = 4 * BANK_WORDS + 960;

  // Register offsets
  localparam logic [9:0] R_XSTATE = 10'h100, R_CTRL = 10'h200, R_STATUS = 10'h204,
                         R_DST = 10'h208, R_SQCFG = 10'h20C, R_CYCLES = 10'h210,
                         R_WORDS = 10'h214;

  logic clk = 1'b0, rst_n = 1'b0;
  always #5 clk = ~clk;

  // ---------------- DUT wiring ----------------
  logic cfg_req, cfg_we, cfg_gnt, cfg_rvalid;
  logic [3:0] cfg_be;
  logic [9:0] cfg_addr;
  logic [31:0] cfg_wdata, cfg_rdata;
  logic irq;

  logic [1:0] m_req, m_we, m_block, m_gnt, m_rvalid;
  logic [1:0][3:0] m_be;
  logic [1:0][31:0] m_addr, m_wdata, m_rdata;
  logic s_req, s_we, s_gnt, s_rvalid, spurious;
  logic [3:0] s_be;
  logic [31:0] s_addr, s_wdata, s_rdata;

  keccak_spm_bridge #(
      .N_BANKS   (N_BANKS),
      .BANK_WORDS(BANK_WORDS)
  ) dut (
      .clk_i       (clk),
      .rst_ni      (rst_n),
      .cfg_req_i   (cfg_req),
      .cfg_we_i    (cfg_we),
      .cfg_be_i    (cfg_be),
      .cfg_addr_i  (cfg_addr),
      .cfg_wdata_i (cfg_wdata),
      .cfg_gnt_o   (cfg_gnt),
      .cfg_rvalid_o(cfg_rvalid),
      .cfg_rdata_o (cfg_rdata),
      .spm_req_o   (m_req[1]),
      .spm_we_o    (m_we[1]),
      .spm_be_o    (m_be[1]),
      .spm_addr_o  (m_addr[1]),
      .spm_wdata_o (m_wdata[1]),
      .spm_gnt_i   (m_gnt[1]),
      .spm_rvalid_i(m_rvalid[1]),
      .spm_rdata_i (m_rdata[1]),
      .irq_o       (irq)
  );

  obi_spm_arb i_arb (
      .clk_i            (clk),
      .rst_ni           (rst_n),
      .m_req_i          (m_req),
      .m_we_i           (m_we),
      .m_be_i           (m_be),
      .m_addr_i         (m_addr),
      .m_wdata_i        (m_wdata),
      .m_block_i        (m_block),
      .m_gnt_o          (m_gnt),
      .m_rvalid_o       (m_rvalid),
      .m_rdata_o        (m_rdata),
      .s_req_o          (s_req),
      .s_we_o           (s_we),
      .s_be_o           (s_be),
      .s_addr_o         (s_addr),
      .s_wdata_o        (s_wdata),
      .s_gnt_i          (s_gnt),
      .s_rvalid_i       (s_rvalid),
      .s_rdata_i        (s_rdata),
      .spurious_rvalid_o(spurious)
  );

  // ---------------- SpM model ----------------
  logic [31:0] mem[SPM_WORDS];
  int unsigned stall_pct = 0;  // probability (%) that gnt is low in a cycle
  logic gnt_rand;
  int unsigned n_unmapped = 0, n_spurious = 0, n_bridge_req_blocked = 0;

  always @(posedge clk) gnt_rand <= ($urandom_range(99) >= stall_pct);
  assign s_gnt = gnt_rand;

  function automatic logic mapped(input logic [31:0] a);
    return (a[31:28] == 4'hF) && ((a - BASE) < SPM_WORDS * 4);
  endfunction

  always_ff @(posedge clk) begin
    s_rvalid <= 1'b0;
    if (s_req && s_gnt) begin
      if (mapped(s_addr)) begin
        s_rvalid <= 1'b1;
        if (s_we) begin
          for (int b = 0; b < 4; b++)
          if (s_be[b]) mem[(s_addr-BASE)>>2][8*b+:8] <= s_wdata[8*b+:8];
        end else s_rdata <= mem[(s_addr-BASE)>>2];
      end else n_unmapped++;  // the real port would hang here
    end
    if (spurious) n_spurious++;
    if (m_block[1] && m_req[1]) n_bridge_req_blocked++;
  end

  // ---------------- CPU traffic generator (manager 0) ----------------
  // One outstanding transfer at a time, like the CVA6 path. Random read/write to
  // a 64-word area, checked against a shadow copy.
  logic cpu_en = 1'b0;
  logic [31:0] shadow[64];
  int unsigned cpu_rd_ok = 0, cpu_rd_err = 0, cpu_wr = 0;

  initial begin
    m_req[0] = 1'b0;
    m_we[0] = 1'b0;
    m_be[0] = 4'hF;
    m_addr[0] = '0;
    m_wdata[0] = '0;
    // All TB drives and samples happen on negedge (race-free against the DUT flops).
    forever begin
      @(negedge clk);
      if (cpu_en && ($urandom_range(3) == 0)) begin
        int unsigned idx;
        logic wr;
        idx = $urandom_range(63);
        wr = $urandom_range(1);
        m_req[0]   = 1'b1;
        m_we[0]    = wr;
        m_addr[0]  = BASE + 4 * (CPU_W0 + idx);
        m_wdata[0] = $urandom;
        while (!m_gnt[0]) @(negedge clk);
        // granted: the transfer happens at the next posedge
        @(negedge clk);
        m_req[0] = 1'b0;
        if (wr) begin
          shadow[idx] = m_wdata[0];
          cpu_wr++;
        end
        while (!m_rvalid[0]) @(negedge clk);
        if (!wr) begin
          if (m_rdata[0] === shadow[idx]) cpu_rd_ok++;
          else begin
            cpu_rd_err++;
            $display("CPU read error idx %0d: got %h exp %h", idx, m_rdata[0], shadow[idx]);
          end
        end
      end
    end
  end

  // ---------------- control-port tasks ----------------
  task automatic cfg_write(input logic [9:0] a, input logic [31:0] d);
    @(negedge clk);
    cfg_req = 1'b1;
    cfg_we = 1'b1;
    cfg_be = 4'hF;
    cfg_addr = a;
    cfg_wdata = d;
    @(negedge clk);
    cfg_req = 1'b0;
    cfg_we = 1'b0;
  endtask

  task automatic cfg_read(input logic [9:0] a, output logic [31:0] d);
    @(negedge clk);
    cfg_req = 1'b1;
    cfg_we = 1'b0;
    cfg_addr = a;
    @(negedge clk);
    cfg_req = 1'b0;
    while (!cfg_rvalid) @(negedge clk);
    d = cfg_rdata;
  endtask

  int unsigned errors = 0;

  // Runs a command and returns the cycle count from the CTRL write to the irq.
  task automatic run_cmd(input logic [31:0] ctrl, output int unsigned cyc);
    int unsigned c;
    c = 0;
    cfg_write(R_CTRL, ctrl);
    while (!irq) begin
      @(negedge clk);
      c++;
      if (c > 100000) begin
        $display("TIMEOUT waiting for irq");
        errors++;
        break;
      end
    end
    cyc = c;
  endtask

  task automatic check_state(input string name, input logic [31:0] exp[50]);
    logic [31:0] d;
    int unsigned e;
    e = 0;
    for (int w = 0; w < 50; w++) begin
      cfg_read(10'(4 * w), d);
      if (d !== exp[w]) e++;
    end
    $display("[%s] state words wrong: %0d / 50", name, e);
    errors += e;
  endtask

  task automatic check_spm(input string name, input int unsigned w0, input int unsigned n,
                           input logic [31:0] exp[], input int unsigned e0);
    int unsigned e;
    e = 0;
    for (int k = 0; k < n; k++) if (mem[w0+k] !== exp[e0+k]) e++;
    $display("[%s] SpM words wrong: %0d / %0d", name, e, n);
    errors += e;
  endtask

  task automatic absorb_block(input logic [31:0] blk[50]);
    cfg_write(R_CTRL, 32'h1);  // CLEAR
    for (int w = 0; w < 50; w++) if (blk[w] != 0) cfg_write(R_XSTATE + 10'(4 * w), blk[w]);
  endtask

  // ---------------- test sequence ----------------
  initial begin
    logic [31:0] d, st;
    int unsigned cyc;
    logic [31:0] e128[], e256[];
    e128 = new[$size(S128_EXP)];
    foreach (S128_EXP[i]) e128[i] = S128_EXP[i];
    e256 = new[$size(S256_EXP)];
    foreach (S256_EXP[i]) e256[i] = S256_EXP[i];

    cfg_req = 0;
    cfg_we = 0;
    cfg_be = 4'hF;
    cfg_addr = '0;
    cfg_wdata = '0;
    m_block = '0;
    for (int i = 0; i < SPM_WORDS; i++) mem[i] = 32'hDEAD_BEEF;
    for (int i = 0; i < 64; i++) begin
      shadow[i] = 32'h0;
      mem[CPU_W0+i] = 32'h0;
    end
    repeat (5) @(negedge clk);
    rst_n = 1'b1;
    repeat (2) @(negedge clk);

    // T0: Keccak-f[1600](0) via PERMUTE
    cfg_write(R_CTRL, 32'h1);
    run_cmd(32'h2, cyc);
    $display("[T0] PERMUTE latency, CTRL write -> irq: %0d cycles", cyc);
    check_state("T0 keccak-f(0)", T0_OUT);

    // T0b: the keccak_axi.c vector, loaded through STATE writes
    for (int w = 0; w < 50; w++) cfg_write(10'(4 * w), T1_IN[w]);
    run_cmd(32'h2, cyc);
    check_state("T0b keccak_axi.c vector", T1_OUT);

    // T1: SHAKE128, 34-byte input, 3 blocks, pristine gnt, no CPU traffic
    absorb_block(S128_BLK);
    cfg_write(R_DST, BASE + 4 * 0);
    cfg_write(R_SQCFG, (3 << 8) | 42);
    run_cmd(32'h4, cyc);
    cfg_read(R_CYCLES, d);
    cfg_read(R_WORDS, st);
    $display("[T1] SHAKE128 3x42 words: CTRL->irq %0d cycles, CYCLES=%0d, WORDS=%0d", cyc, d, st);
    check_spm("T1 SHAKE128", 0, 126, e128, 0);

    // T2: same stream, 50% gnt stalls + concurrent CPU traffic, to a new area
    stall_pct = 50;
    cpu_en = 1'b1;
    absorb_block(S128_BLK);
    cfg_write(R_DST, BASE + 4 * 1024);
    cfg_write(R_SQCFG, (3 << 8) | 42);
    run_cmd(32'h4, cyc);
    cfg_read(R_CYCLES, d);
    $display("[T2] SHAKE128 with 50%% stalls + CPU traffic: CYCLES=%0d", d);
    check_spm("T2 SHAKE128 stalled", 1024, 126, e128, 0);

    // T3: SHAKE256, 2 blocks, then 1 continuation block (another SQUEEZE)
    absorb_block(S256_BLK);
    cfg_write(R_DST, BASE + 4 * 2048);
    cfg_write(R_SQCFG, (2 << 8) | 34);
    run_cmd(32'h4, cyc);
    cfg_write(R_DST, BASE + 4 * (2048 + 68));
    cfg_write(R_SQCFG, (1 << 8) | 34);
    run_cmd(32'h4, cyc);
    check_spm("T3 SHAKE256 2+1 blocks", 2048, 102, e256, 0);

    // T4: EXEC interlock - bridge blocked for 300 cycles, then released
    stall_pct = 0;
    absorb_block(S128_BLK);
    cfg_write(R_DST, BASE + 4 * 3072);
    cfg_write(R_SQCFG, (3 << 8) | 42);
    m_block[1] = 1'b1;
    cfg_write(R_CTRL, 32'h4);
    repeat (300) @(negedge clk);
    $display("[T4] words written while blocked: %0d (expect 0)", count_written(3072, 126));
    if (count_written(3072, 126) != 0) errors++;
    m_block[1] = 1'b0;
    while (!irq) @(negedge clk);
    check_spm("T4 SHAKE128 after interlock release", 3072, 126, e128, 0);

    // T5: unmapped destination must be refused (ERR), nothing issued
    cfg_write(R_DST, BASE + 4 * (SPM_WORDS - 10));  // range runs past the last bank
    cfg_write(R_SQCFG, (1 << 8) | 42);
    run_cmd(32'h4, cyc);
    cfg_read(R_STATUS, st);
    $display("[T5] out-of-range DST: STATUS=%h (expect ERR bit2 and DONE bit1)", st);
    if (st[2] !== 1'b1) errors++;

    cpu_en = 1'b0;
    repeat (50) @(negedge clk);
    $display("CPU traffic: %0d writes, %0d reads ok, %0d read errors", cpu_wr, cpu_rd_ok,
             cpu_rd_err);
    $display("unmapped SpM accesses: %0d, spurious rvalid: %0d", n_unmapped, n_spurious);
    errors += cpu_rd_err + n_unmapped + n_spurious;
    if (errors == 0) $display("RESULT: PASS");
    else $display("RESULT: FAIL (%0d errors)", errors);
    $finish;
  end

  function automatic int unsigned count_written(input int unsigned w0, input int unsigned n);
    int unsigned c;
    c = 0;
    for (int k = 0; k < n; k++) if (mem[w0+k] !== 32'hDEAD_BEEF) c++;
    return c;
  endfunction

endmodule
