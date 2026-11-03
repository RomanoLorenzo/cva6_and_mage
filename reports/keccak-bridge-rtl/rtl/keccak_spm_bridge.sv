// Copyright 2026 Politecnico di Torino.
// Solderpad Hardware License, Version 2.1, see LICENSE.md for details.
// SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
//
// File: keccak_spm_bridge.sv
// Description: Keccak-f[1600] core (keccak_f from the loosely-standalone branch of
//              edge-group-polito/keccak, unmodified) with
//                - a 32-bit control/state slave for the CPU, and
//                - a squeeze engine that writes the rate part of the state to the
//                  Mage scratchpad through an OBI master (32-bit, one word per
//                  granted cycle).
//
// What it does NOT do (by design, see reports/keccak-bridge-design.md):
//   - padding and absorb framing: software writes the padded block(s) through the
//     XOR window and issues PERMUTE;
//   - rejection sampling / CBD / any coefficient generation: the SpM receives raw
//     SHAKE output bytes, in order.
//
// Register map (byte offsets, 32-bit accesses only):
//   0x000-0x0C4  STATE[w]   RW  word w = state bits [32w+31:32w] (lane w/2, little
//                               endian), i.e. the 50 x uint32 view of the state
//   0x100-0x1C4  XSTATE[w]  W   STATE[w] ^= wdata (absorb); reads return STATE[w]
//   0x200        CTRL       W   bit0 CLEAR (state := 0), bit1 PERMUTE (one
//                               permutation, no output), bit2 SQUEEZE (N_BLOCKS x
//                               {permute; write RATE_WORDS words to DST..})
//   0x204        STATUS     R   bit0 BUSY, bit1 DONE, bit2 ERR (bad DST/SQCFG),
//                               bit3 WERR (write while busy, ignored).
//                               DONE/ERR/WERR clear on the next CTRL write.
//   0x208        DST        RW  SpM byte address (CPU view, 0xF000_0000 window)
//   0x20C        SQCFG      RW  [5:0] RATE_WORDS (1..50; 42 = SHAKE128, 34 = SHAKE256)
//                               [23:8] N_BLOCKS (>= 1)
//   0x210        CYCLES     R   cycles BUSY was high during the last command
//   0x214        WORDS      R   SpM writes acknowledged during the last command
//
// SpM addressing: word k of the squeeze stream (k = blk*RATE_WORDS + w) goes to
// DST + 4*k. The address is in the CPU view and passes through the same decoder
// map (REG_BLOCK_SIZE / REG_STREAM_XOR_MODE) as CPU accesses, so a CPU reading
// DST + 4*k back under the same map sees the stream in order. The whole range must
// lie in [0xF000_0000, 0xF000_0000 + N_BANKS*BANK_WORDS*4); otherwise ERR is set
// and nothing is issued (an unmapped bank would hang the port, bank-conflict R8).

