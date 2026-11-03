// Drive the generated k8 k_controller: IDLE 3 cycles, EXEC 12 cycles, IDLE, EXEC again.
module tb_kc;
  import pea_pkg::*;
  logic clk = 0, rst_n = 0;
  state_t st;
  loop_pipeline_info_t lp;
  logic [N_CFG_ADDR_BITS-1:0] cnt, cnt_d;
  logic sd;
  k_controller dut(.clk_i(clk), .rst_n_i(rst_n), .state_i(st), .reg_lp_info_i(lp),
                   .count_pke_o(cnt), .count_pke_d_o(cnt_d), .start_d_o(sd));
  always #1 clk = ~clk;
  task automatic run(input int lenp, input int lenk);
    lp = '0; lp.len_p = lenp; lp.len_k = lenk;
    st = IDLE; repeat (3) @(posedge clk);
    st = EXEC;
    for (int c = 0; c < 12; c++) begin @(posedge clk); #0.1 $write("%0d ", cnt); end
    $display("   <- count_pke per EXEC cycle, len_p=%0d len_k=%0d", lenp, lenk);
    st = IDLE;
  endtask
  initial begin
    st = IDLE; lp = '0; repeat (2) @(posedge clk); rst_n = 1;
    run(0, 0); run(0, 3); run(2, 3); run(5, 7); run(3, 0);
    $finish;
  end
endmodule
