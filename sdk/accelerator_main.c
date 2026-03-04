/*
 * ������������������Ƴ���
 * ����:
 *   1. ͨ��XSCTԤ���� picture.bin, weight.bin, instruc.bin ��DDR
 *   2. ͨ��AXI-Lite����ָ����Ƽ�����
 *   3. �ȴ����������
 *   4. ���������ת��ΪRGB��ʽ�����浽DDR
 *   5. ͨ��XSCT������Ϊbin�ļ�
 *
 * ʹ�÷���:
 *   ��XSCT��Ԥ�ȼ�������:
 *	dow -data "C:/Users/adm/Desktop/picture.bin" 0x01800000
 *	dow -data "C:/Users/adm/Desktop/weight.bin"  0x02800000
 *	dow -data "C:/Users/adm/Desktop/instruc.bin" 0x08200000
 *
 *   After processing, run the single XSCT mrd command printed by the program
 *   to save output.bin. Then run decode_yolov8_output.py to detect and display.
 */

#include "xparameters.h"
#include "xil_io.h"
#include "xil_printf.h"
#include "xil_cache.h"
#include "sleep.h"
#include <string.h>

/*=============================================================================
 * ��ַ����
 *===========================================================================*/
/* ������AXI-Lite����ַ */
#ifndef XPAR_ACCELERATOR_CONTROL_0_BASEADDR
#define XPAR_ACCELERATOR_CONTROL_0_BASEADDR  0x43C00000
#endif
#define ACCEL_BASEADDR   XPAR_ACCELERATOR_CONTROL_0_BASEADDR

/* VDMA����ַ - ���Ƴ�VDMA���� */
/* #define VDMA_BASEADDR   0x43000000 */

/* DDR�ڴ沼�� (ƥ�����Ӳ�����ú�instruc.bin) */
#define DDR_PICTURE_ADDR    0x01800000  /* ����ͼ�� (DDR_PICTURE_ADDR) */
#define DDR_WEIGHT_ADDR     0x02800000  /* Ȩ������ (DDR_WEIGHT_ADDR) */
#define DDR_RESULT_ADDR     0x06800000  /* Feature space (FeatureSpaceAddr) */
#define DDR_INSTRUC_ADDR    0x08200000  /* instruc.bin (moved past feature space end 0x08166000) */

/* instruc.bin max scan size - YOLOv8 has ~77 layers, much larger than mymodel */
#define INSTRUC_FILE_SIZE   65536

/* YOLOv8 feature space: 26008 KB (0x06800000 ~ 0x08166000) */
#define FEATURE_SPACE_SIZE  0x01966000

/* Packed output buffer: placed after instruc.bin region */
#define DDR_OUTPUT_ADDR     0x08300000

/*=============================================================================
 * YOLOv8 detection output layer table
 * Addresses from Build() -> PrintModelMemoryUsing()
 *
 * Data layout in output.bin:
 *   [Header: 256 bytes]
 *     u32 magic        = 0x594F4C50 ("YOLO")
 *     u32 num_layers   = 9
 *     struct { u32 layer_id, out_channels, out_w, out_h, data_size, offset; } x9
 *   [Layer data: concatenated raw int16]
 *===========================================================================*/
typedef struct {
    u32 addr;         /* DDR return_addr */
    u32 size_bytes;   /* raw data size */
    u32 layer_id;     /* layer ID from Build() */
    u32 out_channels; /* output channel count */
    u32 out_w;        /* output width */
    u32 out_h;        /* output height */
} YoloOutputLayer;

#define NUM_DETECT_OUTPUTS  9

static const YoloOutputLayer yolo_outputs[NUM_DETECT_OUTPUTS] = {
    /* Box regression cv2 final outputs (out_channel = reg_max*4 = 64) */
    {0x07d00000, 608u*1024, 58, 64, 80, 60},   /* Cv2_0_conv3: scale0 */
    {0x07de8000, 160u*1024, 61, 64, 40, 30},   /* Cv2_1_conv3: scale1 */
    {0x07e30000,  64u*1024, 64, 64, 20, 15},   /* Cv2_2_conv3: scale2 */
    /* Classification cv3 final outputs (out_channel = class_num = 80) */
    {0x07fbc000, 760u*1024, 67, 80, 80, 60},   /* Cv3_0_conv3: scale0 */
    {0x080de000, 200u*1024, 70, 80, 40, 30},   /* Cv3_1_conv3: scale1 */
    {0x08138000,  80u*1024, 73, 80, 20, 15},   /* Cv3_2_conv3: scale2 */
    /* Channel sum (confidence pre-filter, out_channel = 1) */
    {0x0814c000,  76u*1024, 74,  1, 80, 60},   /* ChannelSum1 */
    {0x0815f000,  20u*1024, 75,  1, 40, 30},   /* ChannelSum2 */
    {0x08164000,   8u*1024, 76,  1, 20, 15},   /* ChannelSum3 */
};

