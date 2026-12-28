// Lightweight CVA6 SoC wrapper for PULP iDMA (64-bit AXI4 RW backend)
// Exposes an AXI4 MMIO slave config port (supporting 32-bit and 64-bit accesses),
// a 64-bit AXI4 master port for high-speed DMA burst transfers, and an internal
// hardware-triggered descriptor queue for autonomous peripheral reconfiguration.
//
// MMIO Register Map (8-byte slots, RV32 32-bit word accessible):
//   -- Immediate Transfer Channel (100% backward compatible) --
//   0x00 : SRC_ADDR_LO  (RW) - Lower 32 bits of source address
//   0x04 : SRC_ADDR_HI  (RW) - Upper 32 bits of source address
//   0x08 : DST_ADDR_LO  (RW) - Lower 32 bits of destination address
//   0x0C : DST_ADDR_HI  (RW) - Upper 32 bits of destination address
//   0x10 : NUM_BYTES    (RW) - Transfer length in bytes
//   0x18 : CONF         (RW) - [0] decouple_aw, [1] decouple_rw,
//                              [2] src_reduce_len, [3] dst_reduce_len,
//                              [6:4] src_max_llen, [9:7] dst_max_llen,
//                              [15:12] axi_id
//   0x20 : NEXT_ID      (RO) - Reading launches immediate transfer and returns ID (0 if busy)
//   0x28 : DONE_ID      (RO) - Most recently completed transfer ID (reset value 1)
//   0x30 : STATUS       (RO) - [0] busy (|busy_flags), [1] error_seen, [15:8] raw busy flags
//
//   -- Hardware-Triggered Descriptor Queue Channel --
//   0x38 : Q_DST_LO/HI  (RW) - Shared 64-bit destination address for queued descriptors
//   0x40 : Q_NUM_BYTES  (RW) - [31:0] Shared transfer length in bytes
//   0x44 : Q_CONF       (RW) - [31:0] Shared iDMA options (same bit layout as CONF)
//   0x48 : Q_PUSH_NOW   (WO) - Write 32-bit src_addr_lo to push descriptor (wait_trig = 0)
//   0x4C : Q_SRC_HI     (RW) - Upper 32 bits of source address for queued descriptors (default 0)
//   0x50 : Q_PUSH_TRIG  (WO) - Write 32-bit src_addr_lo to push descriptor (wait_trig = 1)
//   0x58 : Q_CTRL_STAT  (RW) - Write: [0] enable/start queue, [1] clear queue & trigger counters
//                              Read : [0] enabled, [1] q_busy (queued/inflight/backend busy),
//                                     [7:4] q_count (remaining FIFO entries),
//                                     [15:8] trig_seen_cnt (pulses seen on trig_i since clear),
//                                     [23:16] trig_credit_cnt (unconsumed trigger credits)

