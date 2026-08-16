module tb;

    logic clk = 0;
    logic rst = 1;
    logic walk_req = 0;

    logic red;
    logic yellow;
    logic green;

    traffic_controller dut (
        .clk(clk),
        .rst(rst),
        .walk_req(walk_req),
        .red(red),
        .yellow(yellow),
        .green(green)
    );

    bm2_checker u_checker (
    	.clk(clk),
    	.rst(rst),
    	.walk_req(walk_req),
    	.red(red),
    	.yellow(yellow),
    	.green(green)
    );
    always #5 clk = ~clk;

    initial begin

        $display("Starting BM2 simulation");

        // Reset
        repeat (2) @(posedge clk);

        @(negedge clk);
        rst = 0;

        // RED -> GREEN
        @(posedge clk);

        // Request pedestrian crossing while GREEN.
        @(negedge clk);
        walk_req = 1;

        @(posedge clk);

        @(negedge clk);
        walk_req = 0;

        // Correct DUT:
        // GREEN -> YELLOW -> RED
        //
        // Buggy DUT:
        // GREEN -> RED

        repeat (3) @(posedge clk);

        $display("BM2 simulation completed");
        $finish;

    end

endmodule
