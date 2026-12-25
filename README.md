# 小米10 Ultra（`cas` / SM8250）— iOS 26.6.2（`23G90`）移植

> 在小米10 Ultra（`cas`，骁龙 865 / SM8250 / Kona，Adreno 650，ST FTS3639 触控 @SE13，bq28z610 电量计 @SE15）上让 iOS 26.6.2 用户态跑起来的内核补丁、驱动移植与启动脚本。
> 本仓库由 `luuu20309/k30pro-ios26-port`（Redmi K30 Pro 基线）改版而来，目前状态：**能进 26.6.2 桌面（SpringBoard 在跑），但显示只有底部白条和部分图标**——Metal 渲染还有最后一步没补完，见下文。

## 当前状态（2026-12-25）

| 模块 | 状态 | 说明 |
| --- | --- | --- |
| 内核启动 + 26.6.2 用户态 | ✅ 可启动 | 26 内核 + 26.6.2 system 卷经 16.5 loader 内存引导；rd12 结果 `running 0 0`，launchd / SpringBoard 起来 |
| libdarwin-island 崩溃（`_MGCopyAnswer`） | ✅ 已修 | interpose 的 16 字节 veneer 覆盖了相距 8 字节的两个 thunk → 改为 `adrp+br` 跳 cache cave（`fix_island_cave.py`） |
| Adreno 650 GPU（GMU/CP） | ✅ 驱动 1–21 步全过 | 16.5 `hk_adreno.c` A650/Kona 分支移植进 26 `adreno.c`（`patch_adreno_a650.py`）；5 档 305–587 MHz；`THE 3D CORE WRITES OUR MEMORY ON COMMAND` |
| Metal（ArcturusEngine） | ⚠️ 插件能加载，画面未出 | `metal=1` 后引擎加载并编译 shader；但系统镜像缺 MPS / RenderBox / CoreImage / NanoUniverse 的 `.metallib`，SpringBoard 在 `MPSDeviceComputePipelineState.mm:156` 断言 SIGABRT → 只剩软件渲染的白条 |
| 触控（ST FTS3639） | ⏳ 代码就绪，未实机验证 | `kernel/bsd/dev/lmi/lmi_fts_probe.c`（16.5 umi_touch GPIO bit-bang 移植） |
| 电池（bq28z610） | ⏳ 代码就绪，未实机验证 | `kernel/bsd/dev/lmi/lmi_battery_cas.c` + `lmi_qup_i2c.c` |
| 音量/电源键 | ✅ 基本可用 | `lmi_buttons.c`（PM8150 GPIO） |
| mobileactivationd | ⚠️ 已知崩溃 | signal 6（NSException）；不影响进桌面，待查 |
| Wi-Fi（QCA6390）/ 音频 / 相机 | ⬜ 未开始 | — |

## 下一步（接手就能做）

1. **补 `.metallib` 重编系统镜像**（这是"只有白条"的直接原因）。本次已试过一次 `METAL=1` 重建，结果见下方"重建结果"：
   ```bash
   cd ~/xnu-src/hakios-xnu-kernel
   IOS=/root/ios26 METAL=1 LAUNCHDAEMONS=/root/ios26/jobs26 WORK=/root/ios26/image-tree-prune \
     python3 darwin/tools/mkimage26.py --prune /root/ios26/system26-ram4.apfs
   python3 tools/apfs/mkapfs.py -z -o /root/ios26/system26-ram4.apfs System=/root/ios26/image-tree-prune
   ```
   然后把 boot 脚本里的 `system26-ram3.apfs` 换成 `system26-ram4.apfs` 重新 stage。
   **重建结果（2026-12-25 10:42）**：`mkimage26.py` 输出 `59844 files (2936 arm64e Mach-Os rewritten by pacstrip)` 后报
   `System image exceeds fastboot's 4 GiB - 1 download limit`（`MK26_EXIT 1`），落盘 `/root/ios26/system26-ram4.apfs` = **4,629,692,416 字节（≈4.31 GiB）**，超过 fastboot 单次下载上限（4 GiB-1 = 4,294,967,295）约 335 MB。
   所以下一步不是直接 stage，而是**先给镜像减 ~0.35 GB**（例如从 `image-tree-prune` 删掉不参与启动的大应用/Fonts/大 dylib，或只加必需的 `.metallib` 而不是全量 `METAL=1`），再 `mkapfs -z` 到 ≤4 GiB-1；`--metal`（带 `--prune`）是全量金属库+资源（+2.9 GB），只能走 flash 分区（`darwin-write.py`）。
