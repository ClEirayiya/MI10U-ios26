# Xiaomi 10 Ultra (cas) — QUPv3 SE13 I2C 触控总线调研笔记

> 2026-12-21 调研。目标:XNU 下写 QUPv3 GENI I2C 控制器驱动,驱动 SE13 上的 ST FTS 触控。
>
> **状态更新(2026-12-22):SE13 GENI 驱动方案已被放弃**,最终采用 ios16.5 真机验证的 **GPIO bit-bang I2C** 方案(见 `lmi_fts_probe.c` 头注释与第 1 节末尾的巧合:SE13 物理引脚 = GPIO36/37,正是 bit-bang 用的同一对线,两种传输都能触达同一芯片)。本文保留作硬件调研参考;QUPv3 驱动代码仍用于电池 SE15 实例。

## 1. 触控硬件结论(核心)

- cas(小米10 Ultra,SM8250)触控 IC = **ST FTS**,compatible `"st,fts"`,I2C 地址 **0x49**,挂在 **qupv3_se13_i2c**。
  - 节点(LineageOS kona.dtsi):`st,fts @0x49`,reset-gpio = `<&tlmm 38 0>`,interrupt-parent tlmm,interrupts = `<39 0x2008>`(IRQF_ONESHOT|IRQF_TRIGGER_LOW),1080x2340,支持 fod、动态扫描频率。
- **SE13 I2C 物理引脚 = GPIO 36 (SDA) / GPIO 37 (SCL),function qup13**(kona-pinctrl.dtsi: `qupv3_se13_i2c_active` mux pins "gpio36","gpio37", drive-strength 2, bias-disable)。
- **关键巧合:这与 K30 Pro (lmi) 现有 bitbang 引脚完全一致** —— lmi_touch_probe.c 中 `LMI_GPIO_SDA 36` / `LMI_GPIO_SCL 37`(TLMM SOUTH 0x0f500000 + gpio*0x1000)。所以 cas 触控物理上就是同一对线,只是协议不同(FT3518 0x38 → ST FTS 0x49)。QUP 控制器驱动与 bitbang 二选一,均可触达同一芯片。

## 2. SE13 控制器硬件参数

- SE 基址:`i2c13: i2c@a94000`,reg `<0x0 0xa94000 0x0 0x4000>`(主线 sm8250.dtsi;LineageOS 名 qupv3_se13_i2c 同址)。
- 中断:GIC_SPI **358**(主线 i2c13;Level-triggered)。
- Wrapper:`qupv3_id_1`(mainline)/`qupv3_1_geni_se@ac0000`(LineageOS),reg `<0xac0000 0x2000>`,iommus apps_smmu 0x43,bus-mas MSM_BUS_MASTER_QUP_1。
- 时钟:mainline `clocks = <&gcc GCC_QUPV3_WRAP1_S5_CLK>, <&gcc GCC_QUPV3_WRAP_1_M_AHB_CLK>, <&gcc GCC_QUPV3_WRAP_1_S_AHB_CLK>`(对应 LineageOS se-clk = GCC_QUPV3_WRAP1_S5_CLK)。
- pinctrl:qup13 function,GPIO36/37。

## 3. GCC 时钟寄存器(SM8250, gcc base = 0x100000, span 0x1f0000)

来自主线 gcc-sm8250.c(v6.1,jsdelivr 已下载到本地):
- `gcc_qupv3_wrap1_s5_clk`(branch):
  - `halt_reg = 0x185fc`(相对 GCC base → 绝对 0x1185fc),halt_check = BRANCH_HALT_VOTED
  - `enable_reg = 0x52008`,`enable_mask = BIT(27)`(绝对 0x152008,位 27)
  - parent = gcc_qupv3_wrap1_s5_clk_src(RCG2)
- `gcc_qupv3_wrap1_s5_clk_src`(RCG):`cmd_rcgr = 0x18600`(绝对 0x118600),mnd_width=16,hid_width=5,parent_map_0,freq_tbl = wrap0_s2 表(100/200/400/750MHz? 具体见 gcc-sm8250.c:400)。
- 若需使能 wrapper AHB:主线 clk `gcc_qupv3_wrap_1_m_ahb_clk` / `gcc_qupv3_wrap_1_s_ahb_clk` 的 enable_reg 在 gcc-sm8250.c 中可查(未提取,驱动可先用只读 halt 检查)。

## 4. GENI 寄存器(SE 基址偏移)

主线 include/linux/soc/qcom/geni-se.h(v6.1,已下载本地)+ LA.UM include/linux/qcom-geni-se.h(已下载本地):

