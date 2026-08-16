module bm1_checker (
    input logic clk,
    input logic rst,
    input logic lock,
    input logic w_en,
    input logic data_in,
    input logic data
);

    a_lock_protect: assert property (
        @(posedge clk)
        disable iff (rst)
        (data != $past(data)) |-> ($past(lock) == 1'b0)
    );

endmodule
