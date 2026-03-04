from enum import Enum
import numpy as np
import torch
from torch.nn.functional import conv2d, pad, max_pool2d, upsample, interpolate
import cv2
import os

# 目标检测的类别名称列表
# label_dict = ["人", "自行车", "汽车", "摩托车", "飞机", "巴士", "火车", "卡车", "船", "红绿灯",
#               "消防栓", "停止标", "停车表", "长椅", "鸟", "猫", "狗", "马", "羊", "牛",
#               "大象", "熊", "斑马", "长颈鹿", "背包", "雨伞", "手提包", "领带", "行李箱", "飞盘",
#               "滑雪板", "滑雪板", "运动球", "风筝", "棒球棒", "棒球手", "滑板", "冲浪板",
#               "网球拍", "瓶子", "红酒杯", "杯子", "叉子", "刀", "勺子", "碗", "香蕉", "苹果",
#               "三明治", "橙子", "西兰花", "胡萝卜", "热狗", "披萨", "甜甜圈", "蛋糕", "椅子", "沙发",
#               "盆栽植", "床", "餐桌", "马桶", "电视", "笔记本", "鼠标", "遥控器", "键盘",
#               "手机", "微波炉", "烤箱", "面包机", "水槽", "冰箱", "书", "时钟", "花瓶", "剪刀",
#               "泰迪熊", "吹风机", "牙刷"]
label_dict = ["person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat", "traffic light",
              "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow",
              "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
              "ski", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove", "skateboard", "surfboard",
              "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
              "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
              "potted plant", "bed", "dining table", "toilet", "television", "laptop", "mouse", "remote control", "keyboard",
              "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors",
              "teddy bear", "hair dryer", "toothbrush"]


# 把长的参数名映射成短的缩写//硬件代码对应get order.v和instruction.txt
VisualMap = {"order": "ORDER",
             "feature_input_base_addr": "FIBA",
             "feature_input_patch_num": "FIPN",
             "feature_output_patch_num": "FOPN",
             "feature_double_patch": "FDP",
             "feature_patch_num": "FPN",
             "row_size": "ROWS",
             "col_size": "COLS",
             "weight_quant_size": "WQS",
             "fea_in_quant_size": "FIQS",
             "fea_out_quant_size": "FOQS",
             "mask_stride": "MS",
             "return_addr": "RETAD",
             "return_patch_num": "RETPN",
             "padding_size": "PADS",
             "activate": "ACT",
             "id": "ID",
             "negedge_threshold": "NEGTH",
             "output_to_video": "OPTV"
             }

# 定义硬件支持的操作类型,这就像是硬件能听懂的"指令集"。硬件只能执行这6种操作。//硬件主状态机对应的集中算子操作，包含在instruction.txt
class OrderType(Enum):
    IDLE = 0
    CONVOLUTION = 1
    ADD = 2
    MAXPOOL = 3
    UPSAMPLE = 4
    FINISH = 5

# 硬件代码对应get order.v和instruction.txt
class VisualRegisterType(Enum):
    push_order_en = "PUSH_ORDER"
    task_start = "TASK_START"
    refresh_order_ram = "REFRESH_ORDER"
    accelerator_restart = "ACCELERATOR_RESTART"


# 硬件寄存器的地址,硬件有很多"寄存器"（可以理解为硬件的变量），每个寄存器有一个地址。比如要设置输入地址，就往地址1写数据。//对应get order.v的axi lite寄存器地址
class RegisterType(Enum):
    push_order_en = 18
    task_start = 20
    refresh_order_ram = 21
    accelerator_restart = 25
    order = 0
    feature_input_base_addr = 1
    feature_input_patch_num = 2
    feature_output_patch_num = 3
    feature_double_patch = 4
    feature_patch_num = 5
    row_size = 6
    col_size = 7
    weight_quant_size = 8
    fea_in_quant_size = 9
    fea_out_quant_size = 10
    mask_stride = 11
    return_addr = 12
    return_patch_num = 13
    padding_size = 14
    weight_data_length = 15
    activate = 16
    id = 17
    output_to_video = 28


