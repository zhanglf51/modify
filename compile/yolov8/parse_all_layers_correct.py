"""
parse_all_layers_final.py
最终正确版本：处理小端序
"""

import numpy as np
import os

LAYERS = [
    (58, "DETECT_Q.Cv2_0_conv3", 0x07d00000, 608.0),
    (61, "DETECT_Q.Cv2_1_conv3", 0x07de8000, 160.0),
    (64, "DETECT_Q.Cv2_2_conv3", 0x07e30000, 64.0),
    (67, "DETECT_Q.Cv3_0_conv3", 0x07fbc000, 760.0),
    (70, "DETECT_Q.Cv3_1_conv3", 0x080de000, 200.0),
    (73, "DETECT_Q.Cv3_2_conv3", 0x08138000, 80.0),
    (74, "DETECT_Q.ChannelSum1", 0x0814c000, 76.0),
    (75, "DETECT_Q.ChannelSum2", 0x0815f000, 20.0),
    (76, "DETECT_Q.ChannelSum3", 0x08164000, 8.0),
]

BASE_ADDR = 0x06800000


def convert_endian(data_bytes):
    """
    1. 每64字节（512位）组内字节序反转
    2. 每个int16的两个字节也要反转（小端 → 大端）
    """
    # 步骤1: 每64字节为一组反转
    step1 = bytearray(len(data_bytes))
    for i in range(0, len(data_bytes), 64):
        chunk = data_bytes[i:i + 64]
        step1[i:i + 64] = chunk[::-1]

    # 步骤2: 每个int16（2字节）内部反转
    result = bytearray(len(step1))
    for i in range(0, len(step1), 2):
        result[i] = step1[i + 1]
        result[i + 1] = step1[i]

    return bytes(result)


def parse_all_layers(bin_file, output_dir):
    os.makedirs(output_dir, exist_ok=True)

    with open(bin_file, 'rb') as f:
        raw_bytes = f.read()

    print(f"原始文件: {len(raw_bytes)} 字节")

    # 转换字节序
    corrected_bytes = convert_endian(raw_bytes)

    all_data_s16 = np.frombuffer(corrected_bytes, dtype=np.int16)
    all_data_u16 = np.frombuffer(corrected_bytes, dtype=np.uint16)

    print(f"转换后: {len(all_data_s16)} int16")
    print("=" * 100)
    print(f"{'ID':<4} {'层名称':<35} {'范围':<25} {'非零值':<20}")
    print("-" * 100)

    for layer_id, name, addr, size_kb in LAYERS:
        offset = (addr - BASE_ADDR) // 2
        size = int(size_kb * 1024 // 2)

        if offset < 0 or offset + size > len(all_data_u16):
            print(f"⚠️  ID:{layer_id} {name}: 超出范围")
            continue

        data_s16 = all_data_s16[offset:offset + size]
        data_u16 = all_data_u16[offset:offset + size]

        nonzero = np.count_nonzero(data_u16)
        nonzero_pct = 100 * nonzero / len(data_u16)

        range_str = f"[{data_s16.min():7d}, {data_s16.max():7d}]"
        nonzero_str = f"{nonzero:7d}/{len(data_u16):7d} ({nonzero_pct:5.1f}%)"

        print(f"{layer_id:<4} {name:<35} {range_str:<25} {nonzero_str:<20}")

        # 保存txt
        safe_name = name.replace('.', '_')
        txt_path = os.path.join(output_dir, f"{layer_id:02d}_{safe_name}.txt")

        with open(txt_path, 'w', encoding='utf-8') as f:
            f.write(f"#  {layer_id}\n")
            for i in range(0, len(data_u16), 32):
                line_data = data_u16[i:i + 32]
                hex_str = "".join([f"{v:04x}" for v in line_data])
                f.write(hex_str + "\n")

    print("\n" + "=" * 100)
    print("\n验证Layer 58前32个值:")

    sim_str = "0028 0079 011f 02bd 02f2 018b 0122 0094 0042 00b6 013d 0192 0344 034a 01f8 0111 fffa 0061 00e0 00d4 01b7 0402 040b 022c ffff 001c 0030 00a2 0105 025c 0501 050c"
    sim_vals = [int(x, 16) for x in sim_str.split()]

    offset_58 = (0x07d00000 - BASE_ADDR) // 2
    hw_58 = all_data_u16[offset_58:offset_58 + 32]

    print("\n仿真:")
    print(" ".join([f"{v:04x}" for v in sim_vals]))

    print("\n硬件:")
    print(" ".join([f"{v:04x}" for v in hw_58]))

    # 对比
    match = 0
    mismatch_list = []
    for i in range(32):
        s = sim_vals[i] if sim_vals[i] < 32768 else sim_vals[i] - 65536
        h = int(hw_58[i]) if hw_58[i] < 32768 else int(hw_58[i]) - 65536
        if s == h:
            match += 1
        else:
            mismatch_list.append((i, s, h))

    if match < 32:
        print("\n不匹配的值 (前10个):")
        for i, s, h in mismatch_list[:10]:
            print(f"  [{i:2d}] 仿真={s:6d}, 硬件={h:6d}")

    print(f"\n✅ 匹配度: {match}/32 = {100 * match / 32:.1f}%")

    if match == 32:
        print("\n🎉 完美匹配！字节序转换正确！")

    print(f"\n输出目录: {output_dir}")


if __name__ == "__main__":
    bin_file = "C:/Users/adm/Desktop/yolo.bin"
    output_dir = "C:/Users/adm/Desktop/layers_txt_final"

    if os.path.exists(bin_file):
        parse_all_layers(bin_file, output_dir)