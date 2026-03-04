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

s_Folder = "../simulation_data" # 仿真数据目录
c_Folder = "../compile_out"     # 编译输出目录


class MyYolov8Model(Model):
    def __init__(self, VideoAddr, ImageShape: tuple, FeatureSpaceAddr, modelPath, s_Folder, c_Folder):
        super(MyYolov8Model, self).__init__(FeatureSpaceAddr)
        self.s_Folder = s_Folder
        self.c_Folder = c_Folder
        # VideoAddr：输入图像在内存中的地址
        # ImageShape：图像尺寸(宽, 高)
        # FeatureSpaceAddr：特征数据存储的起始地址
        # modelPath：预训练模型文件路径

        # 定义输入图像的地址和尺寸
        self.video = VideoImage(VideoAddr, ImageShape)
        self.inLayer = self.video

        modelList = pickle.load(open(modelPath, 'rb'))# 加载预训练模型;从 pickle 文件读取模型结构和权重modelList 是一个列表，每个元素是一个字典，描述一层的信息：
        # 例如：modelList = [
        #     {'module': 'Conv_Q', 'out_channel': 16, 'stride': 2, 'scale': 5, 'quantWeight': .. ., 'bias': ...},
        #     {'module':  'C2f_Q', 'out_channel':  32, 'n': 1, 'add':  True, 'e': 0.5, ... },
        #     {'module': 'SPPF_Q', 'out_channel': 256, ... },
        #     # ...
        # ]
        (conv_id, c2f_id, upsample_id, concat_id) = (0, 0, 0, 0)# 各类型层的计数器
        self.model = {}# 存储所有层的字典
        inLayer = self.video # 当前输入层，初始是视频输入;初始化：准备构建模型
        for model in modelList:
            # Conv_Q处理：  创建一个卷积层   设置权重和偏置  更新inLayer，让下一层的输入是这一层;
            if model['module'] == "Conv_Q":
                name = "Conv_Q" + str(conv_id)
                conv_id += 1
                self.model[name] = ConvOrder(inLayer, model['out_channel'], model['stride'])
                self.model[name].SetWeightAndBias(model['scale'], model['quantWeight'], model['bias'])
                inLayer = self.model[name]
            # C2f_Q处理：C2f是复合模块，它的输出用.outputLayer获取
            elif model['module'] == "C2f_Q":
                name = "C2f_Q" + str(c2f_id)
                c2f_id += 1
                self.model[name] = C2fOrder(inLayer, model['out_channel'], model['n'], model['add'], model['e'])
                self.model[name].SetWeightAndBias(model['scale'], model['quantWeight'], model['bias'])
                inLayer = self.model[name].outputLayer
            # SPPF_Q处理：空间金字塔池化模块
            elif model['module'] == "SPPF_Q":
                name = "SPPF_Q"
                self.model[name] = SPPFOrder(inLayer, model['out_channel'])
                self.model[name].SetWeightAndBias(model['scale'], model['quantWeight'], model['bias'])
                inLayer = self.model[name].outputLayer
            # UPSAMPLE处理：上采样（放大）层，没有权重
            elif model['module'] == "UPSAMPLE":
                name = "UPSAMPLE" + str(upsample_id)
                upsample_id += 1
                self.model[name] = UpsampleOrder(inLayer)
                inLayer = self.model[name]
            # CONCAT处理：model['layer_list']是一个索引列表，指定要拼接哪些层,根据索引找到对应的层,创建ConcatOrder拼接它们:例如model['layer_list'] = [3, 5]  # 拼接第3层和第5层的输出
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
            # DETECT_Q处理：检测头，接收多个特征层的输入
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
                # 如果遇到未知的模块类型，报错
                raise Exception("Error ridiculous module")


    # Build的作用：把模型编译成硬件可执行的形式;定义模型结构 → 分配内存 → 生成指令 → 输出文件
    def Build(self):
        self.AllocateMemory()
        self.IntParameter()
        self.FlattenLayer(self.model, insert_name=True)
        self.weight, self.bias = self.MakeWeight()
        self.weightAndBias = self.MakeWeightBiasBin(self.c_Folder)
        self.SetWeightLength()
        self.GenerateCode(self.c_Folder)  # for axi write instruction ----> just simulation
        self.GenerateInstruction(self.c_Folder)  # for axi write instruction -----> for hardware
        self.GenerateVisualInstruction(self.c_Folder)
        self.PrintModelMemoryUsing()

    # 获取检测输出：
    # cv2_out：边界框预测（物体在哪里）
    # cv3_out：类别预测（物体是什么）
    # YOLO在三个尺度上检测（大、中、小物体）
    def ReturnNetworkOutput(self):
        box = []
        cls = []
        Csum = []
        for i in range(3):
            cv2_out = deQuant(self.model['DETECT_Q'].cv2[3 * i + 2].output_data, 7)
            cv3_out = deQuant(self.model['DETECT_Q'].cv3[3 * i + 2].output_data - 178, 7)
            s = deQuant(self.model['DETECT_Q'].ModuleList[-3+i].ModuleList[0].output_data.reshape(1, -1), 7)
            box.append(cv2_out)
            cls.append(cv3_out)
            Csum.append(s)
        # 生成锚点
        anchor, stride, box, cls = MakeAnchors(box, cls)
        box = np.concatenate(box, axis=1)
        cls = np.concatenate(cls, axis=1)
        Csum = np.concatenate(Csum, axis=1)

        # 筛选有效的检测框（置信度高于阈值）
        box_valid, cls_valid, anchor_valid, stride_valid = SelectValidBox(box, cls, anchor, stride, Csum)
        # 解码边界框
        box_list = DFL(box_valid, self.model['DETECT_Q'].reg_max, anchor_valid, stride_valid)
        label = np.argmax(cls_valid, axis=0)
        # 后处理步骤：生成锚点（检测位置的参考点）   筛选高置信度的检测   解码边界框坐标   确定类别（概率最高的那个）
        # 非极大值抑制（去除重复框）
        box_nms = []
        label_nms = []
        for i in range(self.model['DETECT_Q'].c3):
            select = label == i
            box_remain = NonMaximumSuppression(box_list[select, :], cls_valid[i, select], 0.5)
            box_nms += box_remain
            label_nms += [i for j in range(len(box_remain))]
        box_nms = np.stack(box_nms, axis=0)
        label_nms = np.stack(label_nms, axis=0)
        return box_list, label, box_nms, label_nms