/*=============================================================================
 * �������Ĵ���ƫ�� (�ֽڵ�ַ = �Ĵ����� * 4)
 *===========================================================================*/
#define REG_ORDER                   (0  * 4)  /* �������� */
#define REG_FEATURE_INPUT_ADDR      (1  * 4)  /* ����������ַ */
#define REG_FEATURE_INPUT_PATCH     (2  * 4)  /* ����patch�� */
#define REG_FEATURE_OUTPUT_PATCH    (3  * 4)  /* ���patch�� */
#define REG_FEATURE_DOUBLE_PATCH    (4  * 4)  /* ˫patchģʽ */
#define REG_FEATURE_PATCH_NUM       (5  * 4)  /* patch���� */
#define REG_ROW_SIZE                (6  * 4)  /* �д�С */
#define REG_COL_SIZE                (7  * 4)  /* �д�С */
#define REG_WEIGHT_QUANT            (8  * 4)  /* Ȩ������ */
#define REG_FEA_IN_QUANT            (9  * 4)  /* �������� */
#define REG_FEA_OUT_QUANT           (10 * 4)  /* ������� */
#define REG_MASK_STRIDE             (11 * 4)  /* mask stride */
#define REG_RETURN_ADDR             (12 * 4)  /* �����ַ */
#define REG_RETURN_PATCH_NUM        (13 * 4)  /* ����patch�� */
#define REG_PADDING_SIZE            (14 * 4)  /* padding��С */
#define REG_WEIGHT_DATA_LEN         (15 * 4)  /* Ȩ�����ݳ��� */
#define REG_ACTIVATE                (16 * 4)  /* ����� */
#define REG_ID                      (17 * 4)  /* ��ID */
#define REG_PUSH_ORDER              (18 * 4)  /* ����ָ�� */
#define REG_TASK_START              (20 * 4)  /* �������� */
#define REG_REFRESH_ORDER_RAM       (21 * 4)  /* ˢ��ָ��RAM */
#define REG_FINISH_LAYER            (22 * 4)  /* ��ɲ���(ֻ��) */
#define REG_PUSH_LAYER              (23 * 4)  /* ���Ͳ���(ֻ��) */
#define REG_VALID_LAYER             (24 * 4)  /* ��Ч����(ֻ��) */
#define REG_ACCEL_RESTART           (25 * 4)  /* ���������� */
#define REG_NEGEDGE_THRESHOLD       (26 * 4)  /* ��������ֵ */
#define REG_TASK_FREE               (27 * 4)  /* �������(ֻ��) */
#define REG_OUTPUT_TO_VIDEO         (28 * 4)  /* �������Ƶ */

/* VDMA�Ĵ���ƫ�� - ���Ƴ�VDMA���� */

/*=============================================================================
 * �Ĵ�����д��
 *===========================================================================*/
#define ACCEL_WRITE(off, val)   Xil_Out32(ACCEL_BASEADDR + (off), (val))
#define ACCEL_READ(off)         Xil_In32(ACCEL_BASEADDR + (off))

/*=============================================================================
 * ȫ�ֱ���
 *===========================================================================*/
static u32 instruc_count = 0;

/*=============================================================================
 * ����ָ�������
 * instruc.bin��ʽ: [1�ֽڼĴ�����][4�ֽ�����] �ظ�
 *===========================================================================*/
int SendInstructions(u32 instrucAddr, u32 instrucSize)
{
    u8 *ptr = (u8 *)instrucAddr;
    u32 offset = 0;
    u32 count = 0;

    xil_printf("\r\nSending instructions to accelerator...\r\n");

    while (offset < instrucSize) {
        u8 regAddr = ptr[offset];
        u32 data = *(u32 *)(ptr + offset + 1);

        /* �������: regAddr=0xFF, data=0xFF */
        if (regAddr == 0xFF && data == 0x000000FF) {
            xil_printf("  End marker found at instruction %d\r\n", count);
            break;
        }

        /* д��Ĵ��� (�Ĵ�����ת�ֽ�ƫ��) */
        u32 byteOffset = regAddr * 4;
        ACCEL_WRITE(byteOffset, data);

        count++;
        offset += 5;  /* ÿ��ָ��5�ֽ� */

        /* �������ǰ10����ÿ100�� */
        if (count <= 10 || count % 100 == 0) {
            xil_printf("  [%d] reg[%d] = 0x%08X\r\n", count, regAddr, data);
        }
    }

    instruc_count = count;
    xil_printf("Total %d instructions sent\r\n", count);
    return 0;
}

