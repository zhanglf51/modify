/*
    created by  : <Xidian University>
    created date: 2024-09-24
    author      : <zhiquan huang>
*/
`timescale 1ns/100fs

`include "../../parameters.v"

module feature_row_Cache #(
    parameter FEATURE_WIDTH     = `FEATURE_WIDTH,
    parameter PE_CORE_NUM       = `PE_CORE_NUM,
    parameter FETURE_DATA_WIDTH = `PE_CORE_NUM * `FEATURE_WIDTH,
    parameter POOL_DATA_WIDTH   = 5 * `FEATURE_WIDTH
)(
    input                           system_clk            ,
    input                           rst_n                 ,
    // input data path
    input [FETURE_DATA_WIDTH-1:0]   feature_output_data   ,
    input                           feature_output_valid  ,
    // output data path
    output[FETURE_DATA_WIDTH*3-1:0] feature_cache_data    ,
    output[POOL_DATA_WIDTH*8-1:0]   pool_cache_data       ,
    output                          feature_cache_valid   ,
    // input control signal
    input                           rebuild_structure     ,
    input [9:0]                     col_size              
);

// IC=8: 8个cache，每个存储4行 (原为16个cache，每个存2行)
localparam CACHE_ROWS = 4;  // 每个cache存储4行

wire [FEATURE_WIDTH-1:0]           feature_data_depacked[PE_CORE_NUM-1:0];
wire [FEATURE_WIDTH*CACHE_ROWS-1:0] feature_data_cache_in[PE_CORE_NUM-1:0];
wire [FEATURE_WIDTH*CACHE_ROWS-1:0] feature_data_cache_out[PE_CORE_NUM-1:0];

// depack input data
genvar i;
generate
    for (i=0; i<PE_CORE_NUM; i=i+1) begin : gen_depack
        assign feature_data_depacked[i] = feature_output_data[(i+1)*FEATURE_WIDTH-1:i*FEATURE_WIDTH];
    end
endgenerate

// Cache fifo - IC=8: 8个cache，每个存储4行
generate
    for (i=0; i<PE_CORE_NUM; i=i+1) begin : gen_fifo
        ram_base_shift_register_for_cache #(
            .CACHE_ROWS ( CACHE_ROWS )
        ) u_ram_base_shift_register_for_cache(
            .system_clk 	( system_clk                ),
            .rst_n      	( rst_n                     ),
            .wr_en      	( feature_output_valid      ),
            .wr_data    	( feature_data_cache_in[i]  ),
            .rd_data    	( feature_data_cache_out[i] ),
            .shift_size 	( col_size                  )
        );

        // cache输入: 将当前行移入，移出最老的行
        // cache_out[63:48]=row3, [47:32]=row2, [31:16]=row1, [15:0]=row0_delayed
        // cache_in: {row2, row1, row0_delayed, new_input} = 48bit + 16bit = 64bit
        assign feature_data_cache_in[i] = {feature_data_cache_out[i][FEATURE_WIDTH*3-1:0], feature_data_depacked[i]};
        
        // 卷积输出: 3行 (row0=current, row1=cache[15:0], row2=cache[31:16])
        assign feature_cache_data[(i+1)*FEATURE_WIDTH*3-1:i*FEATURE_WIDTH*3] = {
            feature_data_depacked[i],                              // row0 (当前输入)
            feature_data_cache_out[i][FEATURE_WIDTH-1:0],          // row1
            feature_data_cache_out[i][FEATURE_WIDTH*2-1:FEATURE_WIDTH]  // row2
        };
    end
endgenerate

assign feature_cache_valid = feature_output_valid;

// just for debug
wire [FEATURE_WIDTH*3-1:0] feature_cache_data_depacked[PE_CORE_NUM-1:0];
wire [FEATURE_WIDTH-1:0] feature_cache_data_depacked_line[2:0];
generate if (`debug == 1)
    for (i=0; i<PE_CORE_NUM; i=i+1) begin : gen_depack_cache_data
        assign feature_cache_data_depacked[i] = feature_cache_data[(i+1)*FEATURE_WIDTH*3-1:i*FEATURE_WIDTH*3];
    end

    for (i=0; i<3; i=i+1) begin : gen_depack_cache_data_line
        assign feature_cache_data_depacked_line[i] = feature_cache_data_depacked[0][i*FEATURE_WIDTH+:FEATURE_WIDTH];
    end
endgenerate

// 5-row pool cache output - IC=8: 从4行cache + 当前输入获取5行
// cache_out: [63:48]=row4, [47:32]=row3, [31:16]=row2, [15:0]=row1
// pool需要: row4, row3, row2, row1, row0(当前输入)
wire [POOL_DATA_WIDTH-1:0] pool_cache_data_depacked[PE_CORE_NUM-1:0];
generate
    for (i=0; i<PE_CORE_NUM; i=i+1) begin : gen_depack_pool_data
        assign pool_cache_data_depacked[i] = {
            feature_data_cache_out[i][FEATURE_WIDTH*4-1:FEATURE_WIDTH*3],  // row4
            feature_data_cache_out[i][FEATURE_WIDTH*3-1:FEATURE_WIDTH*2],  // row3
            feature_data_cache_out[i][FEATURE_WIDTH*2-1:FEATURE_WIDTH],    // row2
            feature_data_cache_out[i][FEATURE_WIDTH-1:0],                  // row1
            feature_data_depacked[i]                                       // row0 (当前输入)
        };
        assign pool_cache_data[i*POOL_DATA_WIDTH+:POOL_DATA_WIDTH] = pool_cache_data_depacked[i];
    end
endgenerate


endmodule