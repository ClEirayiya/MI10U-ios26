# cas 改版差异表 · Redmi K30 Pro (lmi) → 小米10 Ultra (cas)

- 更新时间:2026-12-21 20:58 (Asia/Shanghai)
- 目标设备:小米10 Ultra (cas),SM8250,与 K30 Pro (lmi) 同 SoC。
- 标注 `[待实机验证]` 的条目表示源码已按假定适配,须以实机 DTB/日志确认。

## 已完成适配(代码级)

| 子系统 | K30 Pro (lmi) | 小米10 Ultra (cas) | 落点 |
|---|---|---|---|
| 触控 IC | FocalTech FT3518(I2C 0x38,FT3518 协议) | ST FTS(I2C 0x49,ST FTS FIFO 协议) | `kernel/bsd/dev/lmi/lmi_fts_probe.c`(16.5 umi_touch.c 移植版) |
| 触控 I2C 控制器 | QUPv3(SE 随 K30 Pro 配置) | **GPIO bit-bang I2C**(16.5 真机验证方案;SDA=36/SCL=37/RESET=38/IRQ=39/POWER=69,TLMM south 0x0f500000) | `lmi_fts_probe.c` 内联 bit-bang(取代 QUPv3 SE13;`lmi_qup_i2c.c` 保留供电池 SE15) |
| 触控供电 | ldoc1 1.8V + GPIO72(ENABLE) | AVDD = touch_vddio_vreg(GPIO 69 使能)+ VDD = pm8150a_l1(RPMh "ldoc1",1.8V,dtsi 已确认;cas 无 boost 轨) | `lmi_fts_probe.c` 上电序(umi_fts_run 顺序):IRQ input → RESET 低 → ldoc1 vote → 15ms → GPIO69 高 → 10ms → RESET 高 → 100ms |
| 触控面板分辨率 | 1080x2400 | 1080x2340 | `lmi_fts_handoff_matches()`(v_baseAddr 0x9c000000 && 1080x2340 && rowBytes 4320 && depth 32) |
| 平台门 | `lmi_input_handoff_matches()`(v_height==2400) | `lmi_input_handoff_matches() || lmi_fts_handoff_matches()` | 补丁 `k30pro-ios26-core-fixes.patch`(`annibale_input_init` / `touch_write` / `touch_read` / `star_say_sysctl`) |
| 按键(PM8150) | 2400 门 | 新增 `lmi_buttons_handoff_matches()`(2400 或 2340) | `kernel/bsd/dev/lmi/lmi_buttons.c` |
| WiFi MAC | `02:4c:4d:49:63:90`("LMIc90") | `02:4c:43:41:53:00`("LCAS") | `kernel/bsd/dev/lmi/wifi/lmi_wifi_lx.c` `lmi_default_mac` |
| 启动镜像名 | `boot-lmi-ios26-gpu-670-async-pac-jit.img` | `boot-cas-ios26-gpu-670-async-pac-jit.img` | `scripts/build_boot_img.py` + `docs/FLASH*.md` |
| 触控 I2C 控制器(SE15,电池用) | PM8150B FG-Gen4(SPMI) | QUPv3 SE15 `i2c@884000`(bq28z610@0x55) | `kernel/bsd/dev/lmi/lmi_qup_i2c.c`(SE15 实例)+ `lmi_battery_cas.c`(新增) |
| 电池 | 单芯,PM8150B FG-Gen4 | 双电芯 bq28z610,8.96V,SE15 I2C | `kernel/bsd/dev/lmi/lmi_battery_cas.c`(新增);`lmi_buttons.c` battery_start/battery_poll cas 分支;`&pm8150b_fg` 在 cas dtsi disabled |
| 音量键 GPIO | PM8150 GPIO6(vol-up) | 相同(pm8150_gpios 6,已由 dtsi 确认) | `lmi_buttons.c` `lmi_buttons_handoff_matches()` 已覆盖 2340 |

## 差异(未适配 / 待实机)

| 子系统 | K30 Pro (lmi) | 小米10 Ultra (cas) | 状态 |
|---|---|---|---|
| 音频功放 | TFA9874(单) | cs35l41 ×2(SE3 i2c@98c000,AMP @0x40 扬声器 / @0x42 听筒,共享 reset tlmm 114,IRQ 113/112;boost 4A/1µH/15µF) | **基线两者均无驱动**(K30 Pro 的 TFA9874 也未适配)——上游缺口,非 cas 改版差异;需内置扬声器/听筒时另建音频通路 |
| framebuffer 基址 | `0x9c000000` | 假定相同 `[待实机验证]` | `lmi_input_handoff_matches` / `lmi_fts_handoff_matches` / `lmi_buttons_handoff_matches` 均含此检查 |
| fbwidth/fbheight boot args | 1125x2436 | 需确认 cas 面板,以实机 DTB 为准 `[待实机验证]` | `build_boot_img.py` 保持原值未动 |
| FTS 具体型号 | — | ST FTS521/FTS3639(16.5 上 selftest 已确认 0x3639;ios26 实机待确认) `[待实机验证]` | `lmi_fts_probe.c` 诊断模式(loader_stub_slot[2]==61) |
| bq28z610 实读 | — | 待实机验证电压/电流/电量 `[待实机验证]` | `lmi_battery_cas.c`(诊断可经 battery_start 日志) |
| WiFi 固件 bd 文件 | `bd_j1gl.elf`(K30 Pro 专属) | cas 的 QCA6390 板卡文件建议从 cas 设备 `/vendor/firmware` 提取并同步 `lmi_wifi_fw.S` 的 `.incbin` 路径;若板卡 ID 相同可沿用 `[待实机验证]` | `kernel/bsd/dev/lmi/wifi/lmi_wifi_fw.S`(`.incbin "firmware/qca6390/bd_j1gl.elf"`) |

## 不变项

- SoC SM8250;GPU Adreno 650(gpu-670-async);WiFi/BT QCA6390;PM8150 PMIC;SPMI 总线;GICv3。
- 内核补丁、PAC JIT、GPU 驱动、ramroot 流程与 K30 Pro 共用。