```
GENI_GENERAL_CFG          0x10   GENI_FORCE_DEFAULT_REG  0x20
GENI_OUTPUT_CTRL          0x24   SE_GENI_STATUS          0x40
GENI_SER_M_CLK_CFG        0x48   GENI_SER_S_CLK_CFG      0x4c
GENI_CLK_CTRL_RO          0x60   GENI_IF_DISABLE_RO      0x64
GENI_FW_REVISION_RO       0x68   GENI_CGC_CTRL           0x28(LA.UM;主线 0x60 附近?主线 geni-se.h 无 CGC,用 0x28)
SE_GENI_CLK_SEL           0x7c   SE_GENI_CFG_SEQ_START   0x84
SE_GENI_DMA_MODE_EN       0x258
SE_GENI_TX_PACKING_CFG0   0x260  SE_GENI_TX_PACKING_CFG1 0x264 (LA.UM)
SE_GENI_RX_PACKING_CFG0   0x284  SE_GENI_RX_PACKING_CFG1 0x288 (LA.UM)
SE_I2C_TX_TRANS_LEN       0x26c  SE_I2C_RX_TRANS_LEN     0x270
SE_I2C_SCL_COUNTERS       0x278
SE_GENI_M_CMD0            0x600  SE_GENI_M_CMD_CTRL_REG 0x604
SE_GENI_M_IRQ_STATUS      0x610  SE_GENI_M_IRQ_EN       0x614
SE_GENI_M_IRQ_CLEAR       0x618  SE_GENI_M_IRQ_EN_SET   0x61c
SE_GENI_S_CMD0            0x630  SE_GENI_S_CMD_CTRL_REG 0x634
SE_GENI_S_IRQ_STATUS      0x640  SE_GENI_S_IRQ_EN       0x644
SE_GENI_TX_FIFOn          0x700  SE_GENI_RX_FIFOn       0x780
SE_GENI_TX_FIFO_STATUS    0x800  SE_GENI_RX_FIFO_STATUS 0x804
SE_GENI_TX_WATERMARK_REG  0x80c  SE_GENI_RX_WATERMARK_REG 0x810
SE_GENI_RX_RFR_WATERMARK_REG 0x814
SE_GENI_IOS               0x908
SE_IRQ_EN                 0xe1c  SE_HW_PARAM_0          0xe24
SE_HW_PARAM_1             0xe28  SE_DMA_GENERAL_CFG     0xe30
SE_DMA_TX_IRQ_STAT 0xc40  SE_DMA_RX_IRQ_STAT 0xd40  SE_DMA_TX_FSM_RST 0xc58  SE_DMA_RX_FSM_RST 0xd58
```

关键字段:
- FW 协议:`GENI_FW_REVISION_RO & FW_REV_PROTOCOL_MSK(GENMASK(15,8)) >> 8` == GENI_SE_I2C(3)。
- IRQ bits(M_IRQ_STATUS/EN 共用):M_CMD_DONE_EN=1, M_CMD_OVERRUN_EN=2, M_ILLEGAL_CMD_EN=4, M_CMD_FAILURE_EN=8, M_CMD_CANCEL_EN=16, M_CMD_ABORT_EN=32, M_GP_IRQ_0..5=512..16384, M_TX_FIFO_WATERMARK_EN=1<<30, M_RX_FIFO_WATERMARK_EN=1<<26, M_RX_FIFO_LAST_EN=1<<27。
- GENI_DMA_MODE_EN=1(SE_GENI_DMA_MODE_EN 位0,清 0 = FIFO 模式)。
- M_CMD0:M_OPCODE_MSK=GENMASK(31,27)<<27;params SLV_ADDR_MSK=GENMASK(15,9)<<9, STOP_STRETCH=BIT(2)。
- I2C opcode:I2C_WRITE=0x1, I2C_READ=0x2, I2C_WRITE_READ=0x3, I2C_ADDR_ONLY=0x4, I2C_BUS_CLEAR=0x6, I2C_STOP_ON_BUS=0x7。
- SER_M_CLK_CFG:SER_CLK_EN=BIT(0), CLK_DIV 位 15:4。
- 打包(LA.UM se_config_packing 逻辑在 qcom-geni-se.h:901-…):bpw=8,pack_words=4,msb_to_lsb=true → cfg 向量:idx_start=7, idx_delta=-8; 4 个 10bit vector 打包进 CFG0/CFG1。

## 5. I2C 时钟配置(19.2 MHz 源)

geni_i2c_clk_map(主线 i2c-qcom-geni.c):
```
100 kHz: clk_div=7, t_high=10, t_low=11, t_cycle=26
400 kHz: clk_div=2, t_high=5,  t_low=12, t_cycle=24
1 MHz:   clk_div=1, t_high=3,  t_low=9,  t_cycle=18
```
配置:SE_GENI_CLK_SEL=0; GENI_SER_M_CLK_CFG=(clk_div<<4)|SER_CLK_EN; SE_I2C_SCL_COUNTERS=(t_high<<20)|(t_low<<10)|t_cycle。

## 6. FIFO 模式传输流程(轮询版,XNU 用)