/*=============================================================================
 * �ȴ����������
 *===========================================================================*/
int WaitAcceleratorDone(int timeout_sec)
{
    xil_printf("\r\nWaiting for accelerator...\r\n");

    for (int i = 0; i < timeout_sec; i++) {
        u32 taskFree = ACCEL_READ(REG_TASK_FREE);
        u32 finishLayer = ACCEL_READ(REG_FINISH_LAYER);
        u32 pushLayer = ACCEL_READ(REG_PUSH_LAYER);

        xil_printf("  [%d sec] taskFree=%d, finish=%d, push=%d\r\n",
                   i, taskFree, finishLayer, pushLayer);

        if (taskFree == 1) {
            xil_printf("Accelerator finished!\r\n");
            return 0;
        }

        sleep(1);
    }

    xil_printf("ERROR: Accelerator timeout!\r\n");
    return -1;
}

/*=============================================================================
 * Pack all detection output layers into DDR_OUTPUT_ADDR as a single blob.
 * Format:
 *   [0x00] u32 magic       = 0x594F4C4F
 *   [0x04] u32 num_layers  = 9
 *   [0x08] per-layer descriptors (6 x u32 each = 24 bytes):
 *          { layer_id, out_channels, out_w, out_h, data_size, data_offset }
 *   [0x100] layer data begins (256-byte aligned header)
 *===========================================================================*/
#define OUTPUT_HEADER_SIZE  256   /* header area in bytes */
#define OUTPUT_MAGIC        0x594F4C4F

u32 PackDetectionOutputs(void)
{
    int i;
    u32 *hdr = (u32 *)DDR_OUTPUT_ADDR;
    u8  *dst = (u8 *)DDR_OUTPUT_ADDR;
    u32 data_offset = OUTPUT_HEADER_SIZE; /* first layer starts after header */

    /* Clear header area */
    for (i = 0; i < (int)(OUTPUT_HEADER_SIZE / 4); i++)
        hdr[i] = 0;

    /* Write magic and count */
    hdr[0] = OUTPUT_MAGIC;
    hdr[1] = NUM_DETECT_OUTPUTS;

    /* Write per-layer descriptors and copy data */
    for (i = 0; i < NUM_DETECT_OUTPUTS; i++) {
        u32 *desc = &hdr[2 + i * 6];  /* 6 u32 per layer */
        desc[0] = yolo_outputs[i].layer_id;
        desc[1] = yolo_outputs[i].out_channels;
        desc[2] = yolo_outputs[i].out_w;
        desc[3] = yolo_outputs[i].out_h;
        desc[4] = yolo_outputs[i].size_bytes;
        desc[5] = data_offset;

        /* Copy layer data from feature space to packed buffer */
        memcpy(dst + data_offset, (void *)yolo_outputs[i].addr,
               yolo_outputs[i].size_bytes);

        data_offset += yolo_outputs[i].size_bytes;
    }

    return data_offset;  /* total packed size */
}

void PrintSaveInstructions(u32 totalSize)
{
    xil_printf("\r\n");
    xil_printf("================================================\r\n");
    xil_printf("   YOLOv8 Processing Complete!\r\n");
    xil_printf("================================================\r\n");
    xil_printf("\r\nPacked %d detection layers into output.bin\r\n",
               NUM_DETECT_OUTPUTS);
    xil_printf("Total size: %d bytes (%d KB)\r\n", totalSize, totalSize / 1024);
    xil_printf("\r\nSave output - run ONE command in XSCT:\r\n\r\n");
    xil_printf("  mrd -bin -file \"C:/Users/adm/Desktop/output.bin\" 0x%08X %d\r\n",
               DDR_OUTPUT_ADDR, (totalSize + 3) / 4);
    xil_printf("\r\nThen run: python decode_yolov8_output.py\r\n");
    xil_printf("================================================\r\n\r\n");
}

/*=============================================================================
 * ��ӡ������״̬
 *===========================================================================*/
void PrintAccelStatus(void)
{
    xil_printf("\r\n=== Accelerator Status ===\r\n");
    xil_printf("FINISH_LAYER: %d\r\n", ACCEL_READ(REG_FINISH_LAYER));
    xil_printf("PUSH_LAYER:   %d\r\n", ACCEL_READ(REG_PUSH_LAYER));
    xil_printf("VALID_LAYER:  %d\r\n", ACCEL_READ(REG_VALID_LAYER));
    xil_printf("TASK_FREE:    %d\r\n", ACCEL_READ(REG_TASK_FREE));
}