module keccak_spm_bridge #(
    parameter int unsigned N_BANKS    = 5,     // n_age_tot of the attached Mage config
    parameter int unsigned BANK_WORDS = 1024   // num_words of the attached Mage config
) (
    input  logic        clk_i,
    input  logic        rst_ni,
    // Control / state slave (OBI-style, gnt always 1, rvalid one cycle later)
    input  logic        cfg_req_i,
    input  logic        cfg_we_i,
    input  logic [ 3:0] cfg_be_i,
    input  logic [ 9:0] cfg_addr_i,
    input  logic [31:0] cfg_wdata_i,
    output logic        cfg_gnt_o,
    output logic        cfg_rvalid_o,
    output logic [31:0] cfg_rdata_o,
    // SpM master (OBI), towards obi_spm_arb manager 1
    output logic        spm_req_o,
    output logic        spm_we_o,
    output logic [ 3:0] spm_be_o,
    output logic [31:0] spm_addr_o,
    output logic [31:0] spm_wdata_o,
    input  logic        spm_gnt_i,
    input  logic        spm_rvalid_i,
    input  logic [31:0] spm_rdata_i,
    // Interrupt: one-cycle pulse when a command completes
    output logic        irq_o
);

  localparam int unsigned NW = 50;  // 1600 / 32
  localparam logic [31:0] SPM_BASE = 32'hF000_0000;
  localparam logic [32:0] SPM_BYTES = 33'(N_BANKS) * 33'(BANK_WORDS) * 33'd4;

  // ---------------------------------------------------------------------------
  // Architectural state and configuration
  // ---------------------------------------------------------------------------
  logic [NW-1:0][31:0] state_q;
  logic [31:0]         dst_q;
  logic [ 5:0]         rate_q;
  logic [15:0]         nblk_q;
  logic                busy_q, done_q, err_q, werr_q;
  logic [31:0]         cycles_q, words_q;

  // ---------------------------------------------------------------------------
  // Keccak core
  // ---------------------------------------------------------------------------
  logic [1599:0] core_din, core_dout;
  logic          core_start, core_done, core_intr;
  logic          core_busy_q;  // started, status_d not yet seen

  assign core_din = state_q;

  keccak_f i_keccak_f (
      .clk        (clk_i),
      .rst_n      (rst_ni),
      .start_i    (core_start),
      .Din        (core_din),
      .Dout       (core_dout),
      .status_d   (core_done),
      .keccak_intr(core_intr)
  );

  // ---------------------------------------------------------------------------
  // Command engine
  //   perm_left_q : permutations still to start
  //   blk_left_q  : blocks still to write (SQUEEZE) or results to latch (PERMUTE)
  //   pend_q      : a finished permutation is held in core_dout, not yet latched
  //   wr_act_q    : the writer is draining state_q[0 .. rate-1] to the SpM
  // A new permutation may start as soon as state_q holds its input, i.e. right
  // after a latch, while the writer drains the same state_q (core_din is only
  // sampled in the first round cycle; core_dout stays valid until the next start).
  // ---------------------------------------------------------------------------
  logic        squeeze_q;
  logic [15:0] perm_left_q, blk_left_q;
  logic        pend_q, wr_act_q;
  logic [ 5:0] wr_idx_q;
  logic [ 1:0] outst_q;
  logic [31:0] addr_q;
  logic        done_avail, latch, wr_finish, cmd_finish;
  logic        spm_xfer;

  assign done_avail = core_done | pend_q;
  assign latch      = busy_q & done_avail & ~wr_act_q;
  assign core_start = busy_q & (perm_left_q != '0) & ~core_busy_q & ~done_avail;

  assign spm_xfer   = spm_req_o & spm_gnt_i;
  assign wr_finish  = wr_act_q & (wr_idx_q == rate_q) & (outst_q == '0);

  assign spm_req_o   = wr_act_q & (wr_idx_q != rate_q);
  assign spm_we_o    = 1'b1;
  assign spm_be_o    = 4'hF;
  assign spm_addr_o  = addr_q;
  assign spm_wdata_o = state_q[wr_idx_q];

  // The command ends when the last block is written (SQUEEZE) or latched (PERMUTE).
  assign cmd_finish = busy_q & (squeeze_q ? (wr_finish & (blk_left_q == 16'd1))
                                          : (latch & (blk_left_q == 16'd1)));

  // ---------------------------------------------------------------------------
  // Control slave decode
  // ---------------------------------------------------------------------------
  logic        cfg_wr, cfg_rd;
  logic [ 7:0] cfg_word;  // word index inside the 1 KB window
  logic        is_state, is_xstate, is_ctrl, is_dst, is_sqcfg;
  logic [ 5:0] st_idx;
  logic [31:0] bmask;
  logic        cmd_clear, cmd_perm, cmd_sq;
  logic        cfg_ok;
  logic [32:0] range_end;

  assign cfg_wr    = cfg_req_i & cfg_we_i;
  assign cfg_rd    = cfg_req_i & ~cfg_we_i;
  assign cfg_word  = cfg_addr_i[9:2];
  assign st_idx    = cfg_word[5:0];
  assign is_state  = (cfg_word < 8'd50);
  assign is_xstate = (cfg_word >= 8'd64) && (cfg_word < 8'd114);
  assign is_ctrl   = (cfg_word == 8'h80);
  assign is_dst    = (cfg_word == 8'h82);
  assign is_sqcfg  = (cfg_word == 8'h83);
  assign bmask     = {{8{cfg_be_i[3]}}, {8{cfg_be_i[2]}}, {8{cfg_be_i[1]}}, {8{cfg_be_i[0]}}};

  assign cmd_clear = cfg_wr & is_ctrl & ~busy_q & cfg_wdata_i[0];
  assign cmd_perm  = cfg_wr & is_ctrl & ~busy_q & cfg_wdata_i[1];
  assign cmd_sq    = cfg_wr & is_ctrl & ~busy_q & cfg_wdata_i[2] & ~cfg_wdata_i[1];

  // Range check for SQUEEZE: [dst, dst + 4*rate*nblk) inside the mapped banks.
  assign range_end = {1'b0, dst_q - SPM_BASE} + 33'(rate_q) * 33'(nblk_q) * 33'd4;
  assign cfg_ok    = (dst_q[31:28] == 4'hF) && (dst_q[1:0] == 2'b00) &&
                     (rate_q != '0) && (rate_q <= 6'd50) && (nblk_q != '0) &&
                     (range_end <= SPM_BYTES);

  assign cfg_gnt_o = 1'b1;

  // ---------------------------------------------------------------------------
  // Sequential logic
  // ---------------------------------------------------------------------------
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      state_q      <= '0;
      dst_q        <= SPM_BASE;
      rate_q       <= 6'd42;
      nblk_q       <= 16'd1;
      busy_q       <= 1'b0;
      done_q       <= 1'b0;
      err_q        <= 1'b0;
      werr_q       <= 1'b0;
      cycles_q     <= '0;
      words_q      <= '0;
      squeeze_q    <= 1'b0;
      perm_left_q  <= '0;
      blk_left_q   <= '0;
      pend_q       <= 1'b0;
      wr_act_q     <= 1'b0;
      wr_idx_q     <= '0;
      outst_q      <= '0;
      addr_q       <= SPM_BASE;
      core_busy_q  <= 1'b0;
      cfg_rvalid_o <= 1'b0;
      cfg_rdata_o  <= '0;
      irq_o        <= 1'b0;
    end else begin
      irq_o        <= 1'b0;
      cfg_rvalid_o <= cfg_req_i;

      // ----- control slave: reads -----
      if (cfg_rd) begin
        if (is_state || is_xstate) cfg_rdata_o <= state_q[st_idx];
        else begin
          unique case (cfg_word)
            8'h81:   cfg_rdata_o <= {28'd0, werr_q, err_q, done_q, busy_q};
            8'h82:   cfg_rdata_o <= dst_q;
            8'h83:   cfg_rdata_o <= {8'd0, nblk_q, 2'd0, rate_q};
            8'h84:   cfg_rdata_o <= cycles_q;
            8'h85:   cfg_rdata_o <= words_q;
            default: cfg_rdata_o <= '0;
          endcase
        end
      end

      // ----- control slave: writes -----
      if (cfg_wr) begin
        if (busy_q) begin
          werr_q <= 1'b1;  // ignored: state and config are frozen while busy
        end else if (is_state) begin
          state_q[st_idx] <= (state_q[st_idx] & ~bmask) | (cfg_wdata_i & bmask);
        end else if (is_xstate) begin
          state_q[st_idx] <= state_q[st_idx] ^ (cfg_wdata_i & bmask);
        end else if (is_dst) begin
          dst_q <= {cfg_wdata_i[31:2], 2'b00};
        end else if (is_sqcfg) begin
          rate_q <= cfg_wdata_i[5:0];
          nblk_q <= cfg_wdata_i[23:8];
        end
      end

      // ----- commands -----
      if (cfg_wr && is_ctrl && !busy_q) begin
        done_q <= 1'b0;
        err_q  <= 1'b0;
        werr_q <= 1'b0;
        if (cmd_clear) state_q <= '0;
        if (cmd_perm) begin
          busy_q      <= 1'b1;
          squeeze_q   <= 1'b0;
          perm_left_q <= 16'd1;
          blk_left_q  <= 16'd1;
          cycles_q    <= '0;
          words_q     <= '0;
        end else if (cmd_sq) begin
          if (cfg_ok) begin
            busy_q      <= 1'b1;
            squeeze_q   <= 1'b1;
            perm_left_q <= nblk_q;
            blk_left_q  <= nblk_q;
            addr_q      <= dst_q;
            cycles_q    <= '0;
            words_q     <= '0;
          end else begin
            err_q <= 1'b1;
            done_q <= 1'b1;
            irq_o  <= 1'b1;
          end
        end
      end

      if (busy_q) cycles_q <= cycles_q + 1'b1;

      // ----- core handshake -----
      if (core_start) begin
        core_busy_q <= 1'b1;
        perm_left_q <= perm_left_q - 1'b1;
      end
      if (core_done) core_busy_q <= 1'b0;
      if (core_done && !latch) pend_q <= 1'b1;

      // ----- latch the permutation result, arm the writer -----
      if (latch) begin
        state_q <= core_dout;
        pend_q  <= 1'b0;
        if (squeeze_q) begin
          wr_act_q <= 1'b1;
          wr_idx_q <= '0;
        end else begin
          blk_left_q <= blk_left_q - 1'b1;
        end
      end

      // ----- writer -----
      if (spm_xfer) begin
        wr_idx_q <= wr_idx_q + 1'b1;
        addr_q   <= addr_q + 32'd4;
      end
      unique case ({spm_xfer, spm_rvalid_i & (outst_q != '0)})
        2'b10:   outst_q <= outst_q + 1'b1;
        2'b01:   outst_q <= outst_q - 1'b1;
        default: ;
      endcase
      if (spm_rvalid_i && outst_q != '0) words_q <= words_q + 1'b1;

      if (wr_finish) begin
        wr_act_q   <= 1'b0;
        blk_left_q <= blk_left_q - 1'b1;
      end

      // ----- completion -----
      if (cmd_finish) begin
        busy_q <= 1'b0;
        done_q <= 1'b1;
        irq_o  <= 1'b1;
      end
    end
  end

  // Unused
  logic unused;
  assign unused = ^{spm_rdata_i, core_intr, cfg_addr_i[1:0]};

endmodule : keccak_spm_bridge
