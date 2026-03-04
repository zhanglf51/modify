#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BIN文件转TXT工具
"""

def bin_to_txt(input_file, output_file, data_width=8):
    byte_width = data_width // 8
    hex_digits = data_width // 4

    # 读取二进制文件
    with open(input_file, 'rb') as f:
        data = f.read()

    # 补零对齐
    if len(data) % byte_width != 0:
        data += b'\x00' * (byte_width - len(data) % byte_width)

    # 转换并写入
    with open(output_file, 'w') as f:
        for i in range(0, len(data), byte_width):
            value = int.from_bytes(data[i:i+byte_width], byteorder='little')
            f.write(format(value, f'0{hex_digits}x') + '\n')

    print(f"转换完成!")
    print(f"输入: {input_file}")
    print(f"输出: {output_file}")
    print(f"位宽: {data_width}bit")
    print(f"数据个数: {len(data)//byte_width}")


# ========== 直接运行 ==========
input_file = r"C:\Users\adm\Desktop\yolo.bin"
output_file = r"C:\Users\adm\Desktop\yolo.txt"

# input_file = r"C:\Users\adm\Desktop\all_layers.bin"
# output_file = r"C:\Users\adm\Desktop\all_layers.txt"
data_width = 512  # 可改为 16 或 32

bin_to_txt(input_file, output_file, data_width)
