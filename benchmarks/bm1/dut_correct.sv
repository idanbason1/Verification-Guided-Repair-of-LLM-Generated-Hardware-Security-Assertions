module lock_reg (
    input  logic clk,
    input  logic rst,
    input  logic lock,
    input  logic w_en,
    input  logic data_in,
    output logic data
);

    always_ff @(posedge clk) begin
        if (rst)
            data <= 1'b0;
        else if (w_en && !lock)
            data <= data_in;
    end

endmodule
