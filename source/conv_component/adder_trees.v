/*
    created by  : <Xidian University>
    created date: 2024-09-24
    author      : <zhiquan huang>
*/
`timescale 1ns/100fs

`include "../../parameters.v"

module add_tree #(
    parameter STAGES_NUM        = 3,  // 原为4级，现为3级
    parameter MAC_OUTPUT_WIDTH  = `MAC_OUTPUT_WIDTH,
    parameter PE_CORE_NUM       = `PE_CORE_NUM  // 8
)(
    input                               system_clk ,       
    input                               rst_n      ,       
    input  [PE_CORE_NUM*MAC_OUTPUT_WIDTH-1 : 0]  in_data    ,  // 原为16*，现为8*
    output [MAC_OUTPUT_WIDTH-1 : 0]     data_out   
);

// 缓存数据 - 8个输入 (原为16个)
reg  signed[MAC_OUTPUT_WIDTH-1:0] data_reg   [PE_CORE_NUM-1:0];
wire [MAC_OUTPUT_WIDTH-1:0]       data_spilt [PE_CORE_NUM-1:0];

generate
    genvar i;
    for (i = 0; i < PE_CORE_NUM; i=i+1) begin : stage0_gen
        assign data_spilt[i] = in_data[MAC_OUTPUT_WIDTH*(i+1)-1:MAC_OUTPUT_WIDTH*i];
        always @(posedge system_clk or negedge rst_n) begin
            if (!rst_n) begin
                data_reg[i] <= 1'b0;
            end
            else begin
                data_reg[i] <= data_spilt[i];
            end
        end
    end
endgenerate

// stage 1: 8→4
reg signed[MAC_OUTPUT_WIDTH-1:0] data_stage1 [3:0];

generate
    for (i = 0; i < 4; i=i+1) begin : stage1
        always @(posedge system_clk or negedge rst_n) begin
            if (!rst_n) begin
                data_stage1[i] <= 1'b0;
            end
            else begin
                data_stage1[i] <= data_reg[i*2] + data_reg[i*2+1];
            end
        end
    end
endgenerate

// stage 2: 4→2
reg signed[MAC_OUTPUT_WIDTH-1:0] data_stage2 [1:0];

generate
    for (i = 0; i < 2; i=i+1) begin : stage2
        always @(posedge system_clk or negedge rst_n) begin
            if (!rst_n) begin
                data_stage2[i] <= 1'b0;
            end
            else begin
                data_stage2[i] <= data_stage1[i*2] + data_stage1[i*2+1];
            end
        end
    end
endgenerate

// stage 3: 2→1
reg signed[MAC_OUTPUT_WIDTH-1:0] data_stage3;

always @(posedge system_clk or negedge rst_n) begin
    if (!rst_n) begin
        data_stage3 <= 1'b0;
    end
    else begin
        data_stage3 <= data_stage2[0] + data_stage2[1];
    end
end

// IC=8: 增加一级输出寄存器，保持与原16输入add_tree相同的流水线延迟
reg signed[MAC_OUTPUT_WIDTH-1:0] data_stage4;

always @(posedge system_clk or negedge rst_n) begin
    if (!rst_n) begin
        data_stage4 <= 1'b0;
    end
    else begin
        data_stage4 <= data_stage3;
    end
end

// output
assign data_out = data_stage4;

endmodule