#辅助函数: 构建模型并保存
def Build(modelPath, videoAddr, featureSpaceAddr):
    models = Yolov8MemoryChecker(s_Folder + "/memory.npy", s_Folder + "/output.pkl", modelPath, videoAddr, featureSpaceAddr)
    models.Build()
    with open("Yolov8_models.pkl", 'wb') as f:
        pickle.dump(models, f)
    return models

# 检查仿真或硬件输出是否正确
def CheckSimulationOutput(models, hard_ware=False):
    if hard_ware:
        models.refresh_hardware_data()   # 从实际硬件读取数据
    else:
        models.refresh_simulation_data() # 从仿真器读取数据
    models.CompareResult()               # 比较结果
    with open("Yolov8_models.pkl", 'wb') as f:
        pickle.dump(models, f)
    return models

# 加载之前保存的模型
def Load():
    with open("Yolov8_models.pkl", 'rb') as f:
        models = pickle.load(f)
    return models


class Yolov8MemoryChecker(object):
    # 加载测试图像shiyanshi.jpg    用letterbox调整尺寸到640x480    创建YOLOv8模型
    def __init__(self, memory_path, simulation_path, modelPath, videoAddr, featureSpaceAddr):
        self.s_Folder = s_Folder
        self.c_Folder = c_Folder
        # 加载测试图像
        image, _, _ = letterbox(cv2.imread("shiyanshi.jpg"))
        self.image = np.ascontiguousarray(image)
        self.memory_path = memory_path
        self.output_path = simulation_path
        # 创建模型
        self.model = MyYolov8Model(videoAddr, (640, 480), featureSpaceAddr, modelPath, s_Folder, c_Folder)

    # 显示测试图像
    def showImage(self):
        image = self.image
        cv2.imshow('image', image)
        cv2.waitKey(0)

    # 把图像保存为二进制文件
    def saveImage2Bin(self):
        with open("ImageBin.bin", 'wb') as f:
            (h, w, c) = self.image.shape
            f.write(np.uint16(h).tobytes())
            f.write(np.uint16(w).tobytes())
            f.write(np.uint16(c).tobytes())
            f.write(self.image.tobytes())

    # 从仿真输出文件读取数据
    def refresh_simulation_data(self):
        output_id_list, output_data = read_output_file(self.s_Folder + "/output.txt")
        self.output_data = {"id_list": output_id_list, "output_data": output_data}
        with open(self.output_path, 'wb') as f:
            pickle.dump(self.output_data, f)

    # Build步骤：编译模型（生成指令）    准备输入图像（转换格式、量化）    保存图像为硬件可读的格式
    def Build(self):
        self.model.Build()
        # 准备输入图像
        image = ChangeBGR2RGB(self.image).astype(np.float32) / 255.0    # BGR转RGB，归一化
        image = Quant(image, 7)                                         # 量化到整数
        MakePictureBin(image, self.c_Folder)                            # 保存为二进制

    # 比较软件计算和硬件仿真的结果
    def CompareResult(self):
        self.model.CompareResult(self.output_data['output_data'], self.output_data['id_list'])

    # 从实际硬件读取输出数据;硬件数据存在.. / hardware_data / 目录下，文件名格式如01_xxx.bin、02xxx.bin
    def refresh_hardware_data(self):
        filelist = os.listdir("../hardware_data")
        output_data_list = []
        id_list = []
        for file in filelist:
            with open("../hardware_data/" + file, 'rb') as f:
                data = np.frombuffer(f.read(), dtype=np.int16)
                output_data_list.append(data)
                index = int(file[:2]) - 1
                id_list.append(index)
        self.output_data = {"id_list": id_list, "output_data": output_data_list}
        with open(self.output_path, 'wb') as f:
            pickle.dump(self.output_data, f)

    # 后处理并显示检测结果; 获取网络输出（边界框和类别）  在图像上画框显示并保存结果
    def PostProcessing(self):
        box, label, box_nms, label_nms = self.model.ReturnNetworkOutput()
        box_nms = np.array(box_nms)
        label_nms = np.array(label_nms)
        image = self.image.copy()
        ShowPicture(box_nms, label_nms, image, "after nms", True)


