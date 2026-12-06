// Lightweight CVA6 SoC wrapper for PULP iDMA (64-bit AXI4 RW backend)
// Exposes an AXI4 MMIO slave config port (supporting 32-bit and 64-bit accesses)
// and a 64-bit AXI4 master port for high-speed DMA burst transfers.
//
// MMIO Register Map (8-byte slots, RV32 32-bit word accessible):
//   0x00 : SRC_ADDR_LO (RW) - Lower 32 bits of source address
//   0x04 : SRC_ADDR_HI (RW) - Upper 32 bits of source address
//   0x08 : DST_ADDR_LO (RW) - Lower 32 bits of destination address
//   0x0C : DST_ADDR_HI (RW) - Upper 32 bits of destination address
//   0x10 : NUM_BYTES   (RW) - Transfer length in bytes
//   0x18 : CONF        (RW) - [0] decouple_aw, [1] decouple_rw,
//                             [2] src_reduce_len, [3] dst_reduce_len,
//                             [6:4] src_max_llen, [9:7] dst_max_llen,
//                             [15:12] axi_id
//   0x20 : NEXT_ID     (RO) - Reading launches transfer (if num_bytes != 0 and queue has space)
//                             and returns assigned transfer ID (0 if rejected/busy).
//   0x28 : DONE_ID     (RO) - Most recently completed transfer ID (reset value 1).
//   0x30 : STATUS      (RO) - [0] busy (|busy_flags), [1] error_seen, [15:8] raw busy flags

`include "idma/typedef.svh"

module idma_cva6_top #(
    parameter int unsigned AxiDataWidth  = 32'd64,
    parameter int unsigned AxiAddrWidth  = 32'd64,
    parameter int unsigned AxiSlvIdWidth = 32'd6,
    parameter int unsigned AxiMstIdWidth = 32'd4,
    parameter int unsigned AxiMstUserW   = 32'd1,
    parameter int unsigned NumAxInFlight = 32'd4,
    parameter int unsigned BufferDepth   = 32'd4,
    parameter type axi_slv_req_t         = logic,
    parameter type axi_slv_rsp_t         = logic,
    parameter type axi_mst_req_t         = logic,
    parameter type axi_mst_rsp_t         = logic,
    parameter type axi_ar_chan_t         = logic,
    parameter type axi_aw_chan_t         = logic
) (
    input  logic         clk_i,
    input  logic         rst_ni,

    // MMIO Config Port (SoC XBAR Master -> iDMA Slave)
    input  axi_slv_req_t axi_cfg_req_i,
    output axi_slv_rsp_t axi_cfg_rsp_o,

    // High-bandwidth Master Port (iDMA Master -> SoC XBAR Slave)
    output axi_mst_req_t axi_mst_req_o,
    input  axi_mst_rsp_t axi_mst_rsp_i,

    // Busy indicator
    output logic         busy_o
);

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

    // -------------------------------------------------------------------------
    // MMIO Registers & State
    // -------------------------------------------------------------------------
    logic [63:0] src_addr_q, dst_addr_q;
    logic [31:0] num_bytes_q;
    logic [31:0] conf_q;
    logic        err_seen_q;

    logic [31:0] next_id_w, completed_id_w;
    logic        id_issue_w, id_retire_w;

    idma_req_t            be_req_q;
    logic                 be_req_valid_q;
    logic                 be_req_ready_w;
    idma_rsp_t            be_rsp_w;
    logic                 be_rsp_valid_w;
    idma_pkg::idma_busy_t be_busy_w;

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
                // NEXT_ID: launch only if backend can accept immediately and length != 0
                if (!be_req_valid_q && (num_bytes_q != 32'd0)) begin
                    launch_req  = 1'b1;
                    rd_mux_data = {32'd0, next_id_w};
                end else begin
                    rd_mux_data = 64'd0;
                end
            end
            5'd5: rd_mux_data = {32'd0, completed_id_w};
            5'd6: rd_mux_data = {48'd0, be_busy_w, 6'd0, err_seen_q, |be_busy_w};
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
        end else begin
            // Clear request valid once accepted by iDMA backend
            if (be_req_valid_q && be_req_ready_w) begin
                be_req_valid_q <= 1'b0;
            end

            // Track backend errors
            if (be_rsp_valid_w && be_rsp_w.error) begin
                err_seen_q <= 1'b1;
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

            // Read FSM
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
                            be_req_q       <= '{
                                length:     num_bytes_q,
                                src_addr:   src_addr_q,
                                dst_addr:   dst_addr_q,
                                scale_addr: '0,
                                user:       '0,
                                opt: '{
                                    src_protocol: idma_pkg::AXI,
                                    dst_protocol: idma_pkg::AXI,
                                    src_head:     '0,
                                    dst_head:     '0,
                                    axi_id:       mst_id_t'(conf_q[15:12]),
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
                                        decouple_aw:    conf_q[0],
                                        decouple_rw:    conf_q[1],
                                        src_max_llen:   conf_q[6:4],
                                        dst_max_llen:   conf_q[9:7],
                                        src_reduce_len: conf_q[2],
                                        dst_reduce_len: conf_q[3]
                                    },
                                    compute: '0,
                                    last:    1'b1
                                }
                            };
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

    assign busy_o = (|be_busy_w) || be_req_valid_q;

endmodule
