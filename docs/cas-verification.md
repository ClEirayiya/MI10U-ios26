# cas 实机验证手册 · 小米10 Ultra (cas)

- 时间:2026-12-21 20:57 (Asia/Shanghai)
- 前提:工作区 `E:\ios26-小米` 全部代码级适配已完成;本文档是主人拿到设备/环境后的操作清单。
- 配套:差异表 `cas-differences.md`、SE13 触控笔记、SE15 电池笔记。

## 0. 构建与刷机

1. 在 macOS 上按 `docs/BUILD.md` 合入 XNU 树 + 补丁,运行 `scripts/build_boot_img.py` → 输出 `boot-cas-ios26-gpu-670-async-pac-jit.img`。
2. fastboot 刷 boot 分区(与 K30 Pro 流程相同)。
3. 首次验证建议带诊断 boot args(见下)。

## 1. 补丁复核(无需设备)

```bash
cd <XNU 源码树>
git apply --check patches/kernel/k30pro-ios26-core-fixes.patch   # 期望:无输出,exit 0
```
- 确认 `kernel/bsd/dev/lmi/` 已整体复制进 XNU 树(`lmi_battery_cas.c` 必须在)。
- 确认 `scripts/build_boot_img.py` 的 cas lmi 对象编译块已生效(构建日志出现 `cas lmi touch/battery objects`)。

## 2. 诊断模式(loader_stub_slot[2] checkpoint)

| 值 | 触发 | 行为 |
|---|---|---|
| 59 | buttons | 按键只统计不发布,`loader_checkpoint(59)` |
| 60 | touch (FT3518, K30 Pro) | 触控只统计 |
| 61 | **cas FTS** | `lmi_fts_probe`(16.5 bit-bang 版)只统计不 post,~1.44s 后 `loader_checkpoint(61)`;日志 `LMI FTS: poll=.. events=.. errors=.. irq=..` + 前 40 条 `LMI FTS touch:` |
| 62 | system boot | `lmi_gpu_probe / lmi_buttons_init / lmi_touch_probe_init / lmi_fts_probe_init` 全部执行 |

## 3. 触控链路(GPIO bit-bang + ST FTS,16.5 真机验证方案)

- 传输:TLMM south 0x0f500000,SDA=36/SCL=37/RESET=38/IRQ=39/POWER=69,GPIO bit-bang I2C(0x49)。
- 供电链(dtsi 已确认,与代码一致;cas 无 boost 轨,故不调 umi_touch_boost):
  - AVDD:touch_vddio_vreg(regulator-fixed,`gpio=<&tlmm 69 0>`,enable-active-high)→ lmi_fts_probe.c 的 GPIO 69 拉高 ✓
  - VDD:pm8150a_l1(RPMh resource "ldoc1",1.8V,`kona-regulators.dtsi` rpmh-regulator-ldoc1)→ lmi_fts_probe.c 的 ldoc1 1.8V vote ✓
- boot arg:`lmi_touch=1`(入口);可选 `umifts_scan`(默认 1)、`touch_poll_us`(默认 2000,范围 250..50000)。
- 开机日志关键字(正常启动):
  - `LMI FTS: ldoc1 vote confirmed=1` —— RPMh ldoc1 1.8V 投电成功
  - `LMI FTS: controller ready=1` —— FTS 上电后 controller-ready 事件(0x03)
  - `LMI FTS: chip id ack=1 id=0x3639` —— 0x49 上 FTS 芯片应答(ST FTS521/FTS3639)
  - `LMI FTS: poll=.. events=.. errors=.. irq=..` —— 每秒统计,errors 应稳定为 0
  - `LMI FTS touch: type=0 finger=0 x=.. y=..` —— 触摸事件(DOWN=0/MOVE=1/UP=2,x/y 归一化 0..65535)
- 失败排查:`LMI FTS: cannot map TLMM` / `RPMh ldoc1 resource unavailable` / `active TCS busy` / `ldoc1 vote timed out`;`chip id ack=0` → bit-bang 时序或上电问题(查 RESET=38 高低电平、AVDD=69 电平、SDA/SCL=36/37 上拉)。
- **待确认**:ios26 实机上 FTS 具体型号(诊断 61 读 ID 后对照 cas 面板 DTB;16.5 上 selftest 已确认 0x3639)。

## 4. 电池链路(SE15 + bq28z610)

- boot arg:`lmi_battery=1`。
- 日志:`LMI battery cas: bq28z610 ready (volt=XXXX mV soc=XX%)`。
- 观察项(系统设置 → 电池):
  - 电压约 8.9V(双电芯组压,非 4.4V 单节);
  - 充电器插入后 `charging=1`、电流为正;
  - 电量百分比与 bq28z610 的 SOC(0x2c)一致。
- 失败排查:`LMI battery cas: bq28z610 not answering` → SE15 时钟/地址/上电问题。
- **回落路径**:cas 分支由 `lmi_fts_handoff_matches()`(fb 门)触发;若 fb 门不匹配(基址/分辨率异常),电池会静默回落 PM8150B FG 路径——但 cas 的 `&pm8150b_fg` 在 dtsi 中 disabled,读值不可信。若 battery 日志缺失:先查第 6 节 fb 门。

## 5. 按键(PM8150)

- boot arg:`lmi_buttons=1`(与 K30 Pro 相同)。
- 日志:`buttons: <name> PRESSED at …` / `released`。
- 电源/音量键应正常(vol-up 已由 dtsi 确认 pm8150_gpios 6;KPDPWR_N / RESIN_N 同 PMIC)。

## 6. Framebuffer / 平台门

- 平台门要求 `PE_state.video`:v_baseAddr=0x9c000000,v_width=1080,v_height=2340(cas)/2400(lmi),v_rowBytes=4320,v_depth=32。
- 若触控/按键完全无日志:先查 fb 基址是否 0x9c000000(门不匹配则驱动静默跳过)。
- boot args `fbwidth=1125 fbheight=2436` 为 K30 Pro 原值,**cas 需实机确认面板 DTB**后决定是否改。

## 7. WiFi MAC

- 期望 `02:4c:43:41:53:00`("LCAS")。设置 → 关于本机 → Wi-Fi 地址,或 `ifconfig en0 | grep ether`。
- **固件来源**:`lmi_wifi_fw.S` 硬编码 `.incbin "firmware/qca6390/bd_j1gl.elf"`(K30 Pro 板卡文件);若 cas 的 QCA6390 板卡 ID 不同,需从 cas 设备 `/vendor/firmware` 提取对应 bd 文件并改 `.incbin` 路径(其余 amss20.bin / m3.bin / regdb.bin 通用)。

## 8. 验证通过标准(全部满足即 cas 适配完成)

- [ ] 补丁 `git apply --check` exit 0
- [ ] 触控:FTS chip id 读到,触摸事件上报(非诊断模式)
- [ ] 电池:ready 日志,电压 ~8.9V,SOC 变化,充电状态正确
- [ ] 按键:三键 PRESSED/released 日志
- [ ] fb 门匹配(cas 2340)
- [ ] Wi-Fi MAC = LCAS