if __name__ == '__main__':
    model = Build("./modelList_dirct.pkl", 0x1800000, 0x6800000)  # for simulation
    # refresh_ddr_patch(s_Folder)
    # Run_simulation(s_Folder)
    # model = CheckSimulationOutput(model, hard_ware=False)
    # model.PostProcessing()
#     # parser = argparse.ArgumentParser(description='Simulation or Build hardware code')
#     # parser.add_argument('--Operator', type=int, help='0 is Simulation, 1 is Build hardware code')
#     # args = parser.parse_args()
#     # # 仿真模式
#     # # VideoAddr = 0：仿真时视频地址从0开始 FeatureSpaceAddr = 0x2800000：特征存储从40MB处开始
#     # if args.Operator == 0:
#     #     model = Build("./modelList_dirct.pkl", 0, 0x2800000)  # for simulation # 构建模型
#     #     refresh_ddr_patch(s_Folder)                           # 准备仿真环境
#     #     Run_simulation(s_Folder)                              # 运行仿真
#     #     model = CheckSimulationOutput(model, hard_ware=False) # 检查结果
#     #     model.PostProcessing()                                # 显示检测结果
#     # # ┌─────────────┐     ┌─────────────┐     ┌─────────────┐     ┌─────────────┐
#     # # │  构建模型   │ →   │  准备数据   │ →   │  运行仿真   │ →   │  检查结果   │
#     # # │  生成指令   │     │  刷新内存   │     │  执行指令   │     │  显示检测   │
#     # # └─────────────┘     └─────────────┘     └─────────────┘     └─────────────┘
#     #
#     # # VideoAddr = 0x81000000：实际硬件的视频缓冲区地址
#     # # FeatureSpaceAddr = 0x83800000：实际硬件的特征存储地址
#     # elif args.Operator == 1:
#     #     # for hardware
#     #     model = Build("./modelList_dirct.pkl", 0x81000000, 0x83800000)  # for actual hardware

# # 主程序执行顺序
# if __name__ == '__main__':
#     # 步骤1: 构建模型，将预训练的YOLOv8模型编译成硬件加速器可执行的指令集
#     # 内部执行的10个子步骤:                                                         
#     # │   1. AllocateMemory() - 为每一层分配DDR内存地址                              
#     # │   2. IntParameter() - 初始化层参数                                           
#     # │   3. FlattenLayer() - 展平嵌套的层结构(如C2f中的多个Conv)                   
#     # │   4. MakeWeight() - 打包所有层的权重到一个大数                            
#     # │   5. MakeWeightBiasBin() - 生成weight_bias.bin文件                          
#     # │   6. SetWeightLength() - 设置每层的权重数据长度                              
#     # │   7. GenerateCode() - 生成AXI写指令(仅用于仿真)                              
#     # │   8. GenerateInstruction() - 生成硬件执行指令到order_code.txt（仿真用）               
#     # │   9. GenerateVisualInstruction() - 生成可读指令到instruction_visual.txt     
#     # │  10. PrintModelMemoryUsing() - 打印内存使用统计信息                          
#     model = Build("./modelList_dirct.pkl", 0, 0x2800000)
    
#     # 步骤2: 准备仿真数据，将编译生成的二进制文件转换为仿真器可读的内存初始化格式
#     # 将图像bin文件与权重bin文件合并存储为memory_patch.txt
#     refresh_ddr_patch(s_Folder)
    
#     # 步骤3: 运行仿真器（生成 output.txt）
#     # │   1. 加载memory_patch.txt初始化虚拟DDR内存                                   
#     # │   2. 从order_code.txt逐条读取指令                                            
#     # │   3. 模拟硬件执行每条指令:卷积操作 池化操作 激活函数 上采样 特征拼接 等                                                   
#     # │   4. 将指定层的输出特征图写入output.txt
#     Run_simulation(s_Folder)
    
#     # 步骤4: 读取仿真输出，解析数据，验证硬件计算结果的正确性
#     model = CheckSimulationOutput(model, hard_ware=False)
#     #      ├── 调用 refresh_simulation_data()
#     #      │   ├── 读取 output.txt
#     #      │   ├── 解析数据为 output_data
#     #      │   └── 保存到 output.pkl ✓
#     #      ├── 调用 CompareResult() 验证，对比结果
#     #      └── 保存整个模型到 Yolov8_models.pkl
    
#     # 步骤5: 后处理（使用已加载到内存的数据）
#     model.PostProcessing()
#     #      ↓ 使用的数据来自哪里？
#     #      └── model.model['DETECT_Q'].output_data
#     #          (这些数据已经通过 CompareResult 加载到模型中)