# class VisualRegisterType(Enum):
#     push_order_en = "PUSH_ORDER"
#     task_start = "TASK_START"
#     refresh_order_ram = "REFRESH_ORDER"
#     accelerator_restart = "ACCELERATOR_RESTART"

# 参数名和寄存器地址的双向查找
def IdMapping(Id):
    MappingDict = {"order": 0,
                   "feature_input_base_addr": 1,
                   "feature_input_patch_num": 2,
                   "feature_output_patch_num": 3,
                   "feature_double_patch": 4,
                   "feature_patch_num": 5,
                   "row_size": 6,
                   "col_size": 7,
                   "weight_quant_size": 8,
                   "fea_in_quant_size": 9,
                   "fea_out_quant_size": 10,
                   "mask_stride": 11,
                   "return_addr": 12,
                   "return_patch_num": 13,
                   "padding_size": 14,
                   "weight_data_length": 15,
                   "activate": 16,
                   "id": 17,
                   "negedge_threshold": 26,
                   "output_to_video": 28
                   }
    if isinstance(Id, int):
        for key, value in MappingDict.items():
            if Id == value:
                return key
        raise ValueError("[Error] Invalid Id")
    elif isinstance(Id, str):
        return MappingDict.get(Id, '[Error] Invalid Key name')

    raise ValueError("[Error] You must use Id to catch Key or Use Key to catch Id")

# 计算标准化的存储空间,硬件内存是按256字节为单位分配的。如果需要存储 w×h 个数据，需要多少个256字节的块？
def StandardizedStorageSpace(w, h):
    stand_f = np.ceil(w * h / 256)
    return stand_f

# 把一个数分解成两个因数，使它们的差最小,硬件处理二维数据时，希望行和列的大小接近，这样效率更高。
def SplitInteger2MinimizeDifference(n):
    sqrt_n = int(np.sqrt(n))
    for i in range(sqrt_n, 0, -1):
        if n % i == 0:
            return i, n // i


class NameGenerator(object):
    def __init__(self, typeList):
        self.typeList = typeList
        self.nameNum = np.ones(len(self.typeList))

    def reset(self):
        self.nameNum = np.ones(len(self.typeList))

    def generateName(self, typeE):
        name = ""
        for index, typeName in enumerate(self.typeList):
            if isinstance(typeE, typeName):
                Id = self.nameNum[index]
                name = typeE.__class__.__name__ + "_" + str(int(Id))
                self.nameNum[index] += 1
        if name == "":
            name = "Unknown Type"
        return name


"""
    list2是list1的子集，list3是list1的一 一映射，此函数将list2中的元素在list1中的位置移到一起，同时list3也会做相同的变化。
    例如：
        list1 = [1, 3, 6, 9, 8, 10]
        list2 = [6, 3, 10]
        list3 = ['a', 'b', 'c', 'd', 'e', 'f']
        new_list1, new_list3 = reorder_lists_fixed_position(list1, list2, list3)
        print(new_list1)  # [1, 6, 3, 10, 9, 8]
        print(new_list3)  # ['a', 'c', 'b', 'f', 'd', 'e']
"""


# 重新排列列表中元素的位置;在内存分配时，某些层的数据需要连续存放（比如concat操作需要把多个层的输出拼在一起），这个函数帮助调整顺序。
def reorderPosition(list1, list2, list3):
    first_element = list2[0]
    first_index = list1.index(first_element)
    shift_index = 0
    for item in list2:
        if item != first_element:
            if list1.index(item) < first_index:
                shift_index += 1
    # 构建索引映射
    index_map = {value: i for i, value in enumerate(list1)}

    # 按 list2 的顺序提取元素，排除第一个元素
    subset1 = [item for item in list1 if item in list2 and item != first_element]
    subset3 = [list3[index_map[item]] for item in subset1]

    # 剩余部分的元素
    rest1 = [item for item in list1 if item not in list2]
    rest3 = [list3[index_map[item]] for item in rest1]

    # 确保第一个元素位置不变
    new_list1 = rest1[:first_index - shift_index] + [first_element] + subset1 + rest1[first_index - shift_index:]
    new_list3 = rest3[:first_index - shift_index] + [list3[index_map[first_element]]] + subset3 + rest3[
                                                                                                  first_index - shift_index:]

    return new_list1, new_list3


