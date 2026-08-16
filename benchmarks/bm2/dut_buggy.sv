module traffic_controller (
    input  logic clk,
    input  logic rst,
    input  logic walk_req,
    output logic red,
    output logic yellow,
    output logic green
);

    typedef enum logic [1:0] {
        RED    = 2'b00,
        GREEN  = 2'b01,
        YELLOW = 2'b10
    } state_t;

    state_t state;

    always_ff @(posedge clk) begin
        if (rst) begin
            state <= RED;
        end
        else begin
            case (state)

                RED: begin
                    state <= GREEN;
                end

                GREEN: begin
                    if (walk_req)
                        state <= RED;       // BUG: skips YELLOW
                    else
                        state <= GREEN;
                end

                YELLOW: begin
                    state <= RED;
                end

                default: begin
                    state <= RED;
                end

            endcase
        end
    end

    always_comb begin
        red    = (state == RED);
        yellow = (state == YELLOW);
        green  = (state == GREEN);
    end

endmodule
