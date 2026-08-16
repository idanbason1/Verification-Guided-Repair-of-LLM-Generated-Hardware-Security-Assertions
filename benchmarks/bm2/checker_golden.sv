module bm2_checker (
    input logic clk,
    input logic rst,
    input logic walk_req,
    input logic red,
    input logic yellow,
    input logic green
);

    a_red_only_after_yellow: assert property (
        @(posedge clk)
        disable iff (rst)
        (red && ($past(red) == 1'b0))
        |->
        ($past(yellow) == 1'b1)
    );

endmodule
