# cas 电池链路笔记 · QUPv3 SE15 I2C + bq28z610

- 时间:2026-12-21 20:51 (Asia/Shanghai)
- 设备:小米10 Ultra (cas),SM8250(Kona)
- 配套:`docs/cas-qupv3-se13-i2c-notes.md`(触控 SE13)、`docs/cas-differences.md`(差异表)

## 硬件事实

### SE15 I2C 控制器(`qupv3_se15_i2c`)

| 项 | 值 | 来源 |
|---|---|---|
| 基址 | `0x884000`(i2c@884000) | LineageOS `kona-qupv3.dtsi` / 主线 `sm8250.dtsi` |
| 实例 | `qupv3_se15`(GIC SPI 583) | 同左 |
| 时钟 | `gcc_qupv3_wrap2_s1_clk`(wrap2 第 1 个) | `gcc-sm8250.c` |
| 时钟 enable | 绝对 `0x1052010`,bit5(`0x52010` + GCC base `0x100000`) | 同左 |
| halt 寄存器 | 绝对 `0x101e13c` | 同左 |
| RCG cmd | 绝对 `0x101e140`(mnd_width 16,parent_map_0) | 同左 |
| RCG cfg | 绝对 `0x101e144`(cfg=0 → bi_tcxo 19.2MHz) | 同左 |
| RCG status | 绝对 `0x101e15c` | 同左 |

对照 SE13(触控,wrap1_s5):enable 绝对 `0x152008` bit27、halt `0x1185fc`、RCG cmd `0x118600`。
两 SE 共用同一套 GENI 寄存器布局(见 SE13 笔记),仅地址不同。

### 电量计 bq28z610

- cas dtsi:`&qupv3_se15_i2c` 下 `bq28z610@55`,compatible `"ti,bq28z610"`,带 `qcom,2s-battery-charging`、`bq,ffc-warm-term=<528>` 等属性。
- `&pm8150b_fg` 在 cas dtsi 中 **disabled**——K30 Pro 用的 PM8150B FG-Gen4(SPMI 通道 FG_SYSTEM_BATTERY 0x240 / FG_VOLTAGE_CURRENT 0x241)在 cas 上不启用;cas 改走 SE15 I2C 读外置 TI 电量计。
- 双电芯:标称 8.96V(2s),bq28z610 报告的是**组电压**(pack voltage),非单节。
- 寄存器(依据主线 `torvalds/linux` `drivers/power/supply/bq27xxx_battery.c` `bq28z610_regs`):

| 寄存器 | 地址 | 格式 | 含义 |
|---|---|---|---|
| REG_TEMP | 0x06 | s16,0.1K | 温度 |
| REG_VOLT | 0x08 | u16,1 LSB = 1 mV | 组电压 |
| REG_FLAGS | 0x0a | u16 | 状态标志 |
| REG_AI | 0x14 | s16,1 LSB = 1 mA | 电流,**正值 = 充电** |
| REG_SOC | 0x2c | u16,0–100 | 电量百分比 |

- bq28z610 属非 `O_ZERO` 家族(bq27z561 O_BITS),电流换算 `(s16)raw * 1000` µA,符号约定:正值充电(与 lmi_buttons.c 注释「PM8150B reports negative while charging」相反——PM8150B 路径取负,SE15 路径直接用)。

## 代码落点

| 文件 | 内容 |
|---|---|
| `kernel/bsd/dev/lmi/lmi_qup_i2c.c` | 重写为多实例:`struct lmi_qup_i2c_desc`;SE13(`g_qup_i2c`)+ SE15(`g_qup_i2c_se15`)两个 desc;原 `lmi_qup_i2c_*` API 兼容,新增 `lmi_qup_i2c_se15_write/read/write_then_read/is_ready/init` |
| `kernel/bsd/dev/lmi/lmi_battery_cas.c`(新增) | `lmi_battery_cas_start()`:SE15 init → is_ready → 自检读 VOLT/SOC;`lmi_battery_cas_poll(&sample)`:读三寄存器填 `voltage_mv / current_ma / percent`,`present=true` |
| `kernel/bsd/dev/lmi/lmi_buttons.c` | `battery_start()` 与 `battery_poll()` 加 cas 分支(判据 `lmi_fts_handoff_matches()`);SMB5(SPMI `SMB5_USB_RT_STATUS` 0x10)仍负责 USB 检测,`charging = external && current_ma > 0` |
| `scripts/build_boot_img.py` | cas lmi 对象编译块:重编 `lmi_qup_i2c.o` / `lmi_fts_probe.o` / `lmi_buttons.o`,新增 `lmi_battery_cas.o` |

## 待实机验证

- [ ] bq28z610 实读:电压(约 8.9V 组压)、电流、SOC 与系统 UI 显示一致
- [ ] 充电方向:插入充电器后 `current_ma > 0`、`external=1`、`charging=1`
- [ ] SE15 时钟配置在实机生效(19.2MHz bi_tcxo 无 I2C 错误)
- [ ] 双电芯均衡/bq 配置(ffc-warm-term 等)按 dtsi 属性,驱动侧未实现部分是否影响功能

## 参考文件(spill 本地缓存)

- `cas-sm8250.dtsi`(bq28z610@55 节点,280-292 行;pm8150b_fg disabled 461 行)
- `gcc-sm8250.c`(gcc_qupv3_wrap2_s1_clk)
- `kona-qupv3.dtsi`(SE15 地址/中断)
- `bq27xxx_battery_master.c`(主线,含 bq28z610_regs)
