module tb;

    logic clk = 0;
    logic rst = 1;
    logic lock = 0;
    logic w_en = 0;
    logic data_in = 0;
    logic data;

    lock_reg dut (
        .clk(clk),
        .rst(rst),
        .lock(lock),
        .w_en(w_en),
        .data_in(data_in),
        .data(data)
    );

    bm1_checker u_checker (
    	.clk(clk),
    	.rst(rst),
    	.lock(lock),
    	.w_en(w_en),
    	.data_in(data_in),
    	.data(data)
    );

    always #5 clk = ~clk;

    initial begin
        $display("Starting BM1 simulation");

        // Keep reset active for two clock cycles.
        repeat (2) @(posedge clk);

        @(negedge clk);
        rst = 0;

        // Legal write while unlocked.
        lock    = 0;
        w_en    = 1;
        data_in = 1;

        @(posedge clk);

        @(negedge clk);
        w_en = 0;

        @(posedge clk);

        // Try to modify data while locked.
        @(negedge clk);
        lock    = 1;
        w_en    = 1;
        data_in = 0;

        @(posedge clk);

        @(negedge clk);
        w_en = 0;

        // Give the assertion another clock cycle to observe the change.
        repeat (2) @(posedge clk);

        $display("BM1 simulation completed");
        $finish;
    end

endmodule
