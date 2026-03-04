import numpy as np
from compile_utils import *
import copy
import pickle
from read_ddr_data import read_output_file


# output_id_list, output_data = read_output_file("input.txt")
# 所有神经网络层的"父类"，定义了每一层都有的公共属性。类比：就像"动物"是"猫"、"狗"、"鸟"的父类。Order是ConvOrder、MaxPoolOrder等的父类。
class Order(object):
    def __init__(self):
        self.layer_name = None
        self.ModuleList = None
        self.NameList = []
        self.allocate_memory = 0
        self.f_quant = 0
        self.w_quant = 0
        self.weight = None
        self.bias = None
        self.output_data = None
        self.id = None
        self.return_patch_num = None
        # 硬件执行这一层需要的所有参数。
        # 类比：就像一个"工作单"，告诉硬件：
        # 从哪里读数据（feature_input_base_addr）
        # 数据多大（row_size, col_size）
        # 做什么操作（order）
        # 结果存到哪里（return_addr）
        self.parameter = {"order": OrderType.IDLE.value,
                          "feature_input_base_addr": 0,
                          "feature_input_patch_num": 0,
                          "feature_output_patch_num": 0,
                          "feature_double_patch": 0,
                          "feature_patch_num": 0,
                          "row_size": 0,
                          "col_size": 0,
                          "weight_quant_size": 0,
                          "fea_in_quant_size": 0,
                          "fea_out_quant_size": 0,
                          "mask_stride": 0,
                          "return_addr": 0,
                          "return_patch_num": 0,
                          "padding_size": 0,
                          "activate": 0,
                          "id": 0,
                          "negedge_threshold": 0,
                          "output_to_video": 0
                          }

    # 把所有参数转成整数;  有些参数计算后可能是浮点数（比如np.ceil的结果），硬件只能接受整数，所以需要转换。
    def ChangeParameter2Int(self):
        for key, value in self.parameter.items():
            self.parameter[key] = int(value)

    # 把参数转换成硬件指令（文本格式，用于仿真）
    # 假设 order=1, row_size=480, col_size=640
    # # 生成的指令：
    # "00 00000001"    # 地址00，数据00000001（order=卷积）
    # "18 000001e0"    # 地址18，数据000001e0（row_size=480）
    # "1c 00000280"    # 地址1c，数据00000280（col_size=640）
    # # ...
    # "48 00000000"    # 执行指令
    # 理解：每条指令格式是 地址 数据，就像往信箱里放信：
    #
    # 往0号信箱放1（告诉硬件做卷积）
    # 往6号信箱放480（告诉硬件行数是480）
    # 往18号信箱放0（告诉硬件开始执行）
    def CompileOrder2Code(self):
        """8-bit addr and 32-bit data for simulation """
        OrderCode = []
        for key, value in self.parameter.items():
            Id = IdMapping(key)
            """ command 1 define set parameter"""
            if key == "negedge_threshold":
                OrderCode.append(hex(Id * 4)[2:].zfill(2) + " " + signed_dec2hex(value, 8)[2:])
            else:
                OrderCode.append(hex(Id * 4)[2:].zfill(2) + " " + hex(value)[2:].zfill(8))
        """ command 2 define Run Order"""
        OrderCode.append(hex(18 * 4)[2:].zfill(2) + " " + hex(0)[2:].zfill(8))
        return OrderCode

    # 生成二进制指令（烧录到实际硬件）;    和上面的区别：上面是文本格式给人看的，这个是二进制格式给硬件用的。
    def CompileOrder2Instruction(self):
        """8-bit addr and 32-bit data for hardware"""
        OrderInstruction = []
        for key, value in self.parameter.items():
            Id = IdMapping(key)
            """ command 1 define set parameter"""
            if key == "negedge_threshold":
                OrderInstruction.append(np.uint8(Id).tobytes() + np.int32(value).tobytes())
            else:
                OrderInstruction.append(np.uint8(Id).tobytes() + np.uint32(value).tobytes())
        """ command 2 define Run Order"""
        OrderInstruction.append(np.uint8(18).tobytes() + np.uint32(0).tobytes())
        return OrderInstruction

    # 功能：生成人类易读的指令文本
    # 输出示例：
    # Code
    # SET
    # ORDER
    # 0x00000001
    # SET
    # ROWS
    # 0x000001e0
    # SET
    # COLS
    # 0x00000280
    # PUSH_ORDER
    # 这样调试时更容易理解每条指令在做什么。
    def VisualInstruction(self):
        visualInstruction = []
        for key, value in self.parameter.items():
            if key == "negedge_threshold":
                visualInstruction.append(
                    "%-10s" % "SET" + "%-10s" % (VisualMap[key]) + "%-10s" % (signed_dec2hex(value, 8)))
            else:
                visualInstruction.append(
                    "%-10s" % "SET" + "%-10s" % (VisualMap[key]) + "%-10s" % ("0x" + hex(value)[2:].zfill(8)))
        visualInstruction.append("%-10s" % VisualRegisterType.push_order_en.value)
        return visualInstruction

    # 分配内存（基类不分配，子类会重写）
    def AllocateMemory(self, memory_point_input):
        return memory_point_input

    def SetInputMemory(self):
        pass

    def GetOutputQuant(self):
        return self.w_quant

    # 把权重转换成硬件需要的格式
    # 1x1卷积扩展：硬件只支持3x3卷积，所以1x1卷积要扩展成3x3
    # 原来:  [5]          扩展后: [0, 0, 0]
    #                            [0, 5, 0]
    #                            [0, 0, 0]
    # IC=8: 通道数补齐：硬件并行处理8个输出通道、8个输入通道(原为16)，不够的要补0
    # 原来: 5个输出通道
    # 补齐后: 8个输出通道（多3个全是0的通道）
    # 格式重排：把 (out_c, in_c, 3, 3) 变成 (out_c, in_c/8, 9, 8)  # IC=8: 原为/16
    # 硬件一次处理8个输入通道 (IC=8: 原为16)
    # 3x3=9个权重值
    # 这样排列方便硬件并行读取
    def MakeWeight(self):
        if self.weight is None:
            return None, None
        else:
            weight_temp = self.weight.copy()
            bias_temp = self.bias.copy()
            (out_c, in_c, k, _) = weight_temp.shape
            # weight_temp = np.ones((out_c, in_c, 1, 1), dtype=weight_temp.dtype) * np.power(2, self.w_quant)
            # self.weight = weight_temp
            # bias_temp = np.ones_like(bias_temp) * 12 * np.power(2, self.w_quant)
            # self.bias = bias_temp
            # (out_c, in_c, k, _) = weight_temp.shape
            if k == _ == 1:
                z = np.zeros([out_c, in_c, 3, 3], dtype=weight_temp.dtype)
                z[:, :, 1, 1] = weight_temp.squeeze()
                weight_temp = z
                self.weight = weight_temp
            (out_c, in_c, k, _) = weight_temp.shape
            if out_c % 8 != 0:
                weight_temp = np.concatenate(
                    [weight_temp, np.zeros((8 - out_c % 8, in_c, k, _), dtype=weight_temp.dtype)], axis=0)
                bias_temp = np.concatenate([bias_temp, np.zeros(8 - out_c % 8)])
            (out_c, in_c, k, _) = weight_temp.shape
            # IC=8: 输入通道补齐到8的倍数 (原为16)
            if in_c % 8 != 0:
                weight_temp = np.concatenate(
                    [weight_temp, np.zeros((out_c, 8 - in_c % 8, k, _), dtype=weight_temp.dtype)], axis=1)
            (out_c, in_c, k, _) = weight_temp.shape
            assert out_c % 8 == 0
            assert in_c % 8 == 0  # IC=8: 原为16
            assert k == _ == 3
            assert len(bias_temp) == out_c
            # reshape - IC=8: 按每8个输入通道分组 (原为16)
            weight_nn = np.zeros((out_c, (in_c // 8), 9, 8), dtype=np.int16)
            for i in range(out_c):
                for j in range(0, in_c, 8):  # IC=8: 原为16
                    for p in range(k):
                        for d in range(_):
                            weight_nn[i, (j // 8), p * _ + d, :] = weight_temp[i, j:j + 8, p, d]  # IC=8
            return weight_nn, bias_temp

# input_layer：上一层（输入来自哪里）
# out_channel：输出通道数
# stride：步长（每隔几个像素取一个）
# activate：是否使用ReLU激活函数
# negedge_threshold：负边缘阈值
# output_to_video：是否直接输出到视频
class ConvOrder(Order):
    def __init__(self, input_layer, out_channel: int, stride: float, activate: bool = True, negedge_threshold: int = 0,
                 output_to_video: bool = False):
        super(ConvOrder, self).__init__()
        # 从input_layer获取输入尺寸设置
        # order = CONVOLUTION，告诉硬件这是卷积操作
        self.negedge_threshold = negedge_threshold
        padding = 1  # assert padding = 1
        self.input_layer = input_layer
        self.in_shape = input_layer.out_shape
        self.stride = stride
        self.parameter['mask_stride'] = Quant(self.stride, 5)
        self.padding = padding
        self.parameter['order'] = OrderType.CONVOLUTION.value
        self.parameter['padding_size'] = padding
        self.parameter['activate'] = activate
        self.activate = activate

        # 为什么除以8？
        # IC=8: 硬件一次并行处理8个输入通道、8个输出通道,所以要计算需要多少"批次"
        assert len(self.in_shape) == 3, "[Error] Input shape should be 3-dim"
        (c, w, h) = self.in_shape
        self.parameter['row_size'] = h
        self.parameter['col_size'] = w
        self.parameter['feature_input_patch_num'] = np.ceil(c / 8)
        self.parameter['feature_output_patch_num'] = np.ceil(out_channel / 8)
        # IC=8: 不再需要双patch，始终为0
        self.parameter['feature_double_patch'] = 0

        # 计算输出尺寸：根据输入尺寸和步长，计算输出多大
        output_w = int(count_equal_a_b(w, self.parameter['mask_stride']))
        output_h = int(count_equal_a_b(h, self.parameter['mask_stride']))
        self.out_shape = (out_channel, output_w, output_h)

        # 计算存储空间：输出数据需要多少字节的内存
        self.parameter['return_patch_num'] = StandardizedStorageSpace(output_w, output_h)
        self.return_patch_num = self.parameter['return_patch_num']
        self.using_space = self.parameter['return_patch_num'] * 4096 * np.ceil(out_channel / 8)

        assert input_layer.return_patch_num is not None, "[Error] input layer should have return patch num"
        self.parameter['feature_patch_num'] = input_layer.return_patch_num
        self.parameter['fea_in_quant_size'] = 7

        # (原)如果要直接输出到video，确保feature_output_patch_num==1;
        # 视频输出限制：如果要直接输出到显示器，通道数必须<=8（因为视频只有RGB三个通道加一些附加信息）
        self.parameter['output_to_video'] = output_to_video
        self.output_to_video = output_to_video
        if output_to_video:
            assert self.parameter[
                       'feature_output_patch_num'] == 1, "[Error] If use output to video, the total output channel should less than 8"

    # 功能：分配内存地址;    类比：就像停车场管理员：
    # 告诉你"把车停在A区"（return_addr）记录"A区被占用了" 告诉下一辆车"从B区开始找车位"
    def AllocateMemory(self, memory_point_input):
        if self.output_to_video:
            self.parameter['return_addr'] = self.out_shape[1]
            self.allocate_memory = 0
            return memory_point_input
        else:
            self.parameter['return_addr'] = memory_point_input
            self.allocate_memory = self.using_space // 1024
            return memory_point_input + self.using_space

    # 设置输入数据的地址;把上一层的输出地址作为这一层的输入地址，形成数据流的连接。
    def SetInputMemory(self):
        self.parameter['feature_input_base_addr'] = self.input_layer.parameter['return_addr']

    # 设置权重和偏置
    def SetWeightAndBias(self, w_quant: int, weight, bias):
        self.f_quant = 7
        self.w_quant = w_quant
        self.parameter['fea_out_quant_size'] = 7
        assert w_quant != 0, "[Error] weight quant is zeros"
        self.parameter['weight_quant_size'] = w_quant - 1  # 因为0没有意义，会白占一个case电路，所以硬件上w_quant减1
        self.weight = weight
        self.bias = Quant(bias, self.f_quant + w_quant)
        self.negedge_threshold = self.negedge_threshold * pow(2, w_quant)
        self.parameter['negedge_threshold'] = self.negedge_threshold

    # 验证仿真结果;从仿真输出中找到这一层的数据;用软件计算正确结果;比较是否一致;打印验证结果
    def forward(self, simulation_data, simulation_id_list):
        data_index = simulation_id_list.index(self.id)
        s_data = ReshapeData(simulation_data[data_index], self.out_shape)
        conv_out_ac_quant, correct, is_zero = CompareConvResult(s_data, self.input_layer.output_data,
                                                                self.weight, self.bias, self.stride,
                                                                self.GetOutputQuant(), self.activate,
                                                                self.negedge_threshold)
        print("%-30s%-20s%-20s" % (self.layer_name, ' compare ' + str(correct), 'is zeros ' + str(is_zero)))
        self.output_data = s_data

# 在一个区域内取最大值，用于缩小特征图
# 输入 4x4:          5x5池化后 (stride=1):
# [1, 2, 3, 4]
# [5, 6, 7, 8]       → [9]（取最大值9）
# [9, 1, 2, 3]
# [4, 5, 6, 7]
# 结构和ConvOrder类似，主要区别是：
# order = MAXPOOL
# padding = 2（5x5池化窗口）
# 没有权重，只是取最大值
class MaxPoolOrder(Order):
    def __init__(self, input_layer, stride: float, output_to_video: bool = False):
        super(MaxPoolOrder, self).__init__()
        padding = 2  # assert padding = 2       // the max pool is for 5*5
        self.input_layer = input_layer
        self.in_shape = input_layer.out_shape
        self.stride = stride
        self.parameter['mask_stride'] = Quant(self.stride, 5)
        self.padding = padding
        self.parameter['order'] = OrderType.MAXPOOL.value
        self.parameter['padding_size'] = padding

        assert len(self.in_shape) == 3, "[Error] Input shape should be 3-dim"
        (c, w, h) = self.in_shape
        self.parameter['row_size'] = h
        self.parameter['col_size'] = w
        self.parameter['feature_input_patch_num'] = np.ceil(c / 8)
        self.parameter['feature_output_patch_num'] = np.ceil(c / 8)
        self.parameter['feature_double_patch'] = 0

        output_w = int(count_equal_a_b(w, self.parameter['mask_stride']))
        output_h = int(count_equal_a_b(h, self.parameter['mask_stride']))
        self.out_shape = (c, output_w, output_h)

        self.parameter['return_patch_num'] = StandardizedStorageSpace(output_w, output_h)
        self.return_patch_num = self.parameter['return_patch_num']
        self.using_space = self.parameter['return_patch_num'] * 4096 * np.ceil(c / 8)

        assert input_layer.return_patch_num is not None, "[Error] input layer should have return patch num"
        self.parameter['feature_patch_num'] = input_layer.return_patch_num
        self.parameter['fea_in_quant_size'] = 7

        # 如果要直接输出到video，确保feature_output_patch_num==1
        self.parameter['output_to_video'] = output_to_video
        self.output_to_video = output_to_video
        if output_to_video:
            assert self.parameter[
                       'feature_output_patch_num'] == 1, "[Error] If use output to video, the total output channel should less than 8"
            self.parameter['return_addr'] = self.out_shape[1]

    def AllocateMemory(self, memory_point_input):
        if self.output_to_video:
            self.parameter['return_addr'] = self.out_shape[1]
            self.allocate_memory = 0
            return memory_point_input
        else:
            self.parameter['return_addr'] = memory_point_input
            self.allocate_memory = self.using_space // 1024
            return memory_point_input + self.using_space

    def SetInputMemory(self):
        self.parameter['feature_input_base_addr'] = self.input_layer.parameter['return_addr']

    def forward(self, simulation_data, simulation_id_list):
        data_index = simulation_id_list.index(self.id)
        s_data = ReshapeData(simulation_data[data_index], self.out_shape)
        pool_out, correct, is_zero = ComparePoolResult(s_data, self.input_layer.output_data, self.stride)
        print("%-30s%-20s%-20s" % (self.layer_name, ' compare ' + str(correct), 'is zeros ' + str(is_zero)))
        self.output_data = s_data

# 把图像放大，这里是放大2倍
# 输入 2x2:       上采样后 4x4:
# [1, 2]          [1, 1, 2, 2]
# [3, 4]    →     [1, 1, 2, 2]
#                 [3, 3, 4, 4]
#                 [3, 3, 4, 4]
# 每个像素复制成2x2的区域。
class UpsampleOrder(Order):
    def __init__(self, input_layer, output_to_video: bool = False):
        super(UpsampleOrder, self).__init__()
        padding = 0  # assert padding = 0
        self.input_layer = input_layer
        self.in_shape = input_layer.out_shape
        self.stride = 1
        self.parameter['mask_stride'] = Quant(self.stride, 5)
        self.padding = padding
        self.parameter['order'] = OrderType.UPSAMPLE.value
        self.parameter['padding_size'] = padding

        assert len(self.in_shape) == 3, "[Error] Input shape should be 3-dim"
        (c, w, h) = self.in_shape
        self.parameter['row_size'] = h
        self.parameter['col_size'] = w
        self.parameter['feature_input_patch_num'] = np.ceil(c / 8)
        self.parameter['feature_output_patch_num'] = np.ceil(c / 8)
        self.parameter['feature_double_patch'] = 0

        output_w = w * 2
        output_h = h * 2
        self.out_shape = (c, output_w, output_h)

        self.parameter['return_patch_num'] = StandardizedStorageSpace(output_w, output_h)
        self.return_patch_num = self.parameter['return_patch_num']
        self.using_space = self.parameter['return_patch_num'] * 4096 * np.ceil(c / 8)

        assert input_layer.return_patch_num is not None, "[Error] input layer should have return patch num"
        self.parameter['feature_patch_num'] = input_layer.return_patch_num
        self.parameter['fea_in_quant_size'] = 7

        # 如果要直接输出到video，确保feature_output_patch_num==1
        self.parameter['output_to_video'] = output_to_video
        self.output_to_video = output_to_video
        if output_to_video:
            assert self.parameter[
                       'feature_output_patch_num'] == 1, "[Error] If use output to video, the total output channel should less than 8"
            self.parameter['return_addr'] = self.out_shape[1]

    def AllocateMemory(self, memory_point_input):
        if self.output_to_video:
            self.parameter['return_addr'] = self.out_shape[1]
            self.allocate_memory = 0
            return memory_point_input
        else:
            self.parameter['return_addr'] = memory_point_input
            self.allocate_memory = self.using_space // 1024
            return memory_point_input + self.using_space

    def SetInputMemory(self):
        self.parameter['feature_input_base_addr'] = self.input_layer.parameter['return_addr']

    def forward(self, simulation_data, simulation_id_list):
        data_index = simulation_id_list.index(self.id)
        s_data = ReshapeData(simulation_data[data_index], self.out_shape)
        upsample_out, correct, is_zero = CompareUpSampleResult(s_data, self.input_layer.output_data)
        print("%-30s%-20s%-20s" % (self.layer_name, ' compare ' + str(correct), 'is zeros ' + str(is_zero)))
        self.output_data = s_data

# 把两个特征图对应位置相加。
# 输入1:         输入2:        输出:
# [1, 2]        [5, 6]        [6, 8]
# [3, 4]    +   [7, 8]    =   [10, 12]
# 参数 independent_memory：
# False：结果覆盖 inputLayerX2 的内存（节省空间）
# True：结果存到新的内存地址
class AddOrder(Order):
    '''
        independent_memory: this parameter is very import, if it is true, it will allocate a new memory for adder result
                            if it is false, the adder result will replace the data in inputLayerX2
    '''

    def __init__(self, inputLayerX1, inputLayerX2, independent_memory=False, output_to_video: bool = False):
        super(AddOrder, self).__init__()
        self.inputLayerX1 = inputLayerX1
        self.inputLayerX2 = inputLayerX2
        self.parameter['order'] = OrderType.ADD.value
        self.parameter['padding_size'] = 0

        (c, w, h) = inputLayerX1.out_shape
        (self.parameter['col_size'], self.parameter['row_size']) = SplitInteger2MinimizeDifference(
            inputLayerX1.using_space // 2 // 8)
        self.parameter['feature_input_patch_num'] = 1
        self.parameter['feature_output_patch_num'] = 1
        self.parameter['feature_double_patch'] = 1  # Add操作需要双patch加载两个输入

        self.out_shape = inputLayerX2.out_shape

        self.using_space = inputLayerX2.using_space
        self.parameter['return_patch_num'] = self.using_space // 4096
        self.return_patch_num = inputLayerX2.return_patch_num

        self.parameter['feature_patch_num'] = inputLayerX2.parameter['return_patch_num'] * inputLayerX2.parameter[
            'feature_output_patch_num']
        self.independent_memory = independent_memory

        # 如果要直接输出到video，确保feature_output_patch_num==1
        self.parameter['output_to_video'] = output_to_video
        self.output_to_video = output_to_video
        if output_to_video:
            assert self.parameter[
                       'feature_output_patch_num'] == 1, "[Error] If use output to video, the total output channel should less than 8"
            self.parameter['return_addr'] = self.out_shape[1]

    # 如果不需要保留inputLayerX2的数据，可以直接覆盖，节省内存
    def AllocateMemory(self, memory_point_input):
        if self.output_to_video:
            self.parameter['return_addr'] = self.out_shape[1]
            return memory_point_input
        elif self.independent_memory:
            self.parameter['return_addr'] = memory_point_input
            return memory_point_input + self.inputLayerX2.using_space
        else:
            # 复用inputLayerX2的内存
            self.parameter['return_addr'] = self.inputLayerX2.parameter['return_addr']
            return memory_point_input

    def SetInputMemory(self):
        self.parameter['feature_input_base_addr'] = self.inputLayerX1.parameter['return_addr']

    def forward(self, simulation_data, simulation_id_list):
        data_index = simulation_id_list.index(self.id)
        s_data = ReshapeData(simulation_data[data_index], self.out_shape)
        add_out_ac_quant, correct, is_zero = CompareAddResult(s_data, [self.inputLayerX1.output_data,
                                                                       self.inputLayerX2.output_data])
        self.output_data = s_data
        print("%-30s%-20s%-20s" % (self.layer_name, ' compare ' + str(correct), 'is zeros ' + str(is_zero)))

# 输入 ──→ Conv1 ──→ Conv2 ──→ Add ──→ 输出
#   │                           ↑
#   └───────────────────────────┘  (跳跃连接)
# 这是深度学习中常用的结构，让梯度更容易传播。
class BottleneckOrder(Order):
    def __init__(self, input_layer, out_channel: int, e: float,
                 add: bool):
        super(BottleneckOrder, self).__init__()
        self.input_layer = input_layer
        self.in_shape = input_layer.out_shape
        (c, w, h) = self.in_shape
        self.conv1 = ConvOrder(input_layer=input_layer, out_channel=int(out_channel * e), stride=1)
        self.conv2 = ConvOrder(input_layer=self.conv1, out_channel=out_channel, stride=1)
        self.add = add
        if add:
            self.add = AddOrder(input_layer, self.conv2)
            self.ModuleList = [self.conv1, self.conv2, self.add]
            self.NameList = ['conv1', 'conv2', 'add']
            self.outputLayer = self.add
        else:
            self.ModuleList = [self.conv1, self.conv2]
            self.NameList = ['conv1', 'conv2']
            self.outputLayer = self.conv2
        self.Weight = []

    def SetWeightAndBias(self, w_quant: list, weight: list, bias: list):
        assert len(weight) == len(w_quant) == len(bias) == 2
        self.conv1.SetWeightAndBias(w_quant[0], weight[0], bias[0])
        self.conv2.SetWeightAndBias(w_quant[1], weight[1], bias[1])

    def forward(self, simulation_data, simulation_id_list):
        self.conv1.forward(simulation_data, simulation_id_list)
        self.conv2.forward(simulation_data, simulation_id_list)
        if self.add:
            self.add.forward(simulation_data, simulation_id_list)


# 输入 → Conv1 → Split ─────────────────────→ Concat → Conv2 → 输出
#                 │                              ↑
#                 └→ Bottle1 → Bottle2 → ...  ────┘
class C2fOrder(Order):
    def __init__(self, input_layer, out_channel: int, n: int, add: bool = False,
                 e: float = 0.5):
        super(C2fOrder, self).__init__()
        self.input_layer = input_layer
        self.conv1 = ConvOrder(input_layer=input_layer, out_channel=int(2 * out_channel * e), stride=1)
        self.spilt = SpiltOrder(self.conv1)
        self.BottleList = []
        for _ in range(n):
            if _ == 0:
                self.BottleList.append(
                    BottleneckOrder(input_layer=self.spilt.VirtualLayer2, out_channel=int(out_channel * e), e=1,
                                    add=add))
            else:
                self.BottleList.append(
                    BottleneckOrder(input_layer=self.BottleList[-1].outputLayer, out_channel=int(out_channel * e),
                                    e=1, add=add))
        bottleListOutLayer = [bottle.outputLayer for bottle in self.BottleList]
        self.concat = ConcatOrder([self.spilt.VirtualLayer1, self.spilt.VirtualLayer2] + bottleListOutLayer)
        self.conv2 = ConvOrder(input_layer=self.concat, out_channel=out_channel, stride=1)
        self.ModuleList = [self.conv1, self.spilt] + self.BottleList + [self.concat, self.conv2]
        self.NameList = ['conv1', 'spilt']
        for Id, layer in enumerate(self.BottleList):
            self.NameList.append("Bottle" + str(Id))
        self.NameList += ['concat', 'conv2']
        self.outputLayer = self.ModuleList[-1]
        self.n = n
        self.Weight = []

    def SetWeightAndBias(self, w_quant: list, weight: list, bias: list):
        assert len(weight) == len(w_quant) == len(bias) == 2 + self.n * 2
        self.conv1.SetWeightAndBias(w_quant=w_quant[0], weight=weight[0], bias=bias[0])
        self.spilt.SetWeightAndBias(None, None, None)
        for i in range(self.n):
            self.BottleList[i].SetWeightAndBias(w_quant=w_quant[1 + i * 2:3 + i * 2],
                                                weight=weight[1 + i * 2:3 + i * 2], bias=bias[1 + i * 2:3 + i * 2])
        self.conv2.SetWeightAndBias(w_quant=w_quant[-1], weight=weight[-1], bias=bias[-1])

    def forward(self, simulation_data, simulation_id_list):
        self.conv1.forward(simulation_data, simulation_id_list)
        self.spilt.VirtualLayer1.output_data, self.spilt.VirtualLayer2.output_data = HalfSpiltArray(
            self.conv1.output_data)
        for bottle in self.BottleList:
            bottle.forward(simulation_data, simulation_id_list)
        self.concat.forward()
        self.conv2.forward(simulation_data, simulation_id_list)

# SPPFOrder 空间金字塔池化;多次池化后拼接，获取不同尺度的特征。
# 输入 → Conv1 ──────────────────────────→ Concat → Conv2 → 输出
#          │                                  ↑
#          └→ Pool1 ─────────────────────────┤
#               │                             │
#               └→ Pool2 ────────────────────┤
#                    │                        │
#                    └→ Pool3 ───────────────┘
class SPPFOrder(Order):
    def __init__(self, input_layer, out_channel: int):
        super(SPPFOrder, self).__init__()
        self.input_layer = input_layer
        self.conv1 = ConvOrder(input_layer=input_layer, out_channel=input_layer.out_shape[0] // 2, stride=1)
        # todo Maxpool
        self.maxpool1 = MaxPoolOrder(input_layer=self.conv1, stride=1)
        self.maxpool2 = MaxPoolOrder(input_layer=self.maxpool1, stride=1)
        self.maxpool3 = MaxPoolOrder(input_layer=self.maxpool2, stride=1)
        self.concat = ConcatOrder([self.conv1, self.maxpool1, self.maxpool2, self.maxpool3])
        self.conv2 = ConvOrder(input_layer=self.concat, out_channel=out_channel, stride=1)
        self.ModuleList = [self.conv1, self.maxpool1, self.maxpool2, self.maxpool3, self.concat, self.conv2]
        self.NameList = ['conv1', 'maxpool1', 'maxpool2', 'maxpool3', 'concat', 'conv2']
        self.outputLayer = self.ModuleList[-1]
        self.Weight = []

    def SetWeightAndBias(self, w_quant: list, weight: list, bias: list):
        assert len(weight) == len(w_quant) == len(bias) == 2
        self.conv1.SetWeightAndBias(w_quant=w_quant[0], weight=weight[0], bias=bias[0])
        self.conv2.SetWeightAndBias(w_quant=w_quant[-1], weight=weight[-1], bias=bias[-1])

    def forward(self, simulation_data, simulation_id_list):
        self.conv1.forward(simulation_data, simulation_id_list)
        # todo Maxpool
        self.maxpool1.forward(simulation_data, simulation_id_list)
        self.maxpool2.forward(simulation_data, simulation_id_list)
        self.maxpool3.forward(simulation_data, simulation_id_list)
        self.concat.forward()
        self.conv2.forward(simulation_data, simulation_id_list)


# 检测头的作用：
# cv2：预测物体的位置（边界框的坐标）
# cv3：预测物体的类别（是人、车、狗... ）
class DetectOrder(Order):
    def __init__(self, layerList, reg_max, class_num):
        super(DetectOrder, self).__init__()
        assert len(layerList) == 3, "Error: the layer input detect should be 3"
        self.layerList = layerList
        self.ModuleList = []
        self.cv2 = []
        self.cv2_name = []
        self.c2 = reg_max * 4
        self.reg_max = reg_max
        for i, inLayer in enumerate(layerList):
            inner_list = [ConvOrder(inLayer, self.c2, 1)]
            inner_list.append(ConvOrder(inner_list[-1], self.c2, 1))
            inner_list.append(ConvOrder(inner_list[-1], self.c2, 1, activate=False))

            inner_list_name = ["Cv2_" + str(i) + "_conv1",
                               "Cv2_" + str(i) + "_conv2",
                               "Cv2_" + str(i) + "_conv3", ]
            self.cv2 += inner_list
            self.cv2_name += inner_list_name
        self.cv3 = []
        self.c3 = class_num
        self.cv3_name = []
        for i, inLayer in enumerate(layerList):
            inner_list = [ConvOrder(inLayer, self.c3, 1)]
            inner_list.append(ConvOrder(inner_list[-1], self.c3, 1))
            inner_list.append(ConvOrder(inner_list[-1], self.c3, 1, negedge_threshold=-177))
            inner_list_name = ["Cv3_" + str(i) + "_conv1",
                               "Cv3_" + str(i) + "_conv2",
                               "Cv3_" + str(i) + "_conv3", ]
            self.cv3 += inner_list
            self.cv3_name += inner_list_name
        self.ModuleList = self.cv2 + self.cv3
        self.ModuleList.append(ChannelSumOrder(self.cv3[2]))
        self.ModuleList.append(ChannelSumOrder(self.cv3[5]))
        self.ModuleList.append(ChannelSumOrder(self.cv3[8]))
        self.NameList = self.cv2_name + self.cv3_name
        self.NameList.append("ChannelSum1")
        self.NameList.append("ChannelSum2")
        self.NameList.append("ChannelSum3")

    def SetWeightAndBias(self, w_quant: list, weight: list, bias: list):
        assert len(weight) == len(w_quant) == len(bias) == 18
        for i, layer in enumerate(self.ModuleList):
            if isinstance(layer, ChannelSumOrder):
                layer.SetWeightAndBias()
            else:
                layer.SetWeightAndBias(w_quant[i], weight[i], bias[i])

    def forward(self, simulation_data, simulation_id_list):
        for layer in self.ModuleList:
            layer.forward(simulation_data, simulation_id_list)


class ChannelSumOrder(Order):
    def __init__(self, inLayer):
        super(ChannelSumOrder, self).__init__()
        self.ModuleList = [ConvOrder(inLayer, 1, 1, activate=False)]
        self.NameList = ["conv1"]
        self.w = np.zeros((1, inLayer.out_shape[0], 3, 3))
        self.w[:, :, 1, 1] = Quant(1, 1)
        self.bias = np.zeros(1)

    def SetWeightAndBias(self):
        self.ModuleList[0].SetWeightAndBias(1, self.w, self.bias)

    def forward(self, simulation_data, simulation_id_list):
        self.ModuleList[0].forward(simulation_data, simulation_id_list)

# 把一个特征图的通道分成两半。输入 (8通道):      分割后:
# [通道0]            VirtualLayer1 (4通道):  VirtualLayer2 (4通道):
# [通道1]            [通道0]                  [通道4]
# [通道2]      →     [通道1]                  [通道5]
# [通道3]            [通道2]                  [通道6]
# [通道4]            [通道3]                  [通道7]
# [通道5]
# [通道6]
# [通道7]
class SpiltOrder(Order):
    def __init__(self, input_layer):
        super(SpiltOrder, self).__init__()
        self.input_layer = input_layer
        self.VirtualLayer1 = VirtualConvOrder(input_layer, 0)
        self.VirtualLayer2 = VirtualConvOrder(input_layer, 1)
        self.ModuleList = [self.VirtualLayer1, self.VirtualLayer2]
        self.NameList = ['virtual1', 'virtual2']

    def AllocateMemory(self, memory_point_input):
        memory_point_input = self.VirtualLayer1.AllocateMemory(memory_point_input)
        memory_point_input = self.VirtualLayer2.AllocateMemory(memory_point_input)
        return memory_point_input

    def SetWeightAndBias(self, w_quant, weight, bias):
        self.VirtualLayer1.SetWeightAndBias(w_quant, weight, bias)
        self.VirtualLayer2.SetWeightAndBias(w_quant, weight, bias)

# 这不是真正的计算层，只是指向原数据的一部分。
class VirtualConvOrder(Order):
    def __init__(self, input_layer, index):
        super(VirtualConvOrder, self).__init__()
        self.input_layer = input_layer
        self.index = index
        (c, w, h) = input_layer.out_shape
        self.out_shape = (c // 2, w, h)
        self.using_space = input_layer.using_space // 2
        assert self.input_layer.return_patch_num is not None, "Error: input_layer.return_patch_num is None"
        self.parameter['return_patch_num'] = self.input_layer.return_patch_num
        self.return_patch_num = self.parameter['return_patch_num']
        self.parameter['feature_output_patch_num'] = self.input_layer.parameter['feature_output_patch_num'] // 2

    # 虚拟层不分配内存，只是指向原数据的不同位置。
    def AllocateMemory(self, memory_point_input):
        if self.index == 0:
            self.parameter['return_addr'] = self.input_layer.parameter['return_addr']
        else:
            self.parameter['return_addr'] = (self.input_layer.parameter['return_addr']
                                             + self.input_layer.using_space // 2)
        return memory_point_input

    def SetWeightAndBias(self, w_quant, weight, bias):
        self.parameter['fea_out_quant_size'] = 7

# 把数据从一个地址复制到另一个地址
# 为什么需要这个？ 有时候需要把数据移动到特定位置，比如为了让多个层的输出连续存放。
class MemcpyOrder(Order):
    def __init__(self, input_layer, otherLayer=None, toOtherLayer=False):
        super(MemcpyOrder, self).__init__()
        self.parameter['order'] = OrderType.MEMCPY.value
        self.toOtherLayer = toOtherLayer
        self.otherLayer = otherLayer
        self.input_layer = input_layer
        self.out_shape = input_layer.out_shape
        self.using_space = input_layer.using_space
        self.out_layer = otherLayer if self.toOtherLayer else self
        self.parameter['return_patch_num'] = self.input_layer.return_patch_num
        self.parameter['feature_output_patch_num'] = input_layer.parameter['feature_output_patch_num']

    def AllocateMemory(self, memory_point_input):
        if not self.toOtherLayer:
            self.parameter['return_addr'] = memory_point_input
            self.allocate_memory = self.using_space // 1024
            return memory_point_input + self.using_space
        else:
            self.parameter['return_addr'] = self.otherLayer.parameter['return_addr']
            return memory_point_input

    def SetInputMemory(self):
        self.parameter['feature_input_base_addr'] = self.input_layer.parameter['return_addr']

    def forward(self, simulation_data, simulation_id_list):
        data_index = simulation_id_list.index(self.id)
        s_data = ReshapeData(simulation_data[data_index], self.out_shape)
        correct = np.array_equal(s_data, self.input_layer.output_data)
        is_zero = np.array_equal(s_data, np.zeros_like(s_data))
        print("%-30s%-20s%-20s" % (self.layer_name, ' compare ' + str(correct), 'is zeros ' + str(is_zero)))
        self.output_data = self.input_layer.output_data

#  把多个特征图在通道维度拼接起来。
# Code
# 输入1 (2通道):     输入2 (3通道):     输出 (5通道):
# [通道1]            [通道3]            [通道1]
# [通道2]      +     [通道4]      =     [通道2]
#                    [通道5]            [通道3]
#                                       [通道4]
#                                       [通道5]
class ConcatOrder(Order):
    def __init__(self, layerList):
        super(ConcatOrder, self).__init__()
        # 确保输入的layerList的w， h维度一致
        for i in range(len(layerList) - 1):
            assert layerList[i + 1].out_shape[1:] == layerList[i].out_shape[1:], \
                "Error concat need the same input shape"

        self.layerList = layerList
        feature_output_patch_num = 0
        output_channel = 0
        for layer in layerList:
            feature_output_patch_num += layer.parameter['feature_output_patch_num']
            output_channel += layer.out_shape[0]
        (c, w, h) = self.layerList[0].out_shape
        # 修复: 根据输出尺寸计算return_patch_num，而不是继承layerList[0]的值
        self.parameter['return_patch_num'] = StandardizedStorageSpace(w, h)
        self.return_patch_num = self.parameter['return_patch_num']
        self.parameter['feature_output_patch_num'] = np.ceil(output_channel / 8)
        self.out_shape = (output_channel, w, h)

    # Concat不分配新内存！它只是把多个层的输出"逻辑上"拼在一起。只要这些层的输出在内存中是连续的，就不需要复制数据。
    def AllocateMemory(self, memory_point_input):
        self.parameter['return_addr'] = self.layerList[0].parameter['return_addr']
        return memory_point_input

    def forward(self):
        self.output_data = np.concatenate([layer.output_data for layer in self.layerList], axis=0)

# 定义输入图像的信息;这是网络的"起点"，告诉后续层输入图像在哪里、多大。
class VideoImage(Order):
    def __init__(self, VideoAddr, ImageShape: tuple):
        super(VideoImage, self).__init__()
        (w, h) = ImageShape
        self.VideoAddr = VideoAddr
        self.parameter['return_patch_num'] = StandardizedStorageSpace(w, h)
        self.return_patch_num = self.parameter['return_patch_num']
        self.parameter['return_addr'] = VideoAddr
        self.parameter['fea_out_quant_size'] = 7
        self.out_shape = (3, w, h)
        self.using_space = self.parameter['return_patch_num'] * 4096


# 这个类负责管理整个模型
class Model(object):
    def __init__(self, FeatureSpaceAddr):
        self.FeatureSpaceAddr = FeatureSpaceAddr # 特征存储的起始地址
        self.weight = []
        self.bias = []
        self.weightAndBias = None
        self.inLayer = None
        self.model = None

    # 展平层:把嵌套的模型结构展平成一个列表
    # 原始结构:                   展平后:
    # Model                       [conv1,
    # ├─ conv1                     c2f. conv1,
    # ├─ c2f                       c2f.bottle1.conv1,
    # │  ├─ conv1                  c2f.bottle1.conv2,
    # │  ├─ bottle1                c2f.conv2,
    # │  │  ├─ conv1               conv2]
    # │  │  └─ conv2
    # │  └─ conv2
    # └─ conv2
    def FlattenLayer(self, model, insert_name=False):
        layerList = []
        layerName = []
        for name, layer in model.items():
            if layer.ModuleList is None:
                layerList.append(layer)
                if insert_name:
                    layer.layer_name = name
                layerName.append(name)
            else:
                childName, childLayer = self.GetChildLayer(layer, name)
                for i in range(len(childLayer)):
                    layerList.append(childLayer[i])
                    if insert_name:
                        childLayer[i].layer_name = childName[i]
                    layerName.append(childName[i])
        return layerName, layerList

    def GetChildLayer(self, layer, fatherName):
        childLayer = []
        childName = []
        for Id, l in enumerate(layer.ModuleList):
            if l.ModuleList is None:
                childLayer.append(l)
                childName.append(fatherName + '.' + layer.NameList[Id])
            else:
                ccName, ccLayer = self.GetChildLayer(l, layer.NameList[Id])
                for i in range(len(ccLayer)):
                    childLayer.append(ccLayer[i])
                    childName.append(fatherName + '.' + ccName[i])
        return childName, childLayer

    # 按顺序给每一层分配内存;把层之间的输入输出地址连接起来
    def AllocateMemory(self):
        memory_point = self.FeatureSpaceAddr
        flattenName, flattenLayer = self.FlattenLayer(self.model)
        ff = copy.deepcopy(flattenName)
        # 调整concat、adder层指向的对象的排列顺序
        for layer in ff:
            if "concat" in layer:
                index = flattenName.index(layer)
                replace_list = []
                for i, l in enumerate(flattenLayer[index].layerList):
                    if isinstance(l, AddOrder):
                        if not l.independent_memory:
                            replace_list.append(l.inputLayerX2)
                        else:
                            replace_list.append(l)
                    else:
                        replace_list.append(l)
                flattenLayer, flattenName = reorderPosition(flattenLayer, replace_list, flattenName)
                # # 删除concat层
                # flattenName.remove(layer)
                # flattenLayer.pop(index)
            elif "add" in layer:
                index = flattenName.index(layer)
                flattenLayer, flattenName = reorderPosition(flattenLayer, [flattenLayer[index].inputLayerX1,
                                                                           flattenLayer[index].inputLayerX2],
                                                            flattenName)
        print("Before allocate memory: {} KB".format(memory_point // 1024))
        for i, layer in enumerate(flattenLayer):
            name = flattenName[i]
            memory_point = layer.AllocateMemory(memory_point)
        print("After allocate memory: {} KB total allocate {} KB".format(memory_point // 1024, (
                memory_point - self.FeatureSpaceAddr) // 1024))

        # connect to input layer
        for layer in flattenLayer:
            layer.SetInputMemory()

    # 打印内存使用情况
    # ---------------------- Model memory allocatesummary - ---------------------
    # layer    name    using    space    Start    Address    params
    # ID: 0    Conv_Q0.conv1    320    KB    0x02800000    864
    def PrintModelMemoryUsing(self):
        print("---------------------- Model memory allocate summary ---------------------- ")
        print("%-30s%20s%20s%20s" % ("layer name", "using space", "Start Address", "params"))
        flattenName, flattenLayer = self.FlattenLayer(self.model)
        total_space = 0
        total_params = 0
        for index, layer in enumerate(flattenLayer):
            params = None if layer.weight is None else layer.weight.reshape(-1).shape[0]
            print("ID:%-4d%-30s%20s%20s%20s" % (
                flattenLayer[index].parameter['id'], flattenName[index], str(layer.allocate_memory) + "KB",
                "0x" + hex(layer.parameter['return_addr'])[2:].zfill(8), params))
            total_space += layer.allocate_memory
            total_params = total_params + params if params is not None else total_params
        print("%-30s%20s%20s%20s" % ("total", total_space, "-", total_params))

    def IntParameter(self):
        flattenName, flattenLayer = self.FlattenLayer(self.model)
        for layer in flattenLayer:
            layer.ChangeParameter2Int()

    def MakeWeight(self):
        Weight = []
        bias = []
        flattenName, flattenLayer = self.FlattenLayer(self.model)
        for layer in flattenLayer:
            w, b = layer.MakeWeight()
            if w is not None:
                Weight.append(w)
                bias.append(b)

        return Weight, bias

    def MakeWeightBiasBin(self, c_Folder):
        # 8个输出通道一组
        WeightAndBias = []
        # IC=8: 每组权重8个(128bit)，需要填充到16个(256bit)以匹配FIFO输出宽度
        padding_weights = np.zeros(8, dtype=np.int16)  # 8个零值填充
        for i in range(len(self.weight)):
            w = self.weight[i]
            b = self.bias[i]
            (out_c, in_c, _, _) = w.shape
            assert len(b) == out_c
            for j in range(0, out_c, 8):
                patch_w = w[j:j + 8, :, :, :]
                patch_b = b[j:j + 8]
                for d in range(in_c):
                    # IC=8: 每行权重后填充8个零，使每次FIFO读取的256bit中低128bit为有效数据
                    weight_line = patch_w[:, d, :, :].reshape(-1)  # 8*9=72个权重
                    # 按每8个权重一组，填充到16个
                    padded_weight = []
                    for k in range(0, len(weight_line), 8):
                        padded_weight.append(weight_line[k:k+8].tobytes())
                        padded_weight.append(padding_weights.tobytes())
                    WeightAndBias.extend(padded_weight)
                    if d == 0:
                        WeightAndBias.append(patch_b.reshape(-1).astype(np.int32).tobytes())
        if not os.path.exists(c_Folder):
            os.makedirs(c_Folder)
        with open(c_Folder + "/weight.bin", "wb") as f:
            for by in WeightAndBias:
                f.write(by)
        # IC=8: 计算实际权重文件大小，用于设置weight_data_length
        self.weight_file_size = sum(len(by) for by in WeightAndBias)
        return WeightAndBias

    # 遍历所有层，生成完整的指令序列
    def GenerateCode(self, c_Folder):
        code = []
        flattenName, flattenLayer = self.FlattenLayer(self.model)
        index = 0
        code.append(hex(RegisterType.refresh_order_ram.value * 4)[2:].zfill(2) + " " + hex(0)[2:].zfill(8))
        # IC=8: 使用实际权重文件大小而非硬编码值
        weight_len = getattr(self, 'weight_file_size', 0x011B0000)
        code.append(hex(RegisterType.weight_data_length.value * 4)[2:].zfill(2) + " " + hex(weight_len)[2:].zfill(8))
        for layer in flattenLayer:
            if isinstance(layer, (ConvOrder, AddOrder, MemcpyOrder, MaxPoolOrder, UpsampleOrder)):
                layer.id = index
                layer.parameter['id'] = index
                code += layer.CompileOrder2Code()
                index += 1
        code.append(hex(RegisterType.order.value * 4)[2:].zfill(2) + " " + hex(OrderType.FINISH.value)[2:].zfill(8))
        code.append(hex(RegisterType.push_order_en.value * 4)[2:].zfill(2) + " " + hex(0)[2:].zfill(8))
        code.append(hex(RegisterType.task_start.value * 4)[2:].zfill(2) + " " + hex(0)[2:].zfill(8))
        if not os.path.exists(c_Folder):
            os.makedirs(c_Folder)
        with open(c_Folder + "/order_code.txt", 'w') as f:
            for o in code:
                f.write(o)
                f.write('\n')

    def GenerateInstruction(self, c_Folder):
        instruction = []
        flattenName, flattenLayer = self.FlattenLayer(self.model)
        index = 0
        instruction.append(np.uint8(RegisterType.refresh_order_ram.value).tobytes() + np.uint32(0).tobytes())
        # IC=8: 使用实际权重文件大小而非硬编码值
        weight_len = getattr(self, 'weight_file_size', 0x011B0000)
        instruction.append(np.uint8(RegisterType.weight_data_length.value).tobytes() + np.uint32(weight_len).tobytes())
        for layer in flattenLayer:
            if isinstance(layer, (ConvOrder, AddOrder, MemcpyOrder, MaxPoolOrder, UpsampleOrder)):
                layer.id = index
                layer.parameter['id'] = index
                instruction += layer.CompileOrder2Instruction()
                index += 1
        instruction.append(np.uint8(RegisterType.order.value).tobytes() + np.uint32(OrderType.FINISH.value).tobytes())
        instruction.append(np.uint8(RegisterType.push_order_en.value).tobytes() + np.uint32(0).tobytes())
        instruction.append(np.uint8(255).tobytes() + np.uint32(255).tobytes())
        f = open(c_Folder + "/instruc.bin", 'wb')
        for o in instruction:
            f.write(o)
        f.close()

    def GenerateVisualInstruction(self, c_Folder):
        VisualInstruction = []
        flattenName, flattenLayer = self.FlattenLayer(self.model)
        index = 0
        VisualInstruction.append("%-10s" % VisualRegisterType.refresh_order_ram.value)
        VisualInstruction.append("%-10s" % "SET" + "%-10s" % "WLEN" + "%-10s" % "0x011B0000")
        for layer in flattenLayer:
            if isinstance(layer, (ConvOrder, AddOrder, MemcpyOrder, MaxPoolOrder, UpsampleOrder)):
                layer.id = index
                layer.parameter['id'] = index
                VisualInstruction += layer.VisualInstruction()
                index += 1
        VisualInstruction.append(
            "%-10s" % "SET" + "%-10s" % "ORDER" + "%-10s" % ("0x" + hex(OrderType.FINISH.value)[2:].zfill(8)))
        VisualInstruction.append("%-10s" % VisualRegisterType.push_order_en.value)
        f = open(c_Folder + "/instruction_visual.txt", 'w')
        for o in VisualInstruction:
            f.write(o)
            f.write("\n")
        f.close()

    def SetWeightLength(self):
        flattenName, flattenLayer = self.FlattenLayer(self.model)

    @staticmethod
    def RemoveNoCalculateLayers(layerName, layerList):
        index = []
        for i, layer in enumerate(layerList):
            if isinstance(layer, (VirtualConvOrder, ConcatOrder)):
                index.append(i)
        layerList = [layerList[i] for i in range(len(layerList)) if i not in index]
        layerName = [layerName[i] for i in range(len(layerName)) if i not in index]
        return layerName, layerList

    def CompareResult(self, simulation_data, simulation_id_list):
        self.inLayer.output_data = ReshapeData(simulation_data[0], self.inLayer.out_shape)
        simulation_data.pop(0)
        simulation_id_list.pop(0)
        for name, layer in self.model.items():
            if isinstance(layer, (ConvOrder, C2fOrder, SPPFOrder, UpsampleOrder, DetectOrder)):
                layer.forward(simulation_data, simulation_id_list)
            elif isinstance(layer, ConcatOrder):
                layer.forward()
