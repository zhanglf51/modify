import sys

sys.path.append("..")
import numpy as np
import pickle
import torch
import cv2
from read_ddr_data import *
from compile_model import *
import os
import pickle
import copy
import argparse

s_Folder = "../simulation_data"
c_Folder = "../compile_out"


class MyYolov8Model(Model):
    def __init__(self, VideoAddr, ImageShape: tuple, FeatureSpaceAddr, modelPath, s_Folder, c_Folder):
        super(MyYolov8Model, self).__init__(FeatureSpaceAddr)
        self.s_Folder = s_Folder
        self.c_Folder = c_Folder
        self.video = VideoImage(VideoAddr, ImageShape)
        self.inLayer = self.video
        modelList = pickle.load(open(modelPath, 'rb'))
        (conv_id, c2f_id, upsample_id, concat_id) = (0, 0, 0, 0)
        self.model = {}
        inLayer = self.video
        for model in modelList:
            if model['module'] == "Conv_Q":
                name = "Conv_Q" + str(conv_id)
                conv_id += 1
                self.model[name] = ConvOrder(inLayer, model['out_channel'], model['stride'])
                self.model[name].SetWeightAndBias(model['scale'], model['quantWeight'], model['bias'])
                inLayer = self.model[name]
            elif model['module'] == "C2f_Q":
                name = "C2f_Q" + str(c2f_id)
                c2f_id += 1
                self.model[name] = C2fOrder(inLayer, model['out_channel'], model['n'], model['add'], model['e'])
                self.model[name].SetWeightAndBias(model['scale'], model['quantWeight'], model['bias'])
                inLayer = self.model[name].outputLayer
            elif model['module'] == "SPPF_Q":
                name = "SPPF_Q"
                self.model[name] = SPPFOrder(inLayer, model['out_channel'])
                self.model[name].SetWeightAndBias(model['scale'], model['quantWeight'], model['bias'])
                inLayer = self.model[name].outputLayer
            elif model['module'] == "UPSAMPLE":
                name = "UPSAMPLE" + str(upsample_id)
                upsample_id += 1
                self.model[name] = UpsampleOrder(inLayer)
                inLayer = self.model[name]
            elif model['module'] == "CONCAT":
                name = "concat" + str(concat_id)
                concat_id += 1
                layer_list = []
                for i in model['layer_list']:
                    key = list(self.model.keys())
                    layer = self.model[key[i]]
                    layer_list.append(layer.outputLayer if hasattr(layer, 'outputLayer') else layer)
                self.model[name] = ConcatOrder(layer_list)
                inLayer = self.model[name]
            elif model['module'] == "DETECT_Q":
                name = "DETECT_Q"
                layer_list = []
                for i in model['layer_list']:
                    key = list(self.model.keys())
                    layer = self.model[key[i]]
                    layer_list.append(layer.outputLayer if hasattr(layer, 'outputLayer') else layer)
                self.model[name] = DetectOrder(layer_list, model['reg_max'], model['class'])
                self.model[name].SetWeightAndBias(model['scale'], model['quantWeight'], model['bias'])
            else:
                raise Exception("Error ridiculous module")

    def Build(self):
        self.AllocateMemory()
        self.IntParameter()
        self.FlattenLayer(self.model, insert_name=True)
        self.weight, self.bias = self.MakeWeight()
        self.weightAndBias = self.MakeWeightBiasBin(self.c_Folder)
        self.SetWeightLength()
        self.GenerateCode(self.c_Folder)
        self.GenerateInstruction(self.c_Folder)
        self.GenerateVisualInstruction(self.c_Folder)
        self.PrintModelMemoryUsing()

    def ReturnNetworkOutput(self):
        box = []
        cls = []
        Csum = []
        for i in range(3):
            # 获取数据
            cv2_data = self.model['DETECT_Q'].cv2[3 * i + 2].output_data
            cv3_data = self.model['DETECT_Q'].cv3[3 * i + 2].output_data
            csum_data = self.model['DETECT_Q'].ModuleList[-3 + i].ModuleList[0].output_data

            # 调试：打印形状
            print(f"  尺度{i}: cv2 shape={cv2_data.shape}, cv3 shape={cv3_data.shape}, csum shape={csum_data.shape}")

            # 转置 (C, H, W) → (C, W, H)
            cv2_data = np.transpose(cv2_data, (0, 2, 1))
            cv3_data = np.transpose(cv3_data, (0, 2, 1))
            csum_data = np.transpose(csum_data, (0, 2, 1))

            cv2_out = deQuant(cv2_data, 7)
            cv3_out = deQuant(cv3_data - 178, 7)
            s = deQuant(csum_data.reshape(1, -1), 7)

            box.append(cv2_out)
            cls.append(cv3_out)
            Csum.append(s)

        anchor, stride, box, cls = MakeAnchors(box, cls)
        box = np.concatenate(box, axis=1)
        cls = np.concatenate(cls, axis=1)
        Csum = np.concatenate(Csum, axis=1)
        box_valid, cls_valid, anchor_valid, stride_valid = SelectValidBox(box, cls, anchor, stride, Csum)
        box_list = DFL(box_valid, self.model['DETECT_Q'].reg_max, anchor_valid, stride_valid)
        label = np.argmax(cls_valid, axis=0)
        box_nms = []
        label_nms = []
        for i in range(self.model['DETECT_Q'].c3):
            select = label == i
            box_remain = NonMaximumSuppression(box_list[select, :], cls_valid[i, select], 0.5)
            box_nms += box_remain
            label_nms += [i for j in range(len(box_remain))]
        if len(box_nms) > 0:
            box_nms = np.stack(box_nms, axis=0)
            label_nms = np.stack(label_nms, axis=0)
        else:
            box_nms = np.array([])
            label_nms = np.array([])
        return box_list, label, box_nms, label_nms