`include "idma/typedef.svh"

module idma_cva6_top #(
    parameter int unsigned AxiDataWidth   = 32'd64,
    parameter int unsigned AxiAddrWidth   = 32'd64,
    parameter int unsigned AxiSlvIdWidth  = 32'd6,
    parameter int unsigned AxiMstIdWidth  = 32'd4,
    parameter int unsigned AxiMstUserW    = 32'd1,
    parameter int unsigned NumAxInFlight  = 32'd4,
    parameter int unsigned BufferDepth    = 32'd4,
    parameter int unsigned DescQueueDepth = 32'd16,
    parameter type axi_slv_req_t          = logic,
    parameter type axi_slv_rsp_t          = logic,
    parameter type axi_mst_req_t          = logic,
    parameter type axi_mst_rsp_t          = logic,
    parameter type axi_ar_chan_t          = logic,
    parameter type axi_aw_chan_t          = logic
) (
    input  logic         clk_i,
    input  logic         rst_ni,

    // MMIO Config Port (SoC XBAR Master -> iDMA Slave)
    input  axi_slv_req_t axi_cfg_req_i,
    output axi_slv_rsp_t axi_cfg_rsp_o,

    // High-bandwidth Master Port (iDMA Master -> SoC XBAR Slave)
    output axi_mst_req_t axi_mst_req_o,
    input  axi_mst_rsp_t axi_mst_rsp_i,

    // 1-cycle hardware trigger pulse from accelerator (e.g. Mage stage completion)
    input  logic         trig_i,

    // Busy indicator
    output logic         busy_o
);

    localparam int unsigned QPtrW = (DescQueueDepth > 1) ? $clog2(DescQueueDepth) : 1;

    typedef logic [AxiAddrWidth-1:0]  addr_t;
    typedef logic [AxiMstIdWidth-1:0] mst_id_t;
    typedef logic [AxiMstUserW-1:0]   mst_user_t;
    typedef logic [31:0]              tf_len_t;

    `IDMA_TYPEDEF_OPTIONS_T(options_t, mst_id_t)
    `IDMA_TYPEDEF_ERR_PAYLOAD_T(err_payload_t, addr_t)
    `IDMA_TYPEDEF_REQ_T(idma_req_t, tf_len_t, addr_t, options_t, mst_user_t)
    `IDMA_TYPEDEF_RSP_T(idma_rsp_t, err_payload_t)

    typedef struct packed {
        axi_ar_chan_t ar_chan;
    } axi_read_meta_channel_t;

    typedef struct packed {
        axi_read_meta_channel_t axi;
    } read_meta_channel_t;

    typedef struct packed {
        axi_aw_chan_t aw_chan;
    } axi_write_meta_channel_t;

    typedef struct packed {
        axi_write_meta_channel_t axi;
    } write_meta_channel_t;

    typedef struct packed {
        logic [63:0] src_addr;
        logic [63:0] dst_addr;
        logic [31:0] length;
        logic [15:0] conf;
        logic        wait_trig;
    } desc_entry_t;

    // -------------------------------------------------------------------------
    // MMIO Registers & State
    // -------------------------------------------------------------------------
    logic [63:0] src_addr_q, dst_addr_q;
    logic [31:0] num_bytes_q;
    logic [31:0] conf_q;
    logic        err_seen_q;

    // Hardware-triggered descriptor queue state
    logic [63:0] q_dst_addr_q;
    logic [31:0] q_src_hi_q;
    logic [31:0] q_num_bytes_q;
    logic [31:0] q_conf_q;
    logic        q_en_q;
    logic        q_inflight_q;

    desc_entry_t [DescQueueDepth-1:0] q_mem_q;
    logic [QPtrW-1:0]                 q_wptr_q;
    logic [QPtrW-1:0]                 q_rptr_q;
    logic [QPtrW:0]                   q_count_q;
    logic [7:0]                       q_trig_seen_q;
    logic [7:0]                       q_trig_cred_q;

    logic [31:0] next_id_w, completed_id_w;
    logic        id_issue_w, id_retire_w;

    idma_req_t            be_req_q;
    logic                 be_req_valid_q;
    logic                 be_req_ready_w;
    idma_rsp_t            be_rsp_w;
    logic                 be_rsp_valid_w;
    idma_pkg::idma_busy_t be_busy_w;

    // Helper function to pack an iDMA backend request
    function automatic idma_req_t build_idma_req(
        input logic [63:0] src_a,
        input logic [63:0] dst_a,
        input logic [31:0] len_b,
        input logic [15:0] opt_c
    );
        idma_req_t r;
        r = '{
            length:     len_b,
            src_addr:   src_a,
            dst_addr:   dst_a,
            scale_addr: '0,
            user:       '0,
            opt: '{
                src_protocol: idma_pkg::AXI,
                dst_protocol: idma_pkg::AXI,
                src_head:     '0,
                dst_head:     '0,
                axi_id:       mst_id_t'(opt_c[15:12]),
                src: '{
                    burst:  axi_pkg::BURST_INCR,
                    cache:  '0,
                    lock:   1'b0,
                    prot:   '0,
                    qos:    '0,
                    region: '0
                },
                dst: '{
                    burst:  axi_pkg::BURST_INCR,
                    cache:  '0,
                    lock:   1'b0,
                    prot:   '0,
                    qos:    '0,
                    region: '0
                },
                beo: '{
                    decouple_aw:    opt_c[0],
                    decouple_rw:    opt_c[1],
                    src_max_llen:   opt_c[6:4],
                    dst_max_llen:   opt_c[9:7],
                    src_reduce_len: opt_c[2],
                    dst_reduce_len: opt_c[3]
                },
                compute: '0,
                last:    1'b1
            }
        };
        return r;
    endfunction

    // -------------------------------------------------------------------------
    // Transfer ID Tracker (follows PULP idma_reg next_id / done_id semantics)
    // -------------------------------------------------------------------------
    assign id_issue_w  = be_req_valid_q && be_req_ready_w;
    assign id_retire_w = be_rsp_valid_w;

    idma_transfer_id_gen #(
        .IdWidth ( 32'd32 )
    ) i_idma_transfer_id_gen (
        .clk_i       ( clk_i          ),
        .rst_ni      ( rst_ni         ),
        .issue_i     ( id_issue_w     ),
        .retire_i    ( id_retire_w    ),
        .next_o      ( next_id_w      ),
        .completed_o ( completed_id_w )
    );

    // -------------------------------------------------------------------------
    // AXI4 MMIO Slave Interface (independent Write and Read FSMs)
    // -------------------------------------------------------------------------
    typedef enum logic [1:0] { WR_IDLE, WR_DATA, WR_RESP } wr_state_e;
    typedef enum logic [0:0] { RD_IDLE, RD_DATA }          rd_state_e;

    wr_state_e                 wr_state_q;
    logic [AxiSlvIdWidth-1:0]  wr_id_q;
    logic [7:0]                wr_addr_q;

    rd_state_e                 rd_state_q;
    logic [AxiSlvIdWidth-1:0]  rd_id_q;
    axi_pkg::len_t             rd_len_q;
    logic [63:0]               rd_data_q;
    axi_pkg::resp_t            rd_resp_q;

    logic [63:0]               rd_mux_data;
    axi_pkg::resp_t            rd_mux_resp;
    logic                      launch_req;

    logic                      q_head_can_issue;
    logic                      q_head_needs_trig;
    logic                      q_busy_w;
    logic                      q_push_event_w;
    logic                      q_push_wait_trig_w;
    logic [31:0]               q_push_src_lo_w;
    logic                      q_clear_event_w;
    logic                      imm_launch_event_w;
    logic                      q_pop_event_w;
    logic                      q_consume_cred_w;

    assign q_head_needs_trig = q_mem_q[q_rptr_q].wait_trig;
    assign q_head_can_issue  = q_en_q && (q_count_q != '0) && !q_inflight_q && !be_req_valid_q &&
                               (!q_head_needs_trig || (q_trig_cred_q != 8'd0));
    assign q_busy_w          = (q_en_q && (q_count_q != '0)) || q_inflight_q || (|be_busy_w);

    always_comb begin
        q_push_event_w     = 1'b0;
        q_push_wait_trig_w = 1'b0;
        q_push_src_lo_w    = 32'd0;
        q_clear_event_w    = 1'b0;

        if ((wr_state_q == WR_DATA) && axi_cfg_req_i.w_valid) begin
            if ((wr_addr_q[7:3] == 5'd9) && axi_cfg_req_i.w.strb[0]) begin
                q_push_event_w     = 1'b1;
                q_push_wait_trig_w = 1'b0;
                q_push_src_lo_w    = axi_cfg_req_i.w.data[31:0];
            end else if ((wr_addr_q[7:3] == 5'd10) && axi_cfg_req_i.w.strb[0]) begin
                q_push_event_w     = 1'b1;
                q_push_wait_trig_w = 1'b1;
                q_push_src_lo_w    = axi_cfg_req_i.w.data[31:0];
            end else if ((wr_addr_q[7:3] == 5'd11) && axi_cfg_req_i.w.strb[0] && axi_cfg_req_i.w.data[1]) begin
                q_clear_event_w    = 1'b1;
            end
        end
    end

    assign imm_launch_event_w = (rd_state_q == RD_IDLE) && axi_cfg_req_i.ar_valid && launch_req;
    assign q_pop_event_w      = !q_clear_event_w && !imm_launch_event_w && q_head_can_issue;
    assign q_consume_cred_w   = q_pop_event_w && q_head_needs_trig;

    // Decode MMIO read response before registering at AR handshake
    always_comb begin
        rd_mux_data = 64'd0;
        rd_mux_resp = axi_pkg::RESP_OKAY;
        launch_req  = 1'b0;

        unique case (axi_cfg_req_i.ar.addr[7:3])
            5'd0: rd_mux_data = src_addr_q;
            5'd1: rd_mux_data = dst_addr_q;
            5'd2: rd_mux_data = {32'd0, num_bytes_q};
            5'd3: rd_mux_data = {32'd0, conf_q};
            5'd4: begin
                // NEXT_ID: launch immediate transfer only if backend is free & queue not in flight
                if (!be_req_valid_q && !q_inflight_q && (num_bytes_q != 32'd0)) begin
                    launch_req  = 1'b1;
                    rd_mux_data = {32'd0, next_id_w};
                end else begin
                    rd_mux_data = 64'd0;
                end
            end
            5'd5: rd_mux_data = {32'd0, completed_id_w};
            5'd6: rd_mux_data = {48'd0, be_busy_w, 6'd0, err_seen_q, |be_busy_w};
            5'd7: rd_mux_data = q_dst_addr_q;
            5'd8: rd_mux_data = {q_conf_q, q_num_bytes_q};
            5'd9: rd_mux_data = {q_src_hi_q, 32'd0};
            5'd10: rd_mux_data = 64'd0;
            5'd11: rd_mux_data = {
                40'd0,
                q_trig_cred_q,
                q_trig_seen_q,
                5'(q_count_q),
                1'b0,
                q_busy_w,
                q_en_q
            };
            default: begin
                rd_mux_data = 64'd0;
                rd_mux_resp = axi_pkg::RESP_SLVERR;
            end
        endcase
    end

    // Slave AXI outputs
    assign axi_cfg_rsp_o.aw_ready = (wr_state_q == WR_IDLE);
    assign axi_cfg_rsp_o.w_ready  = (wr_state_q == WR_DATA);
    assign axi_cfg_rsp_o.b_valid  = (wr_state_q == WR_RESP);
    assign axi_cfg_rsp_o.b        = '{
        id:   wr_id_q,
        resp: axi_pkg::RESP_OKAY,
        user: '0
    };

    assign axi_cfg_rsp_o.ar_ready = (rd_state_q == RD_IDLE);
    assign axi_cfg_rsp_o.r_valid  = (rd_state_q == RD_DATA);
    assign axi_cfg_rsp_o.r        = '{
        id:   rd_id_q,
        data: rd_data_q,
        resp: rd_resp_q,
        last: (rd_len_q == 8'd0),
        user: '0
    };

    always_ff @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
            wr_state_q     <= WR_IDLE;
            wr_id_q        <= '0;
            wr_addr_q      <= 8'd0;
            rd_state_q     <= RD_IDLE;
            rd_id_q        <= '0;
            rd_len_q       <= 8'd0;
            rd_data_q      <= 64'd0;
            rd_resp_q      <= axi_pkg::RESP_OKAY;
            src_addr_q     <= 64'd0;
            dst_addr_q     <= 64'd0;
            num_bytes_q    <= 32'd0;
            conf_q         <= 32'd0;
            err_seen_q     <= 1'b0;
            be_req_valid_q <= 1'b0;
            be_req_q       <= '0;
            q_dst_addr_q   <= 64'd0;
            q_src_hi_q     <= 32'd0;
            q_num_bytes_q  <= 32'd0;
            q_conf_q       <= 32'd0;
            q_en_q         <= 1'b0;
            q_inflight_q   <= 1'b0;
            q_mem_q        <= '0;
            q_wptr_q       <= '0;
            q_rptr_q       <= '0;
            q_count_q      <= '0;
            q_trig_seen_q  <= 8'd0;
            q_trig_cred_q  <= 8'd0;
        end else begin
            // Clear request valid once accepted by iDMA backend
            if (be_req_valid_q && be_req_ready_w) begin
                be_req_valid_q <= 1'b0;
            end

            // Track backend completion & errors
            if (be_rsp_valid_w) begin
                if (q_inflight_q) begin
                    q_inflight_q <= 1'b0;
                end
                if (be_rsp_w.error) begin
                    err_seen_q <= 1'b1;
                end
            end

            // Write FSM
            unique case (wr_state_q)
                WR_IDLE: begin
                    if (axi_cfg_req_i.aw_valid) begin
                        wr_id_q    <= axi_cfg_req_i.aw.id;
                        wr_addr_q  <= axi_cfg_req_i.aw.addr[7:0];
                        wr_state_q <= WR_DATA;
                    end
                end
                WR_DATA: begin
                    if (axi_cfg_req_i.w_valid) begin
                        // Update MMIO register on matching byte lanes (32b & 64b safe)
                        unique case (wr_addr_q[7:3])
                            5'd0: begin
                                for (int b = 0; b < 8; b++) begin
                                    if (axi_cfg_req_i.w.strb[b]) begin
                                        src_addr_q[8*b +: 8] <= axi_cfg_req_i.w.data[8*b +: 8];
                                    end
                                end
                            end
                            5'd1: begin
                                for (int b = 0; b < 8; b++) begin
                                    if (axi_cfg_req_i.w.strb[b]) begin
                                        dst_addr_q[8*b +: 8] <= axi_cfg_req_i.w.data[8*b +: 8];
                                    end
                                end
                            end
                            5'd2: begin
                                for (int b = 0; b < 4; b++) begin
                                    if (axi_cfg_req_i.w.strb[b]) begin
                                        num_bytes_q[8*b +: 8] <= axi_cfg_req_i.w.data[8*b +: 8];
                                    end
                                end
                            end
                            5'd3: begin
                                for (int b = 0; b < 4; b++) begin
                                    if (axi_cfg_req_i.w.strb[b]) begin
                                        conf_q[8*b +: 8] <= axi_cfg_req_i.w.data[8*b +: 8];
                                    end
                                end
                            end
                            5'd7: begin
                                for (int b = 0; b < 8; b++) begin
                                    if (axi_cfg_req_i.w.strb[b]) begin
                                        q_dst_addr_q[8*b +: 8] <= axi_cfg_req_i.w.data[8*b +: 8];
                                    end
                                end
                            end
                            5'd8: begin
                                for (int b = 0; b < 4; b++) begin
                                    if (axi_cfg_req_i.w.strb[b]) begin
                                        q_num_bytes_q[8*b +: 8] <= axi_cfg_req_i.w.data[8*b +: 8];
                                    end
                                end
                                for (int b = 0; b < 4; b++) begin
                                    if (axi_cfg_req_i.w.strb[b + 4]) begin
                                        q_conf_q[8*b +: 8] <= axi_cfg_req_i.w.data[8*(b + 4) +: 8];
                                    end
                                end
                            end
                            5'd9: begin
                                // Upper 32b = Q_SRC_HI; Lower 32b push handled via q_push_event_w
                                for (int b = 0; b < 4; b++) begin
                                    if (axi_cfg_req_i.w.strb[b + 4]) begin
                                        q_src_hi_q[8*b +: 8] <= axi_cfg_req_i.w.data[8*(b + 4) +: 8];
                                    end
                                end
                            end
                            5'd11: begin
                                if (axi_cfg_req_i.w.strb[0]) begin
                                    if (axi_cfg_req_i.w.data[1]) begin
                                        q_en_q <= 1'b0;
                                    end else begin
                                        q_en_q <= axi_cfg_req_i.w.data[0];
                                    end
                                end
                            end
                            default: ;
                        endcase

                        if (axi_cfg_req_i.w.last) begin
                            wr_state_q <= WR_RESP;
                        end
                    end
                end
                WR_RESP: begin
                    if (axi_cfg_req_i.b_ready) begin
                        wr_state_q <= WR_IDLE;
                    end
                end
                default: wr_state_q <= WR_IDLE;
            endcase

            // Read FSM (Immediate transfer launch via NEXT_ID)
            unique case (rd_state_q)
                RD_IDLE: begin
                    if (axi_cfg_req_i.ar_valid) begin
                        rd_id_q    <= axi_cfg_req_i.ar.id;
                        rd_len_q   <= axi_cfg_req_i.ar.len;
                        rd_data_q  <= rd_mux_data;
                        rd_resp_q  <= rd_mux_resp;
                        rd_state_q <= RD_DATA;

                        if (launch_req) begin
                            be_req_valid_q <= 1'b1;
                            be_req_q       <= build_idma_req(
                                src_addr_q, dst_addr_q, num_bytes_q, conf_q[15:0]
                            );
                        end
                    end
                end
                RD_DATA: begin
                    if (axi_cfg_req_i.r_ready) begin
                        if (rd_len_q == 8'd0) begin
                            rd_state_q <= RD_IDLE;
                        end else begin
                            rd_len_q <= rd_len_q - 8'd1;
                        end
                    end
                end
                default: rd_state_q <= RD_IDLE;
            endcase

            // Autonomous Descriptor Queue Issue (only when no immediate launch this cycle)
            if (q_pop_event_w) begin
                be_req_valid_q <= 1'b1;
                q_inflight_q   <= 1'b1;
                be_req_q       <= build_idma_req(
                    q_mem_q[q_rptr_q].src_addr,
                    q_mem_q[q_rptr_q].dst_addr,
                    q_mem_q[q_rptr_q].length,
                    q_mem_q[q_rptr_q].conf
                );
            end

            // Update Queue FIFO & Trigger Credit Counters atomically
            if (q_clear_event_w) begin
                q_wptr_q      <= '0;
                q_rptr_q      <= '0;
                q_count_q     <= '0;
                q_trig_seen_q <= 8'd0;
                q_trig_cred_q <= 8'd0;
                q_inflight_q  <= 1'b0;
            end else begin
                if (q_push_event_w && (q_count_q < (QPtrW+1)'(DescQueueDepth))) begin
                    q_mem_q[q_wptr_q] <= '{
                        src_addr:  {q_src_hi_q, q_push_src_lo_w},
                        dst_addr:  q_dst_addr_q,
                        length:    q_num_bytes_q,
                        conf:      q_conf_q[15:0],
                        wait_trig: q_push_wait_trig_w
                    };
                    q_wptr_q <= q_wptr_q + QPtrW'(1);
                end
                if (q_pop_event_w) begin
                    q_rptr_q <= q_rptr_q + QPtrW'(1);
                end

                unique case ({q_push_event_w && (q_count_q < (QPtrW+1)'(DescQueueDepth)), q_pop_event_w})
                    2'b10:   q_count_q <= q_count_q + (QPtrW+1)'(1);
                    2'b01:   q_count_q <= q_count_q - (QPtrW+1)'(1);
                    default: q_count_q <= q_count_q;
                endcase

                // Track total trigger pulses seen while queue is armed/active
                if (trig_i && q_en_q && (q_trig_seen_q != 8'hFF)) begin
                    q_trig_seen_q <= q_trig_seen_q + 8'd1;
                end

                // Trigger credit counter (increment on trig_i when enabled, decrement on wait_trig pop)
                unique case ({trig_i && q_en_q, q_consume_cred_w})
                    2'b10: begin
                        if (q_trig_cred_q != 8'hFF) begin
                            q_trig_cred_q <= q_trig_cred_q + 8'd1;
                        end
                    end
                    2'b01: begin
                        if (q_trig_cred_q != 8'd0) begin
                            q_trig_cred_q <= q_trig_cred_q - 8'd1;
                        end
                    end
                    default: q_trig_cred_q <= q_trig_cred_q;
                endcase
            end
        end
    end

    // -------------------------------------------------------------------------
    // PULP iDMA RW-AXI Backend Instance
    // -------------------------------------------------------------------------
    axi_mst_req_t axi_read_req_w, axi_write_req_w;

    idma_backend_rw_axi #(
        .DataWidth            ( AxiDataWidth                ),
        .AddrWidth            ( AxiAddrWidth                ),
        .UserWidth            ( AxiMstUserW                 ),
        .AxiIdWidth           ( AxiMstIdWidth               ),
        .NumAxInFlight        ( NumAxInFlight               ),
        .BufferDepth          ( BufferDepth                 ),
        .TFLenWidth           ( 32'd32                      ),
        .MemSysDepth          ( 32'd0                       ),
        .BurstLen             ( 4'd8                        ), // 256-beat max bursts
        .CombinedShifter      ( 1'b0                        ),
        .EnableCompute        ( 1'b0                        ),
        .RAWCouplingAvail     ( 1'b1                        ),
        .MaskInvalidData      ( 1'b1                        ),
        .HardwareLegalizer    ( 1'b1                        ),
        .RejectZeroTransfers  ( 1'b1                        ),
        .ErrorCap             ( idma_pkg::NO_ERROR_HANDLING ),
        .PrintFifoInfo        ( 1'b0                        ),
        .idma_req_t           ( idma_req_t                  ),
        .idma_rsp_t           ( idma_rsp_t                  ),
        .idma_eh_req_t        ( idma_pkg::idma_eh_req_t     ),
        .idma_busy_t          ( idma_pkg::idma_busy_t       ),
        .axi_req_t            ( axi_mst_req_t               ),
        .axi_rsp_t            ( axi_mst_rsp_t               ),
        .read_meta_channel_t  ( read_meta_channel_t         ),
        .write_meta_channel_t ( write_meta_channel_t        )
    ) i_idma_backend (
        .clk_i           ( clk_i           ),
        .rst_ni          ( rst_ni          ),
        .idma_req_i      ( be_req_q        ),
        .req_valid_i     ( be_req_valid_q  ),
        .req_ready_o     ( be_req_ready_w  ),
        .idma_rsp_o      ( be_rsp_w        ),
        .rsp_valid_o     ( be_rsp_valid_w  ),
        .rsp_ready_i     ( 1'b1            ),
        .idma_eh_req_i   ( '0              ),
        .eh_req_valid_i  ( 1'b0            ),
        .eh_req_ready_o  ( /* unused */    ),
        .axi_read_req_o  ( axi_read_req_w  ),
        .axi_read_rsp_i  ( axi_mst_rsp_i   ),
        .axi_write_req_o ( axi_write_req_w ),
        .axi_write_rsp_i ( axi_mst_rsp_i   ),
        .busy_o          ( be_busy_w       )
    );

    // Join independent Read (AR/R) and Write (AW/W/B) AXI channels into one master port
    always_comb begin
        axi_mst_req_o          = axi_write_req_w;
        axi_mst_req_o.ar       = axi_read_req_w.ar;
        axi_mst_req_o.ar_valid = axi_read_req_w.ar_valid;
        axi_mst_req_o.r_ready  = axi_read_req_w.r_ready;
    end

    assign busy_o = (|be_busy_w) || be_req_valid_q || q_busy_w;

endmodule
