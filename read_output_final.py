#!/usr/bin/env python3
"""
读取加速器输出的output.bin文件
格式: RGB888 (640x480x3 bytes)
"""

import numpy as np
import matplotlib.pyplot as plt
from PIL import Image
import sys

# 图像参数
WIDTH = 640
HEIGHT = 480
CHANNELS = 3

def read_output_bin(filename):
    """读取output.bin文件并转换为图像"""
    print(f"Reading {filename}...")
    
    # 读取二进制文件
    with open(filename, 'rb') as f:
        data = f.read()
    
    expected_size = WIDTH * HEIGHT * CHANNELS
    print(f"File size: {len(data)} bytes")
    print(f"Expected size: {expected_size} bytes (0x{expected_size:X})")
    
    if len(data) < expected_size:
        print(f"WARNING: File size mismatch! Padding with zeros.")
        data += b'\x00' * (expected_size - len(data))
    
    # 转换为numpy数组 (RGB格式)
    img_array = np.frombuffer(data[:expected_size], dtype=np.uint8)
    img_array = img_array.reshape((HEIGHT, WIDTH, CHANNELS))
    
    print(f"Image shape: {img_array.shape}")
    print(f"Value range: [{img_array.min()}, {img_array.max()}]")
    
    # 统计各通道
    print(f"\nChannel statistics:")
    print(f"  R: min={img_array[:,:,0].min()}, max={img_array[:,:,0].max()}, mean={img_array[:,:,0].mean():.1f}")
    print(f"  G: min={img_array[:,:,1].min()}, max={img_array[:,:,1].max()}, mean={img_array[:,:,1].mean():.1f}")
    print(f"  B: min={img_array[:,:,2].min()}, max={img_array[:,:,2].max()}, mean={img_array[:,:,2].mean():.1f}")
    
    return img_array

def save_as_image(img_array, output_filename):
    """保存为PNG图像"""
    img = Image.fromarray(img_array, 'RGB')
    img.save(output_filename)
    print(f"\nSaved as {output_filename}")

def display_image(img_array):
    """显示图像"""
    plt.figure(figsize=(10, 7.5))
    plt.imshow(img_array)
    plt.title('Accelerator Output')
    plt.axis('off')
    plt.tight_layout()
    plt.show()

if __name__ == '__main__':
    # 默认文件路径
    input_file = 'C:/Users/17852/Desktop/output.bin'
    output_image = 'C:/Users/17852/Desktop/output.png'
    
    # 支持命令行参数
    if len(sys.argv) > 1:
        input_file = sys.argv[1]
    if len(sys.argv) > 2:
        output_image = sys.argv[2]
    
    print("=" * 60)
    print("Accelerator Output Reader")
    print("=" * 60)
    
    # 读取并处理
    try:
        img_array = read_output_bin(input_file)
        
        # 保存为PNG
        save_as_image(img_array, output_image)
        
        # 显示图像
        print("\nDisplaying image... (close window to exit)")
        display_image(img_array)
        
    except FileNotFoundError:
        print(f"\nERROR: File not found: {input_file}")
        print("\nUsage:")
        print(f"  python {sys.argv[0]} [input.bin] [output.png]")
        print(f"\nExample:")
        print(f"  python {sys.argv[0]} C:/Users/17852/Desktop/output.bin C:/Users/17852/Desktop/result.png")
    except Exception as e:
        print(f"\nERROR: {e}")
        import traceback
        traceback.print_exc()