1. 检查/使能时钟(见 §3),halt 检查 0x1185fc(bit0=0 表示运行)。
2. geni_se_irq_clear:SE_GSI_EVENT_EN=0;M/S IRQ_CLEAR=0xffffffff;DMA TX/RX IRQ_CLR=0xffffffff;SE_IRQ_EN=0。
3. io_init:GENI_CGC_CTRL |= DEFAULT_CGC_EN;SE_DMA_GENERAL_CFG |= (DMA_AHB_SLV_CFG_ON|DMA_TX_CLK_CGC_ON|DMA_RX_CLK_CGC_ON)。(LA.UM:0x28 位域)
4. io_set_mode:SE_IRQ_EN |= M/S IRQ_EN | DMA TX/RX IRQ_EN。
5. FIFO 模式:SE_GENI_DMA_MODE_EN &= ~1; M_IRQ_EN |= M_CMD_DONE_EN|M_TX_FIFO_WATERMARK_EN|M_RX_FIFO_WATERMARK_EN|M_RX_FIFO_LAST_EN; S_IRQ_EN |= S_CMD_DONE_EN。
6. 配置 SCL(§5)。
7. 打包:TX_PACKING_CFG0/1、RX_PACKING_CFG0/1(bpw=8, pack_words=4, msb_to_lsb)。
8. TX:写 SE_I2C_TX_TRANS_LEN=len;写 M_CMD0=(I2C_WRITE<<27)|(addr<<9)|(stop?0:STOP_STRETCH);填充 TX FIFO(每 32bit 4 字节,不足补 0);轮询 M_IRQ_STATUS 的 M_TX_FIFO_WATERMARK(继续填)/M_CMD_DONE;清 IRQ。
9. RX:写 SE_I2C_RX_TRANS_LEN=len;写 M_CMD0=(I2C_READ<<27)|(addr<<9)|...;轮询 M_RX_FIFO_WATERMARK/M_RX_FIFO_LAST(读 RX FIFO 32bit,按 RX_LAST_BYTE_VALID 取字节)/M_CMD_DONE;清 IRQ。
10. 错误位:M_GP_IRQ_1=NACK(地址无 ACK)、M_GP_IRQ_3=BUS_PROTO、M_GP_IRQ_4=ARB_LOST、M_CMD_OVERRUN、M_ILLEGAL_CMD。超时 → M_CMD_CTRL_REG 写 M_GENI_CMD_ABORT(2)。

## 7. ST FTS 协议(待移植,下一步)

- LineageOS 内核 touchscreen 目录有 `st/` 子目录(compatible "st,fts" 对应驱动,文件大,未下载)。
- 地址 0x49(7bit)。需要:fw 版本读取、事件报告格式、IRQ 驱动读取(IRQ GPIO 39)、复位 GPIO 38、ldo1 供电(现有 touch_supply_vote 可复用,RPMh ldoc1)。
- K30 Pro 对照:lmi_touch_probe.c 现用 FT3518(0x38,chipid 0x5452,6 字节触点格式),annibale_touch_post 接口。

## 8. 参考文件(本地下载)

- `C:\Users\User\AppData\Local\Temp\dsh-spill-Oi3oD9\session-b2cc5e664183\`
  - `gcc-sm8250.c`(96KB,主线 v6.1,jsdelivr)
  - `qcom-geni-se.c`(27KB,主线 v6.1,jsdelivr)
  - `qcom-geni-se.h`(30KB,LineageOS LA.UM include/linux/)
  - `8c365d42c69c-web_fetch.txt` = kona-pinctrl.dtsi(SE13 引脚 gpio36/37)
  - `cda6673b8b6d-web_fetch.txt` = sm8250.dtsi(i2c13@a94000, gcc@100000 reg 0x1f0000)
  - `2055daceefaf-web_fetch.txt` = kona.dtsi(st,fts@0x49 节点)
  - `21e65fb3a39c-web_fetch.txt` = Xiaomi_Kernel_OpenSource b286e90 树列表
  - `ce672c68572d-web_fetch.txt` = LineageOS touchscreen 目录列表(st/ 子目录)
- 主线 i2c-qcom-geni.c v6.1:内容已在本轮对话(web_fetch),FIFO xfer 代码在文中。
- 仓库:LineageOS android_kernel_xiaomi_sm8250 lineage-18.1;主线 torvalds/linux v6.1。

## 9. 下一步

1. 写 `kernel/bsd/dev/lmi/lmi_qup_i2c.c`(QUPv3 GENI I2C 控制器,FIFO 轮询,SE13 实例:base 0xA94000, IRQ 358, 引脚 36/37 需从 bitbang 模式切回 qup13 function——注意 TLMM function 字段,Tlmm south 0x0f500000)。
2. 写 ST FTS 协议层(移植 LineageOS `drivers/input/touchscreen/st/`)。
3. 集成:复用 lmi 框架(annibale_tl / annibale_touch_post / kernel_thread_start / ml_io_map / RPMh ldoc1 vote)。
