#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
提取TXT文件中两个标记之间的数据，去掉中间的分割标记
"""

import re


def extract_between_markers(input_file, output_file, start_num=0, end_num=76):
    """
    提取 # 0 到 # 76 之间的数据，去掉中间分割标记，保存为1个txt文件

    参数:
        input_file: 输入文件路径
        output_file: 输出文件路径
        start_num: 起始标记编号（默认 0）
        end_num: 结束标记编号（默认 76）
    """

    with open(input_file, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    # 匹配标记行的正则表达式（# 后跟空格和数字）
    marker_pattern = re.compile(r'^#\s+(\d+)\s*$')

    # 查找起始和结束标记的位置（找第一个匹配的）
    start_pos = None
    end_pos = None

    for i, line in enumerate(lines):
        match = marker_pattern.match(line.strip())
        if match:
            num = int(match.group(1))
            # 只记录第一个 # 0
            if num == start_num and start_pos is None:
                start_pos = i
            # 找到起始标记后，再找第一个 # 76
            elif num == end_num and start_pos is not None and end_pos is None:
                end_pos = i
                break  # 找到后立即退出

    if start_pos is None:
        print(f"错误：未找到起始标记 # {start_num}")
        return
    if end_pos is None:
        print(f"错误：未找到结束标记 # {end_num}")
        return

    print(f"找到起始标记 # {start_num} 在第 {start_pos + 1} 行")
    print(f"找到结束标记 # {end_num} 在第 {end_pos + 1} 行")

    # 提取数据，去掉所有分割标记行
    extracted_data = []
    for line in lines[start_pos + 1: end_pos]:
        # 跳过分割标记行（# 数字 格式的行）
        if not marker_pattern.match(line.strip()):
            extracted_data.append(line)

    # 写入输出文件
    with open(output_file, 'w', encoding='utf-8') as f:
        f.writelines(extracted_data)

    print(f"\n提取完成！")
    print(f"输入文件: {input_file}")
    print(f"输出文件: {output_file}")
    print(f"提取行数: {len(extracted_data)}")


# ========== 直接运行 ==========
input_file = r"C:\Users\adm\Desktop\Neural-Network-Accelerator-main_modify\compile\simulation_data\output.txt"
output_file = r"C:\Users\adm\Desktop\output76.txt"

extract_between_markers(input_file, output_file, start_num=0, end_num=76)