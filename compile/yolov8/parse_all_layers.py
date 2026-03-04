"""
parse_all_layers_fixed.py
修正字节序后解析all_layers.bin
"""

import numpy as np
import os

LAYERS = [
    (0, "Conv_Q0", 0x06800000, 2400.0),
    (1, "Conv_Q1", 0x06a58000, 1200.0),
    (2, "C2f_Q0.conv1", 0x06b84000, 1200.0),
    (3, "C2f_Q0.Bottle0.conv1", 0x06d46000, 600.0),
    (4, "C2f_Q0.Bottle0.conv2", 0x06cb0000, 600.0),
    (6, "C2f_Q0.conv2", 0x06ddc000, 1200.0),
    (7, "Conv_Q2", 0x06f08000, 608.0),
    (8, "C2f_Q1.conv1", 0x06fa0000, 608.0),
    (9, "C2f_Q1.Bottle0.conv1", 0x070d0000, 304.0),
    (10, "C2f_Q1.Bottle0.conv2", 0x07038000, 304.0),
    (12, "C2f_Q1.Bottle1.conv1", 0x0711c000, 304.0),
    (13, "C2f_Q1.Bottle1.conv2", 0x07084000, 304.0),
    (15, "C2f_Q1.conv2", 0x076e8000, 608.0),
    (16, "Conv_Q3", 0x07168000, 320.0),
    (17, "C2f_Q2.conv1", 0x071b8000, 320.0),
    (18, "C2f_Q2.Bottle0.conv1", 0x07258000, 160.0),
    (19, "C2f_Q2.Bottle0.conv2", 0x07208000, 160.0),
    (21, "C2f_Q2.Bottle1.conv1", 0x07280000, 160.0),
    (22, "C2f_Q2.Bottle1.conv2", 0x07230000, 160.0),
    (24, "C2f_Q2.conv2", 0x074c8000, 320.0),
    (25, "Conv_Q4", 0x072a8000, 256.0),
    (26, "C2f_Q3.conv1", 0x072e8000, 256.0),
    (27, "C2f_Q3.Bottle0.conv1", 0x07348000, 128.0),
    (28, "C2f_Q3.Bottle0.conv2", 0x07328000, 128.0),
    (30, "C2f_Q3.conv2", 0x07368000, 256.0),
    (31, "SPPF_Q.conv1", 0x073a8000, 128.0),
    (32, "SPPF_Q.maxpool1", 0x073c8000, 128.0),
    (33, "SPPF_Q.maxpool2", 0x073e8000, 128.0),
    (34, "SPPF_Q.maxpool3", 0x07408000, 128.0),
    (35, "SPPF_Q.conv2", 0x07ad0000, 256.0),
    (36, "UPSAMPLE0", 0x07428000, 640.0),
    (37, "C2f_Q4.conv1", 0x07518000, 320.0),
    (38, "C2f_Q4.Bottle0.conv1", 0x07590000, 160.0),
    (39, "C2f_Q4.Bottle0.conv2", 0x07568000, 160.0),
    (40, "C2f_Q4.conv2", 0x07970000, 320.0),
    (41, "UPSAMPLE1", 0x075b8000, 1216.0),
    (42, "C2f_Q5.conv1", 0x07780000, 608.0),
    (43, "C2f_Q5.Bottle0.conv1", 0x07864000, 304.0),
    (44, "C2f_Q5.Bottle0.conv2", 0x07818000, 304.0),
    (45, "C2f_Q5.conv2", 0x078b0000, 608.0),
    (46, "Conv_Q5", 0x07948000, 160.0),
    (47, "C2f_Q6.conv1", 0x079c0000, 320.0),
    (48, "C2f_Q6.Bottle0.conv1", 0x07a38000, 160.0),
    (49, "C2f_Q6.Bottle0.conv2", 0x07a10000, 160.0),
    (50, "C2f_Q6.conv2", 0x07a60000, 320.0),
    (51, "Conv_Q6", 0x07ab0000, 128.0),
    (52, "C2f_Q7.conv1", 0x07b10000, 256.0),
    (53, "C2f_Q7.Bottle0.conv1", 0x07b70000, 128.0),
    (54, "C2f_Q7.Bottle0.conv2", 0x07b50000, 128.0),
    (55, "C2f_Q7.conv2", 0x07b90000, 256.0),
    (56, "DETECT_Q.Cv2_0_conv1", 0x07bd0000, 608.0),
    (57, "DETECT_Q.Cv2_0_conv2", 0x07c68000, 608.0),
    (58, "DETECT_Q.Cv2_0_conv3", 0x07d00000, 608.0),
    (59, "DETECT_Q.Cv2_1_conv1", 0x07d98000, 160.0),
    (60, "DETECT_Q.Cv2_1_conv2", 0x07dc0000, 160.0),
    (61, "DETECT_Q.Cv2_1_conv3", 0x07de8000, 160.0),
    (62, "DETECT_Q.Cv2_2_conv1", 0x07e10000, 64.0),
    (63, "DETECT_Q.Cv2_2_conv2", 0x07e20000, 64.0),
    (64, "DETECT_Q.Cv2_2_conv3", 0x07e30000, 64.0),
    (65, "DETECT_Q.Cv3_0_conv1", 0x07e40000, 760.0),
    (66, "DETECT_Q.Cv3_0_conv2", 0x07efe000, 760.0),
    (67, "DETECT_Q.Cv3_0_conv3", 0x07fbc000, 760.0),
    (68, "DETECT_Q.Cv3_1_conv1", 0x0807a000, 200.0),
    (69, "DETECT_Q.Cv3_1_conv2", 0x080ac000, 200.0),
    (70, "DETECT_Q.Cv3_1_conv3", 0x080de000, 200.0),
    (71, "DETECT_Q.Cv3_2_conv1", 0x08110000, 80.0),
    (72, "DETECT_Q.Cv3_2_conv2", 0x08124000, 80.0),
    (73, "DETECT_Q.Cv3_2_conv3", 0x08138000, 80.0),
    (74, "DETECT_Q.ChannelSum1", 0x0814c000, 76.0),
    (75, "DETECT_Q.ChannelSum2", 0x0815f000, 20.0),
    (76, "DETECT_Q.ChannelSum3", 0x08164000, 8.0),
]