/*=============================================================================
 * ������
 *===========================================================================*/
int main(void)
{
    xil_printf("\r\n");
    xil_printf("================================================\r\n");
    xil_printf("   Neural Network Accelerator Control\r\n");
    xil_printf("================================================\r\n\r\n");

    /*-----------------------------------------------------------------------
     * Step 1: ��ʾ�û���������
     *---------------------------------------------------------------------*/
    xil_printf("=== Step 1: Check Data Loading ===\r\n");
    xil_printf("Load data via XSCT:\r\n");
    xil_printf("  picture.bin -> 0x%08X\r\n", DDR_PICTURE_ADDR);
    xil_printf("  weight.bin  -> 0x%08X\r\n", DDR_WEIGHT_ADDR);
    xil_printf("  instruc.bin -> 0x%08X\r\n", DDR_INSTRUC_ADDR);

    /* ���instruc.bin�Ƿ��Ѽ��� */
    u8 *instrucPtr = (u8 *)DDR_INSTRUC_ADDR;
    if (instrucPtr[0] == 0xFF && instrucPtr[1] == 0xFF) {
        xil_printf("\r\nERROR: instruc.bin not loaded!\r\n");
        xil_printf("Please load data first using XSCT commands shown above.\r\n");
        return -1;
    }
    xil_printf("Data loaded.\r\n");

    /*-----------------------------------------------------------------------
     * Step 2: ����������
     *---------------------------------------------------------------------*/
    xil_printf("\r\n=== Step 2: Reset Accelerator ===\r\n");
    ACCEL_WRITE(REG_ACCEL_RESTART, 1);
    usleep(1000);
    PrintAccelStatus();

    /*-----------------------------------------------------------------------
     * Step 3: ����ָ�������
     *---------------------------------------------------------------------*/
    xil_printf("\r\n=== Step 3: Send Instructions ===\r\n");
    SendInstructions(DDR_INSTRUC_ADDR, INSTRUC_FILE_SIZE);

    /*-----------------------------------------------------------------------
     * Step 3.5: Snapshot detection addrs BEFORE accelerator run (debug)
     *---------------------------------------------------------------------*/
    xil_printf("\r\n=== Step 3.5: Pre-run DDR snapshot ===\r\n");
    Xil_DCacheInvalidateRange(DDR_RESULT_ADDR, FEATURE_SPACE_SIZE);
    {
        int k;
        for (k = 0; k < NUM_DETECT_OUTPUTS; k++) {
            volatile u32 *p = (volatile u32 *)yolo_outputs[k].addr;
            xil_printf("  Layer %d (id=%d, 0x%08X): [0]=0x%08X [1]=0x%08X [2]=0x%08X [3]=0x%08X\r\n",
                       k, yolo_outputs[k].layer_id, yolo_outputs[k].addr,
                       p[0], p[1], p[2], p[3]);
        }
    }

    /*-----------------------------------------------------------------------
     * Step 4: Start Task (task_start=1)
     *---------------------------------------------------------------------*/
    xil_printf("\r\n=== Step 4: Start Task ===\r\n");
    ACCEL_WRITE(REG_TASK_START, 1);
    xil_printf("TASK_START triggered\r\n");

    /*-----------------------------------------------------------------------
     * Step 5: Wait for Completion
     *---------------------------------------------------------------------*/
    xil_printf("\r\n=== Step 5: Wait for Completion ===\r\n");
    PrintAccelStatus();

    if (WaitAcceleratorDone(60) != 0) {
        xil_printf("ERROR: Accelerator timeout!\r\n");
        return -1;
    }

    /*-----------------------------------------------------------------------
     * Step 5.5: Post-run DDR snapshot (debug) - compare with pre-run
     *---------------------------------------------------------------------*/
    xil_printf("\r\n=== Step 5.5: Post-run DDR snapshot ===\r\n");
    Xil_DCacheInvalidateRange(DDR_RESULT_ADDR, FEATURE_SPACE_SIZE);
    {
        int k;
        for (k = 0; k < NUM_DETECT_OUTPUTS; k++) {
            volatile u32 *p = (volatile u32 *)yolo_outputs[k].addr;
            xil_printf("  Layer %d (id=%d, 1x%08X): [0]=0x%08X [1]=0x%08X [2]=0x%08X [3]=0x%08X\r\n",
                       k, yolo_outputs[k].layer_id, yolo_outputs[k].addr,
                       p[0], p[1], p[2], p[3]);
        }
    }

    /*-----------------------------------------------------------------------
     * Step 5.6: cv3 intermediate layer snapshot (debug cv3=0 issue)
     * cv3 shares same input (FIBA) as cv2 but outputs all zeros.
     * Check intermediate conv layers to find where zeros start.
     *---------------------------------------------------------------------*/
    xil_printf("\r\n=== Step 5.6: cv3 intermediate layers ===\r\n");
    {
        /* cv3 scale0: conv1->conv2->conv3(=layer67) */
        /* L65 cv3_0_conv1: RETAD=0x07e40000, shares input 0x078b0000 with cv2_0_conv1(L56) */
        /* L66 cv3_0_conv2: RETAD=0x07efe000 */
        /* L67 cv3_0_conv3: RETAD=0x07fbc000 (FINAL - already checked, all zeros) */
        volatile u32 *p65 = (volatile u32 *)0x07e40000;
        volatile u32 *p66 = (volatile u32 *)0x07efe000;
        xil_printf("  L65 cv3_0_conv1 (0x07e40000): [0]=0x%08X [1]=0x%08X [2]=0x%08X [3]=0x%08X\r\n",
                   p65[0], p65[1], p65[2], p65[3]);
        xil_printf("  L66 cv3_0_conv2 (0x07efe000): [0]=0x%08X [1]=0x%08X [2]=0x%08X [3]=0x%08X\r\n",
                   p66[0], p66[1], p66[2], p66[3]);

        /* cv3 scale1: conv1->conv2->conv3(=layer70) */
        /* L68 cv3_1_conv1: RETAD=0x0807a000 */
        /* L69 cv3_1_conv2: RETAD=0x080ac000 */
        volatile u32 *p68 = (volatile u32 *)0x0807a000;
        volatile u32 *p69 = (volatile u32 *)0x080ac000;
        xil_printf("  L68 cv3_1_conv1 (0x0807a000): [0]=0x%08X [1]=0x%08X [2]=0x%08X [3]=0x%08X\r\n",
                   p68[0], p68[1], p68[2], p68[3]);
        xil_printf("  L69 cv3_1_conv2 (0x080ac000): [0]=0x%08X [1]=0x%08X [2]=0x%08X [3]=0x%08X\r\n",
                   p69[0], p69[1], p69[2], p69[3]);

        /* cv3 scale2: conv1->conv2->conv3(=layer73) */
        /* L71 cv3_2_conv1: RETAD=0x08110000 */
        /* L72 cv3_2_conv2: RETAD=0x08124000 */
        volatile u32 *p71 = (volatile u32 *)0x08110000;
        volatile u32 *p72 = (volatile u32 *)0x08124000;
        xil_printf("  L71 cv3_2_conv1 (0x08110000): [0]=0x%08X [1]=0x%08X [2]=0x%08X [3]=0x%08X\r\n",
                   p71[0], p71[1], p71[2], p71[3]);
        xil_printf("  L72 cv3_2_conv2 (0x08124000): [0]=0x%08X [1]=0x%08X [2]=0x%08X [3]=0x%08X\r\n",
                   p72[0], p72[1], p72[2], p72[3]);

        /* Also check cv2_0_conv1 (L56) to confirm cv2 intermediates are valid */
        volatile u32 *p56 = (volatile u32 *)0x07bd0000;
        xil_printf("  L56 cv2_0_conv1 (0x07bd0000): [0]=0x%08X [1]=0x%08X [2]=0x%08X [3]=0x%08X\r\n",
                   p56[0], p56[1], p56[2], p56[3]);
    }

    /*-----------------------------------------------------------------------
     * Step 6: Invalidate cache & pack detection outputs
     *---------------------------------------------------------------------*/
    xil_printf("\r\n=== Step 6: Pack Detection Outputs ===\r\n");
    Xil_DCacheInvalidateRange(DDR_RESULT_ADDR, FEATURE_SPACE_SIZE);
    xil_printf("Cache invalidated for feature space\r\n");

    u32 totalOutputSize = PackDetectionOutputs();
    Xil_DCacheFlush();
    xil_printf("Packed %d layers, total %d bytes\r\n",
               NUM_DETECT_OUTPUTS, totalOutputSize);

    /*-----------------------------------------------------------------------
     * Step 7: Print single XSCT save command
     *---------------------------------------------------------------------*/
    PrintSaveInstructions(totalOutputSize);

    xil_printf("Program finished.\r\n");

    return 0;
}