def CheckContinuity(list1, list2, list3):
    # 获取 list2 中每个元素在 list1 中的索引
    indices = [list1.index(value) for value in list2 if value in list1]

    # 检查索引是否连续
    is_list1_continuous = all(indices[i] + 1 == indices[i + 1] for i in range(len(indices) - 1))

    # 提取 list3 的映射部分
    mapped_values = [list3[list1.index(value)] for value in list2 if value in list1]

    # 检查映射是否连续
    is_list3_continuous = all(
        list3.index(mapped_values[i]) + 1 == list3.index(mapped_values[i + 1])
        for i in range(len(mapped_values) - 1)
    )

    return is_list1_continuous, is_list3_continuous


def Quant(x, bit):
    if isinstance(x, torch.Tensor):
        x = x.detach().cpu().numpy()
    scale = 2 ** bit
    return np.floor(x * scale)


def deQuant(x, bit):
    if isinstance(x, torch.Tensor):
        x = x.detach().cpu().numpy()
    scale = 2 ** bit
    x = x.astype(np.float32)
    return x / scale


def MakePictureBin(picture, c_Folder):
    picture = np.concatenate([picture, np.zeros((480, 640, 5))], axis=2).squeeze().astype(np.int16)
    if not os.path.exists(c_Folder):
        os.makedirs(c_Folder)
    with open(c_Folder + "/picture.bin", 'wb') as f:
        f.write(picture.tobytes())


def CompareConvResult(simulation_result, input_data, w, b, stride, quant, activate, negedge_threshold):
    input_data = torch.from_numpy(input_data.astype(np.int64))
    w = torch.from_numpy(w.astype(np.int64))
    b = torch.from_numpy(b.astype(np.int64))

    out = conv2d(input_data, weight=w, bias=b, stride=stride, padding=1)
    out = out - torch.tensor(negedge_threshold)
    conv_out_ac = torch.relu(out).detach().cpu().numpy() if activate else out.detach().cpu().numpy()
    conv_out_ac_quant = conv_out_ac // pow(2, quant)
    conv_out_ac_quant = conv_out_ac_quant.astype(np.int16)
    conv_out = out.detach().cpu().numpy()

    correct = np.array_equal(conv_out_ac_quant, simulation_result)
    is_zero = np.array_equal(conv_out_ac_quant, np.zeros_like(conv_out_ac_quant))

    return conv_out_ac_quant, correct, is_zero


def ComparePoolResult(simulation_result, input_data, stride):
    # input_data = torch.from_numpy(input_data.astype(np.int64))
    input_data = torch.from_numpy(input_data.astype(np.float32)).unsqueeze(0)

    out = max_pool2d(input_data, kernel_size=5, stride=stride, padding=2)
    pool_out = out.detach().cpu().numpy()

    correct = np.array_equal(pool_out, simulation_result)
    is_zero = np.array_equal(pool_out, np.zeros_like(pool_out))

    return pool_out, correct, is_zero


def CompareUpSampleResult(simulation_result, input_data):
    input_data = torch.from_numpy(input_data.astype(np.float32)).unsqueeze(0)

    out = interpolate(input_data, scale_factor=2, mode='nearest').squeeze()
    upsample_out = out.detach().cpu().numpy().astype(np.int32)

    correct = np.array_equal(upsample_out, simulation_result)
    is_zero = np.array_equal(upsample_out, np.zeros_like(upsample_out))

    return upsample_out, correct, is_zero


