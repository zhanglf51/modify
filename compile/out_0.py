#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
提取TXT文件中两个标记之间的数据
"""


def extract_between_markers(input_file, output_file, marker="#  0"):
    """
    提取两个相同标记之间的数据

    参数:
        input_file: 输入文件路径
        output_file: 输出文件路径
        marker: 标记字符串（默认 "#  0"）
    """

    with open(input_file, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    # 查找所有标记的位置
    marker_positions = []
    for i, line in enumerate(lines):
        if marker in line:
            marker_positions.append(i)

    print(f"找到 {len(marker_positions)} 个标记")

    if len(marker_positions) < 2:
        print("错误：至少需要2个标记才能提取中间数据")
        return

    # 提取第一个和第二个标记之间的内容（不包括标记行本身）
    start = marker_positions[0] + 1  # 第一个标记的下一行
    end = marker_positions[1]  # 第二个标记的前一行

    extracted_data = lines[start:end]

    # 写入输出文件
    with open(output_file, 'w', encoding='utf-8') as f:
        f.writelines(extracted_data)

    print(f"提取完成！")
    print(f"输入文件: {input_file}")
    print(f"输出文件: {output_file}")
    print(f"提取行数: {len(extracted_data)}")
    print(f"起始行号: {start + 1}")
    print(f"结束行号: {end}")


# ========== 直接运行 ==========
input_file = r"C:\Users\adm\Desktop\yolodebug\Neural-Network-Accelerator-main_modify\compile\simulation_data\output.txt"
output_file = r"C:\Users\adm\Desktop\output0.txt"

extract_between_markers(input_file, output_file, marker="#  0")
