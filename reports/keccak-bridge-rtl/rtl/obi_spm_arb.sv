// Copyright 2026 Politecnico di Torino.
// Solderpad Hardware License, Version 2.1, see LICENSE.md for details.
// SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
//
// File: obi_spm_arb.sv
// Description: 2:1 OBI arbiter in front of the Mage SpM external port
//              (mage_wrapper slave_req_i / slave_resp_o).
//
//   Manager 0: CVA6, through the existing axi_to_obi bridge in mage_axi_wrapper.
//   Manager 1: keccak_spm_bridge.
//
// Design notes:
//   - The request path is purely combinational: when only one manager requests,
//     it sees the subordinate directly (no added latency on the CPU path).
//   - Ties are broken round-robin. The pointer moves only on a granted transfer.
//   - gnt from the subordinate is forwarded to the selected manager only. With the
//     pristine Mage RTL gnt is tied to 1; with the external-stall patch
//     (reports/bank-conflict-data/ext-stall-fix.patch) gnt is low on an AGU bank
//     collision and the selected manager keeps its request pending (OBI rule).
//   - block_i[m] masks manager m. It is the hook for the "no concurrent access
//     during EXEC" interlock (block_i[1] = mage_state == EXEC) when the stall
//     patch is not applied.
//   - Responses are routed with a FIFO of owner ids, one entry per granted
//     transfer. The Mage decoder answers every granted transfer (read or write)
//     with exactly one rvalid one cycle later, so depth 2 is sufficient; 4 is
//     used for margin. An rvalid that arrives with an empty FIFO is dropped and
//     flagged on spurious_rvalid_o (it would indicate the double-rvalid hazard
//     described in reports/bank-conflict.md section 1).

module obi_spm_arb #(
    parameter int unsigned FIFO_DEPTH = 4
) (
    input  logic             clk_i,
    input  logic             rst_ni,
    // Managers
    input  logic [1:0]       m_req_i,
    input  logic [1:0]       m_we_i,
    input  logic [1:0][ 3:0] m_be_i,
    input  logic [1:0][31:0] m_addr_i,
    input  logic [1:0][31:0] m_wdata_i,
    input  logic [1:0]       m_block_i,
    output logic [1:0]       m_gnt_o,
    output logic [1:0]       m_rvalid_o,
    output logic [1:0][31:0] m_rdata_o,
    // Subordinate (Mage SpM external port)
    output logic             s_req_o,
    output logic             s_we_o,
    output logic [ 3:0]      s_be_o,
    output logic [31:0]      s_addr_o,
    output logic [31:0]      s_wdata_o,
    input  logic             s_gnt_i,
    input  logic             s_rvalid_i,
    input  logic [31:0]      s_rdata_i,
    // Debug
    output logic             spurious_rvalid_o
);

  localparam int unsigned PTR_W = (FIFO_DEPTH > 1) ? $clog2(FIFO_DEPTH) : 1;

  logic [1:0] eligible;
  logic       sel;  // selected manager
  logic       rr_q;  // manager that wins the next tie
  logic       xfer;  // granted transfer this cycle

  // Owner FIFO
  logic [FIFO_DEPTH-1:0] owner_q;
  logic [PTR_W-1:0] wr_ptr_q, rd_ptr_q;
  logic [PTR_W:0] cnt_q;
  logic fifo_empty, fifo_full, push, pop;

  assign eligible = m_req_i & ~m_block_i;

  always_comb begin
    if (eligible == 2'b11) sel = rr_q;
    else if (eligible[1]) sel = 1'b1;
    else sel = 1'b0;
  end

  // Do not issue a new transfer if the owner FIFO cannot record it.
  assign s_req_o   = (|eligible) & ~fifo_full;
  assign s_we_o    = m_we_i[sel];
  assign s_be_o    = m_be_i[sel];
  assign s_addr_o  = m_addr_i[sel];
  assign s_wdata_o = m_wdata_i[sel];

  assign xfer      = s_req_o & s_gnt_i;

  always_comb begin
    m_gnt_o      = '0;
    m_gnt_o[sel] = xfer;
  end

  // Round-robin pointer: after serving m, prefer the other one on the next tie.
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) rr_q <= 1'b0;
    else if (xfer) rr_q <= ~sel;
  end

  // Owner FIFO
  assign fifo_empty = (cnt_q == '0);
  assign fifo_full  = (cnt_q == FIFO_DEPTH[PTR_W:0]);
  assign push       = xfer;
  assign pop        = s_rvalid_i & ~fifo_empty;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      owner_q  <= '0;
      wr_ptr_q <= '0;
      rd_ptr_q <= '0;
      cnt_q    <= '0;
    end else begin
      if (push) begin
        owner_q[wr_ptr_q] <= sel;
        wr_ptr_q          <= (wr_ptr_q == PTR_W'(FIFO_DEPTH - 1)) ? '0 : wr_ptr_q + 1'b1;
      end
      if (pop) begin
        rd_ptr_q <= (rd_ptr_q == PTR_W'(FIFO_DEPTH - 1)) ? '0 : rd_ptr_q + 1'b1;
      end
      cnt_q <= cnt_q + {{PTR_W{1'b0}}, push} - {{PTR_W{1'b0}}, pop};
    end
  end

  always_comb begin
    m_rvalid_o = '0;
    if (pop) m_rvalid_o[owner_q[rd_ptr_q]] = 1'b1;
  end

  assign m_rdata_o[0]      = s_rdata_i;
  assign m_rdata_o[1]      = s_rdata_i;
  assign spurious_rvalid_o = s_rvalid_i & fifo_empty;

endmodule : obi_spm_arb