def Build(modelPath, videoAddr, featureSpaceAddr):
    models = Yolov8MemoryChecker(s_Folder + "/memory.npy", s_Folder + "/output.pkl", modelPath, videoAddr,
                                 featureSpaceAddr)
    models.Build()
    with open("Yolov8_models.pkl", 'wb') as f:
        pickle.dump(models, f)
    return models


class Yolov8MemoryChecker(object):
    def __init__(self, memory_path, simulation_path, modelPath, videoAddr, featureSpaceAddr):
        self.s_Folder = s_Folder
        self.c_Folder = c_Folder
        image, _, _ = letterbox(cv2.imread("shiyanshi.jpg"))
        self.image = np.ascontiguousarray(image)
        self.memory_path = memory_path
        self.output_path = simulation_path
        self.model = MyYolov8Model(videoAddr, (640, 480), featureSpaceAddr, modelPath, s_Folder, c_Folder)

    def Build(self):
        self.model.Build()
        image = ChangeBGR2RGB(self.image).astype(np.float32) / 255.0
        image = Quant(image, 7)
        MakePictureBin(image, self.c_Folder)

    def _parse_hex_file(self, txt_path):
        """解析连续十六进制文件为int16数组"""
        print(f"\n正在从 {txt_path} 读取硬件输出数据...")
        with open(txt_path, 'r') as f:
            hex_string = f.read().replace('\n', '').replace('\r', '').replace(' ', '').strip()

        print(f"✓ 十六进制字符总数: {len(hex_string)}")

        if len(hex_string) % 4 != 0:
            hex_string = hex_string[:len(hex_string) - len(hex_string) % 4]

        all_data = []
        for i in range(0, len(hex_string), 4):
            val = int(hex_string[i:i + 4], 16)
            if val > 32767:
                val = val - 65536
            all_data.append(val)

        all_data = np.array(all_data, dtype=np.int16)
        print(f"✓ 成功解析 {len(all_data)} 个int16数据点")
        print(f"✓ 数据范围: [{all_data.min()}, {all_data.max()}]")
        return all_data

    def load_hardware_output(self, txt_path="yolo.txt"):
        """从yolo.txt读取数据，构建虚拟DDR memory，然后按地址提取每层数据"""
        all_data = self._parse_hex_file(txt_path)

        # 获取展平的层列表
        flattenName, flattenLayer = self.model.FlattenLayer(self.model.model)

        # 获取特征空间起始地址
        feature_base_addr = self.model.FeatureSpaceAddr
        print(f"\n特征空间起始地址: 0x{feature_base_addr:08X}")

        # 计算DDR中最大的地址
        max_addr = feature_base_addr
        for name, layer in zip(flattenName, flattenLayer):
            if layer.allocate_memory > 0:
                layer_end = layer.parameter['return_addr'] + int(layer.allocate_memory * 1024)
                if layer_end > max_addr:
                    max_addr = layer_end

        # 创建虚拟DDR
        ddr_size_int16 = max_addr // 2 + len(all_data)
        memory = np.zeros(ddr_size_int16, dtype=np.int16)

        # 放入数据
        start_idx = feature_base_addr // 2
        memory[start_idx:start_idx + len(all_data)] = all_data
        print(f"✓ 虚拟DDR构建完成")

        # 按地址提取每层数据
        print(f"\n{'=' * 100}")
        print(f"使用 GetConvDataFromMemory 按地址提取每层数据...")
        print(f"{'=' * 100}")

        filled_count = 0

        for idx, (name, layer) in enumerate(zip(flattenName, flattenLayer)):
            out_shape = getattr(layer, 'out_shape', None)
            if out_shape is None:
                continue

            if isinstance(layer, (VirtualConvOrder, ConcatOrder, SpiltOrder)):
                continue

            return_addr = layer.parameter['return_addr']
            alloc_bytes = int(layer.allocate_memory * 1024)

            if alloc_bytes == 0:
                if isinstance(layer, AddOrder):
                    if hasattr(layer.inputLayerX2, 'output_data') and layer.inputLayerX2.output_data is not None:
                        layer.output_data = layer.inputLayerX2.output_data
                        filled_count += 1
                continue

            try:
                output_data = GetConvDataFromMemory(memory, out_shape, return_addr, alloc_bytes)
                # 转置 (C, H, W) → (C, W, H) 以匹配模型的维度顺序
                output_data = np.transpose(output_data, (0, 2, 1))
                layer.output_data = output_data

                print(f"✓ [{idx:3d}] {name:50s}: addr=0x{return_addr:08X} "
                      f"shape={out_shape} range=[{output_data.min():6d},{output_data.max():6d}]")
                filled_count += 1

            except Exception as e:
                print(f"⚠ [{idx:3d}] {name:50s}: 提取失败 - {e}")

        print(f"\n数据加载完成: {filled_count} 层已填充\n")

        # 调试：验证DETECT层的数据是否正确加载
        print(f"\n{'=' * 60}")
        print(f"验证DETECT层数据（直接从cv2/cv3列表访问）:")
        print(f"{'=' * 60}")
        detect = self.model.model['DETECT_Q']
        for i in range(3):
            cv2_layer = detect.cv2[3 * i + 2]
            cv3_layer = detect.cv3[3 * i + 2]
            csum_layer = detect.ModuleList[-3 + i].ModuleList[0]

            cv2_has = hasattr(cv2_layer, 'output_data') and cv2_layer.output_data is not None
            cv3_has = hasattr(cv3_layer, 'output_data') and cv3_layer.output_data is not None
            csum_has = hasattr(csum_layer, 'output_data') and csum_layer.output_data is not None

            # 打印对象ID来验证是同一个对象
            print(f"\n尺度{i}:")
            print(f"  cv2[{3 * i + 2}]: has_data={cv2_has}, id={id(cv2_layer)}")
            if cv2_has:
                print(
                    f"    shape={cv2_layer.output_data.shape}, range=[{cv2_layer.output_data.min()},{cv2_layer.output_data.max()}]")

            print(f"  cv3[{3 * i + 2}]: has_data={cv3_has}, id={id(cv3_layer)}")
            if cv3_has:
                print(
                    f"    shape={cv3_layer.output_data.shape}, range=[{cv3_layer.output_data.min()},{cv3_layer.output_data.max()}]")

            print(f"  csum: has_data={csum_has}, id={id(csum_layer)}")
            if csum_has:
                print(
                    f"    shape={csum_layer.output_data.shape}, range=[{csum_layer.output_data.min()},{csum_layer.output_data.max()}]")

    def PostProcessing(self):
        print(f"\n{'=' * 60}")
        print(f"开始后处理...")
        print(f"{'=' * 60}")

        try:
            box, label, box_nms, label_nms = self.model.ReturnNetworkOutput()

            print(f"\n检测结果:")
            print(f"  NMS前检测框数: {len(box)}")
            print(f"  NMS后检测框数: {len(box_nms)}")

            if len(box_nms) > 0:
                unique_labels = np.unique(label_nms)
                print(f"  检测到的类别数: {len(unique_labels)}")
                print(f"\n各类别检测数量:")
                for lbl in unique_labels:
                    count = np.sum(label_nms == lbl)
                    print(f"    类别 {lbl:2d} ({label_dict[lbl]:20s}): {count:3d} 个")

                image = self.image.copy()
                ShowPicture(box_nms, label_nms, image, "Hardware Detection Result", True)
            else:
                print("⚠ 未检测到任何目标")
                cv2.imshow("No Detection", self.image)
                cv2.waitKey(0)

        except Exception as e:
            print(f"\n✗ 后处理失败: {e}")
            import traceback
            traceback.print_exc()


if __name__ == '__main__':
    print("\n" + "=" * 70)
    print(" " * 20 + "YOLOv8 硬件输出后处理")
    print("=" * 70)

    print("\n步骤1: 构建模型...")
    model = Build("./modelList_dirct.pkl", 0, 0x4800000)

    print("\n步骤2: 加载硬件输出数据...")
    model.load_hardware_output("yolo.txt")

    print("\n步骤3: 后处理...")
    model.PostProcessing()

    print("\n" + "=" * 70)
    print(" " * 25 + "处理完成!")
    print("=" * 70)