2. 进系统后看 `live-rd*.log` 里的 `darwin: crash` / `ArcturusEngine[..]`；若还有缺库，照错误补对应 `.metallib`。
3. 实机验证触控 / 电池（观测点见 `docs/cas-verification.md`）。
4. 其它：Wi-Fi 板卡固件（QCA6390 `bd_*`）、cs35l41 音频、相机。

## 本仓库关键改动 / 文件

内核树（WSL `/root/xnu-src/xnu-12377-darwin`）的改动都以脚本形式放在仓库根：

- `patch_adreno_a650.py` — 26 `bsd/dev/board/adreno.c` 加 Adreno 650（A650/Kona）支持
- `patch_cas_board.py` / `patch_cas_board2.py` — `board.dts` / `soc.dtsi` 的 cas 配置（GPU profile `gpu{}` + `adreno{}`）
- `patch_cluster_type.py` — 集群类型补丁（修 deterministic recount panic）
- `patch_rdblank.py` — `rd=md0` 内存盘保护
- `patch_ipc_legacy_deny.py`、`patch_stash_pset.py`
- `patch_crash_walk.py` — 崩溃报告扩展（更多寄存器 / 指令链 walk）
- `fix_island_branch.py` / `fix_island_cave.py` — libdarwin-island interpose 修复（SpringBoard 崩溃根因）
- 驱动源码：`kernel/bsd/dev/lmi/lmi_fts_probe.c`、`lmi_battery_cas.c`、`lmi_qup_i2c.c`、`lmi_buttons.c`、`lmi_wifi_*`
- 文档：`docs/cas-ios26-status.md`（本轮完整过程与分析）、`docs/cas-differences.md`、`docs/cas-verification.md`、`docs/cas-qupv3-*.md`
- 启动 / 打包：`boot-rd12b.ps1`（从 xnuloader 状态直接 oem stop/ramdisk → stage → run）、`boot-rd12.ps1`、`stage-run.ps1`、`scripts/`、`tools/`
- 日志：`logs/cas-rd12-kernel.txt`、`logs/cas-rd11-kernel.txt`

## 构建流程（本次实际用的）

1. 内核：`/root/xnu-src/hakios-xnu-kernel/kernel/build.sh`（`XNU_CLANG_DIR=/usr/lib/llvm-20/bin`，clang-18 编不过），产物 `xnu-12377-darwin/BUILD/obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837`
2. 小 root 镜像：`darwin/userland/inj26.sh`（需要已改过的 `components/island/inject_island.c`）→ `root26-darwin.sh`（`BOARD=cas`，输出 `root26-darwin.apfs` + `flashboot.apfs`；`$OBJ/ArcturusEngine` 存在时自动装 `/darwin/lib/ArcturusEngine.bundle` 并链 `DarwinMetal.bundle`）
3. 系统卷：`mkimage26.py --prune`（可加 `METAL=1`）→ `mkapfs.py -z`
4. 打包 payload：`/root/mkpay3.py`（cmdline 含 `gpu=1 metal=1 ...`）
5. 引导（16.5 loader `loader-big.img`）：`fastboot boot loader-big.img` → `fastboot -s xnuloader oem stop` → `oem ramdisk` → `stage system26-ramX.apfs` → `stage payload-rd3.bin` → `oem run`；`getvar result` 看状态
6. 崩溃日志：`oem log` + `get_staged live-rdX.log`

## 备注

- 这套移植是"**26 内核 + 26.6.2 用户态 + 16.5 loader**"的组合，所以有一堆 16.5/26 ABI 兼容补丁（`BOOT_LINE_LENGTH` 608、旧 MIG 端口、`task.defs` 等）。细节在 `docs/cas-ios26-status.md`。
- 本仓库不包含任何闭源镜像/固件；所有改动以补丁脚本或源码形式存在，镜像需自己从 ipsw 解包重建。
- 上游 / 参考：`luuu20309/k30pro-ios26-port`（基线）、`hakios-xnu-kernel`（Darwin 26 内核侧）、`cas-ios165-src`（16.5 实机驱动来源）。

---

### English (brief)

MI 10 Ultra (`cas`, SM8250) — iOS 26.6.2 port. **Status:** the 26 kernel + 26.6.2 userland boot to SpringBoard; the island `_MGCopyAnswer` crash is fixed; Adreno 650 GPU bring-up passes all steps; Metal loads through ArcturusEngine (A650 constants) and compiles shaders — but the system image lacks the MPS/RenderBox/CoreImage/NanoUniverse `.metallib` files, so SpringBoard aborts in `MPSDeviceComputePipelineState.mm:156` and the screen stays mostly blank (software rendering, bottom bar only). **Next:** rebuild the system image with `METAL=1` (see above). Touch (ST FTS3639) and battery (bq28z610) drivers are written but not yet verified on device.