BASE_ADDR = 0x06800000


def reverse_512bit_words(data_u16):
    """
    将每64字节（32个int16）内的顺序反转
    仿真中 $writememh 输出 mem[511:0]，高位在前
    mrd 读取DDR时低地址在前
    所以每32个int16需要反转
    """
    result = np.copy(data_u16)
    for i in range(0, len(result), 32):
        if i + 32 <= len(result):
            result[i:i + 32] = result[i:i + 32][::-1]
    return result


def parse_all_layers(bin_file, output_dir):
    os.makedirs(output_dir, exist_ok=True)

    with open(bin_file, 'rb') as f:
        raw_bytes = f.read()

    all_data_u16 = np.frombuffer(raw_bytes, dtype=np.uint16)
    all_data_s16 = np.frombuffer(raw_bytes, dtype=np.int16)

    print(f"文件: {bin_file}")
    print(f"总数据量: {len(raw_bytes)} bytes = {len(raw_bytes) / 1024 / 1024:.2f} MB")
    print("=" * 100)
    print(f"{'ID':<4} {'层名称':<35} {'范围':<25} {'非零值':<20} {'状态'}")
    print("-" * 100)

    zero_layers = []
    ok_layers = []

    for layer_id, name, addr, size_kb in LAYERS:
        offset = (addr - BASE_ADDR) // 2
        size = int(size_kb * 1024 // 2)

        if offset < 0 or offset + size > len(all_data_u16):
            print(f"⚠️  跳过 ID:{layer_id} {name}: 超出范围")
            continue

        data_u16 = all_data_u16[offset:offset + size]
        data_s16 = all_data_s16[offset:offset + size]

        # 反转每个512位单元内的字节序
        data_u16_reversed = reverse_512bit_words(data_u16)

        nonzero = np.count_nonzero(data_u16)
        nonzero_pct = 100 * nonzero / len(data_u16)

        if nonzero > 0:
            status = "✓ OK"
            ok_layers.append(name)
        else:
            status = "❌ 全0"
            zero_layers.append(name)

        range_str = f"[{data_s16.min():7d}, {data_s16.max():7d}]"
        nonzero_str = f"{nonzero:7d}/{len(data_u16):7d} ({nonzero_pct:5.1f}%)"

        print(f"{layer_id:<4} {name:<35} {range_str:<25} {nonzero_str:<20} {status}")

        # 保存为仿真格式（使用反转后的数据）
        safe_name = name.replace('.', '_').replace('/', '_')
        txt_path = os.path.join(output_dir, f"{layer_id:02d}_{safe_name}.txt")

        with open(txt_path, 'w', encoding='utf-8') as f:
            f.write(f"#  {layer_id}\n")

            # 每行32个int16 = 128个十六进制字符
            for i in range(0, len(data_u16_reversed), 32):
                line_data = data_u16_reversed[i:i + 32]
                hex_str = "".join([f"{v:04x}" for v in line_data])
                f.write(hex_str + "\n")

    print("=" * 100)
    print(f"\n摘要: 正常层={len(ok_layers)}, 全0层={len(zero_layers)}")

    if zero_layers:
        print(f"\n全0的层 ({len(zero_layers)}):")
        for name in zero_layers:
            print(f"  ❌ {name}")

    print(f"\n输出目录: {output_dir}")


if __name__ == "__main__":
    bin_file = "C:/Users/adm/Desktop/yolo.bin"
    output_dir = "C:/Users/adm/Desktop/layers_txt"

    if os.path.exists(bin_file):
        parse_all_layers(bin_file, output_dir)
    else:
        print(f"错误: 文件不存在 - {bin_file}")