def CompareAddResult(simulation_result, input_data):
    output_data = input_data[0] + input_data[1]
    correct = np.array_equal(output_data, simulation_result)
    is_zero = np.array_equal(output_data, np.zeros_like(output_data))
    return output_data, correct, is_zero


def GetConvDataFromMemory(memory, shape, first_addr, length):
    first_addr = int(first_addr)
    length = int(length)
    assert len(shape) == 3
    (c, w, h) = shape
    c_i = np.ceil(c / 8).astype(np.int64) * 8
    f_start = first_addr // 2
    f_end = (first_addr + length) // 2
    output = memory[f_start:f_end].reshape(-1).reshape(c_i // 8, -1, 8).transpose(0, 2, 1).reshape(c_i, -1)[:c, :]
    output = output[:, :h * w].reshape(c, h, w)

    return output


# 把硬件输出的数据格式转换成标准格式;硬件为了并行计算，数据存储方式和软件不一样。这个函数做格式转换。
# 简化理解：
# 硬件存储：为了8路并行，数据按特殊方式排列
# 软件格式：(通道数, 宽, 高) 的标准格式
# 这个函数：硬件格式 → 软件格式
def ReshapeData(data, shape):
    assert len(shape) == 3
    (c, w, h) = shape
    c_i = np.ceil(c / 8).astype(np.int64) * 8
    output = data.reshape(-1).reshape(c_i // 8, -1, 8).transpose(0, 2, 1).reshape(c_i, -1)[:c, :]
    output = output[:, :h * w].reshape(c, h, w)

    return output

# 把数据从通道维度切成两半
def HalfSpiltArray(input_data):
    (c, _, _) = input_data.shape
    return input_data[:c // 2, :, :], input_data[c // 2:, :, :]


def SelectValidBox(box, cls, anchor, stride, Csum, conf=0.20):
    logit = np.log(conf / (1 - conf))
    # 当cls输出的最大值小于logit时，则可排除
    b_max = cls.max(axis=0)
    b_valid = b_max > logit
    box_valid = box[:, b_valid]
    cls_valid = Sigmoid(cls[:, b_valid])
    anchor_valid = anchor[b_valid, :]
    stride_valid = stride[b_valid, :]
    return box_valid, cls_valid, anchor_valid, stride_valid

# 生成锚点（anchor）;YOLO检测时，会在图像上生成很多"锚点"，每个锚点预测一个目标框。这个函数生成这些锚点的坐标。
def MakeAnchors(box, cls, strides=(8, 16, 32)):
    anchor_points, stride_list = [], []
    for i, stride in enumerate(strides):
        _, h, w = box[i].shape
        sx = np.arange(start=0, stop=w, dtype=box[i].dtype) + 0.5
        sy = np.arange(start=0, stop=h, dtype=box[i].dtype) + 0.5
        sy, sx = np.meshgrid(sy, sx, indexing="ij")
        anchor_points.append(np.stack((sx, sy), axis=-1).reshape(-1, 2))
        stride_list.append(np.full((h * w, 1), stride, dtype=box[i].dtype))
        box[i] = box[i].reshape(_, -1)
        cls[i] = cls[i].reshape(cls[i].shape[0], -1)
    return np.concatenate(anchor_points), np.concatenate(stride_list), box, cls

# Softmax函数，把数值转换成概率
def Softmax(data, dim):
    max_values = np.max(data, axis=dim, keepdims=True)
    exp_data = np.exp(data - max_values)

    sum_exp = np.sum(exp_data, axis=dim, keepdims=True)
    return exp_data / sum_exp

# Sigmoid函数，把数值压缩到0-1之间
def Sigmoid(data):
    return 1 / (1 + np.exp(-data))


def DFL(box, reg_max, anchor, stride, xywh=False):
    assert box.shape[0] == 4 * reg_max, "Error: first dim should be 4 * reg_max"
    box = box.reshape(4, reg_max, -1)
    # softmax
    box_softmax = Softmax(box, dim=1)
    # conv DFL
    kernel = np.arange(16).reshape(1, 16, 1)
    result = np.sum(box_softmax * kernel, axis=1, keepdims=True).squeeze()
    # depacked to xywh
    result = result.transpose(1, 0)
    lt, rb = (result[:, :2], result[:, 2:])
    x1y1 = anchor - lt
    x2y2 = anchor + rb
    if xywh:
        c_xy = (x1y1 + x2y2) / 2
        wh = x2y2 - x1y1
        box_xywh = np.concatenate((c_xy, wh), axis=1) * stride
        return box_xywh
    else:
        box = np.concatenate((x1y1, x2y2), axis=1) * stride
        return box


# 非极大值抑制（NMS）;检测时可能会有很多重叠的框检测到同一个物体。NMS的作用是去除重复的框，只保留最好的一个。
def NonMaximumSuppression(box, score, iou_threshold=0.5):
    """
    实现非极大抑制（NMS）。

    参数：
    - boxes: numpy.ndarray, 形状为 (N, 4)，每一行表示一个边界框 [x1, y1, x2, y2]。
    - scores: numpy.ndarray, 形状为 (N,)，每个边界框的置信分数。
    - iou_threshold: float, IOU 阈值，超过此值的框会被抑制。

    返回：
    - keep: list，保留的边界框索引。
    """
    if len(box) == 0:
        return []

    # 计算每个框的面积
    x1, y1, x2, y2 = box[:, 0], box[:, 1], box[:, 2], box[:, 3]
    areas = (x2 - x1 + 1) * (y2 - y1 + 1)

    # 按置信分数降序排序
    order = score.argsort()[::-1]

    keep = []  # 存储保留下来的边界框索引

    while order.size > 0:
        # 当前分数最高的框
        i = order[0]
        keep.append(box[i, :])

        # 计算当前框与其他框的 IOU
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])

        # 计算交集面积
        inter_width = np.maximum(0, xx2 - xx1 + 1)
        inter_height = np.maximum(0, yy2 - yy1 + 1)
        intersection = inter_width * inter_height

        # 计算 IOU（交并比）
        iou = intersection / (areas[i] + areas[order[1:]] - intersection)

        # 保留 IOU 小于阈值的框
        inds = np.where(iou <= iou_threshold)[0]
        order = order[inds + 1]

    return keep


# 在图像上画出检测框和标签
def ShowPicture(boxes, label, image, imageName, save=False):
    img = image.copy()
    img = img.astype(np.uint8)
    for i in range(boxes.shape[0]):
        lp = (int(boxes[i, 0]), int(boxes[i, 1]))
        rb = (int(boxes[i, 2]), int(boxes[i, 3]))
        cv2.rectangle(img, lp, rb, (0, 255, 0), 2)
        cv2.putText(img, label_dict[label[i]], (lp[0], lp[1] - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 1)
    if save:
        cv2.imwrite(imageName + ".png", img)
    img = cv2.resize(img, (0, 0), fx=2, fy=2)
    cv2.imshow(imageName, img)
    cv2.waitKey(0)

# 等比例缩放图像并填充边缘;把任意尺寸的图像调整到目标尺寸，保持比例不变，空白处用灰色填充。
def letterbox(img, target_size=(640, 480), color=(114, 114, 114), auto=True, scale_fill=False, scale_up=True):
    """
    Resize and pad image to meet the target size using letterboxing.

    Args:
        img (numpy.ndarray): Original input image.
        target_size (tuple): Target size (width, height).
        color (tuple): Padding color (default is gray, (114, 114, 114)).
        auto (bool): Whether to automatically adjust size to be divisible by 32.
        scale_fill (bool): Whether to force resize to target size without padding.
        scale_up (bool): Allow scaling up if the input image is smaller than target size.

    Returns:
        padded_img (numpy.ndarray): Letterboxed image.
        ratio (tuple): Width and height scaling ratio.
        padding (tuple): Padding added to (top, bottom, left, right).
    """
    # Original image shape
    h, w = img.shape[:2]
    target_w, target_h = target_size

    # Scale ratio (new / old)
    scale = min(target_w / w, target_h / h)
    if not scale_up:
        scale = min(scale, 1.0)

    # Compute resized image size
    new_w, new_h = int(w * scale), int(h * scale)

    # Resize the image
    resized_img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

    # Compute padding
    dw, dh = target_w - new_w, target_h - new_h  # Width and height padding
    if auto:  # Make padding even on both sides
        dw, dh = np.mod(dw, 32), np.mod(dh, 32)
    dw //= 2
    dh //= 2

    # Add border (padding)
    padded_img = cv2.copyMakeBorder(resized_img, dh, target_h - new_h - dh, dw, target_w - new_w - dw,
                                    cv2.BORDER_CONSTANT, value=color)

    # Return the padded image, scaling ratio, and padding info
    return padded_img, (scale, scale), (dw, dh)


def ChangeBGR2RGB(image):
    image = image.copy()
    image = image[..., ::-1]
    return image

# 4位二进制转1位十六进制
def fourBin2OneHex(four_bin: str) -> str:
    '''
    函数功能：4位2进制字符串 -> 1位16进制字符串\n
    输入：4位2进制字符串，输入范围0000~1111\n
    输出：1位16进制字符串
    '''
    if (four_bin == '0000'):
        return '0'
    elif (four_bin == '0001'):
        return '1'
    elif (four_bin == '0010'):
        return '2'
    elif (four_bin == '0011'):
        return '3'
    elif (four_bin == '0100'):
        return '4'
    elif (four_bin == '0101'):
        return '5'
    elif (four_bin == '0110'):
        return '6'
    elif (four_bin == '0111'):
        return '7'
    elif (four_bin == '1000'):
        return '8'
    elif (four_bin == '1001'):
        return '9'
    elif (four_bin == '1010'):
        return 'a'
    elif (four_bin == '1011'):
        return 'b'
    elif (four_bin == '1100'):
        return 'c'
    elif (four_bin == '1101'):
        return 'd'
    elif (four_bin == '1110'):
        return 'e'
    elif (four_bin == '1111'):
        return 'f'
    else:
        int('输入2进制字符' + four_bin + '错误，2进制只能包含0或1')


def signed_bin2hex(bin_str: str, hex_width: int = -1) -> str:
    input_bin_str = bin_str
    bin_str = bin_str.strip()
    if (bin_str[:2] == '0b'):  # 2进制字符串以0b开头
        bin_str = bin_str[2:]
    elif (bin_str[0] == '0' or bin_str[0] == '1'):
        pass
    else:
        int('输入 ' + bin_str + ' 不合法，输入必须为2进制补码，不允许带正负号 且 首字符不能是下划线')
    # 检查输入是否合法，末尾字符不能是下划线 且 不能出现连续的两个下划线
    if (bin_str[-1] == '_' or '__' in bin_str):
        int('输入 ' + bin_str + ' 不合法，末尾字符不能是下划线 且 不能出现连续的两个下划线')
    else:
        bin_str = bin_str.replace('_', '')  # 输入合法则去除下划线
    # 去掉2进制补码字符串前面多余的符号位，保留两位
    for i in range(len(bin_str) - 1):
        if (bin_str[i + 1] == bin_str[0]):
            if (i + 1 == len(bin_str) - 1):
                bin_str = bin_str[i:]
            else:
                continue
        else:
            bin_str = bin_str[i:]
            break
    if (len(bin_str) % 4 > 0):  # 补符号位到位宽为4的倍数
        bin_str = bin_str[0] * (4 - len(bin_str) % 4) + bin_str
    hex_str = ''
    for i in range(int(len(bin_str) / 4)):
        hex_str += fourBin2OneHex(bin_str[i * 4: i * 4 + 4])
    if (hex_width == -1):
        pass
    elif (hex_width < len(hex_str)):
        print('位宽参数' + str(hex_width) + ' < 2进制补码' + input_bin_str + '输出16进制补码'
              + '0x' + hex_str + '实际位宽' + str(len(hex_str)) + '，请修正位宽参数')
    else:
        if (hex_str[0] in ['0', '1', '2', '3', '4', '5', '6', '7']):
            hex_str = '0' * (hex_width - len(hex_str)) + hex_str
        else:
            hex_str = 'f' * (hex_width - len(hex_str)) + hex_str
    return '0x' + hex_str


def signed_dec2bin(dec_num: int, bin_width: int = -1) -> str:
    dec_num_str = str(dec_num)
    if (type(dec_num) == str):
        dec_num = int(dec_num.strip())
    if (dec_num == 0):
        bin_str = '0'
    elif (dec_num > 0):
        bin_str = '0' + bin(dec_num)[2:]  # 补符号位0
    else:
        for i in range(10000):
            if (2 ** i + dec_num >= 0):
                bin_str = bin(2 ** (i + 1) + dec_num)[2:]  # 一个负数num的补码等于（2**i + dec_num)
                break
    if (bin_width == -1):
        pass
    elif (bin_width < len(bin_str)):
        # 实际位宽大于设定位宽则报警告，然后按实际位宽输出
        print('位宽参数' + str(bin_width) + ' < 10进制' + dec_num_str + '输出2进制补码'
              + '0b' + bin_str + '实际位宽' + str(len(bin_str)) + '，请修正位宽参数')
    else:
        bin_str = bin_str[0] * (bin_width - len(bin_str)) + bin_str  # 实际位宽小于设定位宽则补符号位
    return '0b' + bin_str


# 有符号十进制数转十六进制（补码形式）;硬件用补码表示负数，需要把负数正确转换成硬件能理解的格式。
def signed_dec2hex(dec_num: int, hex_width=-1) -> str:
    hex_str = signed_bin2hex(signed_dec2bin(dec_num))[2:]
    if (hex_width == -1):
        pass
    elif (hex_width < len(hex_str)):
        print('位宽参数' + str(hex_width) + ' < 10进制' + str(dec_num) + '输出16进制补码' + '0x' +
              hex_str + '实际位宽' + str(len(hex_str)) + '，请修正位宽参数')
    else:
        if (hex_str[0] in ['0', '1', '2', '3', '4', '5', '6', '7']):
            hex_str = '0' * (hex_width - len(hex_str)) + hex_str
        else:
            hex_str = 'f' * (hex_width - len(hex_str)) + hex_str
    return '0x' + hex_str

# 刷新DDR内存数据，准备仿真;调用 Windows 批处理脚本，准备仿真环境。
def refresh_ddr_patch(s_Folder):
    if not os.path.exists(s_Folder):
        os.makedirs(s_Folder)
    os.system(r"chcp 65001 && cd ../../sim && refresh.bat")


# 运行硬件仿真;调用仿真脚本，执行硬件仿真。
def Run_simulation(s_Folder):
    if not os.path.exists(s_Folder + "/output.txt"):
        with open(s_Folder + "/output.txt", 'a') as file:
            file.close()
    if not os.path.exists(s_Folder + "/video.txt"):
        with open(s_Folder + "/video.txt", 'a') as file:
            file.close()
    os.system(r"chcp 65001 && cd ../../sim && sim.bat")


# 计算经过步长(stride)处理后的输出尺寸；这个函数模拟了硬件的计数逻辑。当步长stride不是整数时（比如1. 78125），需要特殊的计算方式来确定输出尺寸。
def count_equal_a_b(x, stride):
    a, b = 0, 64  # 初始化 a 和 b
    output = 0  # 计数器
    for _ in range(x + 2):
        if a == int(b // 32):  # 当 a 和 b 的整数部分相等时
            output += 1
            b += stride
        a += 1

    return output


if __name__ == "__main__":
    result = count_equal_a_b(640, 1.78125)
    print(result)
