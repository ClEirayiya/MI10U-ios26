# cas（小米10 Ultra）iOS 26.6.2 启动到桌面——本轮过程与遗留问题（2026-12-24 ~ 12-25）

> 目标：把 26.6.2 用户态在 cas 上从"Apple 标卡死"推到**能进桌面**，直到修好显示。本文件记录根因、改动、验证结果，方便接手的人直接从 rd12 继续。

## 0. 结论速览

- rd9/rd10 修掉 **SpringBoard 启动即崩（pc 0x58000050）**：根因在 `libdarwin-island` 的 `branch()`。
- rd11 通过**移植 16.5 的 Adreno 650 驱动**让 GPU 起来（GMU/CP 1–21 步全过），并且**不再有 SpringBoard 崩溃**——但画面只有底部白条 + 部分图标。
- rd12 加 `metal=1` + 把 ArcturusEngine 常量改成 A650 后，Metal 插件加载、编译 shader 成功；**新的 SpringBoard 崩溃是 `MPSDeviceComputePipelineState.mm:156: failed assertion 'metallib not found: default.metallib for identifier com.apple.MetalPerformanceShaders.MPSImage'`** → 原因：系统镜像（`mkimage26.py --prune`）默认剔除了 `.metallib`，要用 **`METAL=1`** 重建镜像。
- 当前正在跑的重建：`/root/mkram4.log`（`mkimage26.py --prune` + `mkapfs.py -z`，输出 `/root/ios26/system26-ram4.apfs`）。

## 1. rd5/rd6 → rd8：SpringBoard 崩溃（pc = 0x58000050）

现象（live-rd5/7/8）：`darwin: crash SpringBoard[30] signal 11 pc 58000050 lr 1c3add668 ... far 1f020058000050 esr 82000004 slide 11830000`，x16 = `0xd61f020058000050`，连环崩溃十来次。

分析（`ipsw dyld a2s/disass` + 自写 walk）：

- `x16 = 0xd61f020058000050` 里 `50 00 00 58` / `00 02 1f d6` 是小端字节 `ldr x16, [pc,#8]; br x16` 的**机器码本身**。崩在 `br x16` 且目标 = 这段代码的字节值 → 取错了"字面量"。
- 调用链：`libMobileGestalt` 的 `_MGCopyAnswer` thunk `0x1b22a9ba8`（`mov x1,#0; b 0x1b22a9100`），紧随其后 `0x1b22a9bb0` 是 `_MGGetBoolAnswer`。`libdarwin-island` 的 `inject_island.c` `branch()` 给这两个函数各写一个 **16 字节 veneer**（`ldr x16,#8; br x16; .quad target`），但两函数相距只有 8 字节 → 第一个 veneer 的 `.quad` 落在第二个 veneer 的指令上（`0x58000050 0xd61f0200` 正好是第二个 veneer 的前 8 字节）→ 第一次调用 `_MGCopyAnswer` 就跳飞。
- 修复：`fix_island_branch.py` 改成 `adrp x16, page; br x16` 跳独立页（不可执行，废），最终 `fix_island_cave.py`：把 `_MGCopyAnswer` 入口改成 4 字节 `b cave`，cave 放在同一子缓存内 ±128MB 的零填充区（`0x1b22b5840`，`find_cave.py/cave2/cave3` 找到的），cave 内放 `ldr x16,#8; br x16; .quad 目标`。rd9 验证：SpringBoard 不再崩，`_MGCopyAnswer` 路径正常（crash 消失，日志出现 `island: MobileGestalt says DeviceSupportsDynamicIsland`）。

## 2. rd10/rd11：Adreno 650 GPU 驱动移植

16.5 的 `kernel/xnu-8796.121.2/bsd/dev/hk_adreno.c` 里有完整的 **UMI / Adreno 650 (Kona)** 分支（`umi_a650`），而 26 的 `bsd/dev/board/adreno.c` 只认 642/642L/643（`gpu-a660`）。本次用 `patch_adreno_a650.py` 把 A650 参数搬进 26 驱动：

- 新判断 `gpu_is_a650()`（`chip_id == 0x06050002`）；
- 常量/行为：firmware `a650_gmu.bin` / `a650_sqe.fw` / `a650_zap.mdt` / `a650_zap.b02`；qfprom/gmu/smmu 尺寸 0x5000/0x30000/0x10000；speed bin 熔丝 `0x419b>>5&7`；速度 305/400/441.6/525/587 MHz（levels 64/128/144/192/256，默认 587）；`highest-bank-bit=16`；GMEM 1179648 B；GPUCC `gx_domain_misc` 0x1508（vs 0x158c）；CX ready 用 AHB CBCR；`gmu_rpmh_prepare`（RSCC/PDC hidden TCS cmd2 = 0x80000000）；SMMU core stream mask 0x401；ZAP memory 0x8681a000；core start：跳过 `cp_lpac_prog_fifo_size`、`pc_dbg_eco_cntl=0x00300200`、bank 3、跳过 `cp_chicken_dbg`/`qos_cntl=0`；stale_stop 只清 2 个 stream；`skip_steps=0`（A650 不跳 GMU 步骤 10/11/12）。
- `board.dts`：features 加 `gpu-a660`，加 `gpu { model "Adreno 650"; chip-id 0x06050002; firmware "fw"; gmem-kb 1152; primitive-fifo 0x00300200; highest-bank-bit 16; speeds-khz ...; speed-levels ...; default-speed 5 }`；`soc.dtsi` 加 `adreno { gpu=0x03d00000; gmu=0x03d6a000; gpucc=0x03d90000; cx-misc=0x03d9e000; rscc=0x03de0000; smmu=0x03da0000; pdc=0x0b290000; qfprom=0x00780000; tsens=0x0c265000 }`。
- 另修 `BOOT_LINE_LENGTH` 1024→608（16.5 loader 的 boot_args 结构只有 608 字节，不然 `ulock_initialize` 按垃圾 memSizeActual 分配 8 GiB 直接 panic）——见 `docs`/之前的记录。
- rd11 结果（`logs/cas-rd11-kernel.txt`）：`adreno: cas: Adreno 650 (chip 0x6050002), 5 speeds up to 587 MHz, default 587 MHz`，21 步全过，`THE 3D CORE WRITES OUR MEMORY ON COMMAND`，**0 个 SpringBoard 崩溃**。

## 3. rd12：`metal=1` + ArcturusEngine（A650 常量）

- 内核 Metal 门在 `drivers/iokit/MiniIOMobileFramebuffer.cpp`：boot-arg `metal=1` → IOAcceleratorES 属性 `MetalPluginName=DarwinMetal` / `MetalPluginClassName=DarwinMetalDevice`。不改这个的话 CoreAnimation 留在软件渲染（白条就是这么来的）。
- 引擎构建：`graphics/arcturus` 的 `arcturus.sh`（需要 meson/venv/Mesa 25.0.7 tarball）。`a6xx.hpp` 原值写死 A635（0x06030500），本次改成 A650（`chip 0x06050002`）：`kHasLpac=false`、`kNumSpCores=3`、`kHasEarlyPreamble=true`、`kNumCcu=3`、`kGmemBytes=1179648`、`kTileAlignW=96`、magic regs 按 Mesa `freedreno_devices.py GPUId(650)` 的全套（`PC_POWER_CNTL=2`、`TPL1_DBG_ECO_CNTL=0x01008000`、`SP_DBG_ECO_CNTL=0x01000000`、`UCHE_CLIENT_PF=0x4` 等）。编过；`static_assert(rbCcuCntlGmem()==…)` 断言按新值改成 `0x8a400000`。
- 打包：`root26-darwin.apfs`（`root26-darwin.sh`，会自动装 `ArcturusEngine.bundle` 并链 `DarwinMetal.bundle`）；`mkpay3.py` cmdline 加 `metal=1`；payload `52945688 B`。
- rd12（`logs/cas-rd12-kernel.txt`）：`ArcturusEngine: metal=1: bound ArcturusDevice via ArcturusEngine.bundle (SM7325 Adreno 642L)`；多个进程（backboardd / SpringBoard / cameracaptured …）都拿到 device，编译器工作（`function constants: VfxXgh was specialised…`、`feature profile 1`）。
- **剩下的崩溃**：
  ```
  SpringBoard[30] signal 6 ... 
  /Library/.../MPSDeviceComputePipelineState.mm:156: failed assertion `metallib not found:
  default.metallib for identifier com.apple.MetalPerformanceShaders.MPSImage, …/MPSImage.framework`
  ```
  以及 18 次 `ArcturusEngine[SpringBoard 30]: refused: a render pipeline: the descriptor names no vertex function`（NanoUniverse 等缺 shader 的症状，见 `mkimage26.py` 注释）。
- 所以 rd12 后 SpringBoard 还是崩（只是换成了 SIGABRT），画面仍只有软件渲染的白条。

## 4. 下一步（按顺序）

1. `METAL=1` 重建系统镜像：**已试，结果超限**（2026-12-25 10:42，`/root/mkram4.log`）：`mkimage26.py --prune` 选完 59844 files 后报 `System image exceeds fastboot's 4 GiB - 1 download limit`（`MK26_EXIT 1`）；落盘 `/root/ios26/system26-ram4.apfs` = 4,629,692,416 字节（≈4.31 GiB），比 fastboot 单次下载上限 4,294,967,295 多约 335 MB。下一步：给 `image-tree-prune` 减 ~0.35 GB（删不参与启动的大应用/字体/大文件，或只补必需的 `.metallib` 而不是 `METAL=1` 全量），`mkapfs.py -z` 后确认 ≤4 GiB-1 再 stage。`--metal` 全量（+2.9 GB）只能走 flash 分区（`darwin-write.py`）。
2. 看 rd13 日志：是否还有 crash；`ArcturusEngine` 是否仍有 "names no vertex function"。
3. 实机验证触控 `lmi_fts_probe.c`、电池 `lmi_battery_cas.c`。
4. 其他已知：`mobileactivationd` 和少数 daemon 的 NSException SIGABRT（signal 6，pc 0x23ab101d0）——与渲染无关，待查；Wi-Fi 板卡固件、音频、相机未做。

## 5. 复现 / 调试命令

```bash
# 内核
cd /root/xnu-src/hakios-xnu-kernel/kernel && XNU_CLANG_DIR=/usr/lib/llvm-20/bin bash build.sh
# 小镜像 + Arcturus
cd /root/xnu-src/hakios-xnu-kernel
IOS=/root/ios26 DARWIN_SDK=/root/theos-sdks/iPhoneOS16.5.sdk BOARD=cas bash darwin/userland/inj26.sh
IOS=/root/ios26 DARWIN_SDK=/root/theos-sdks/iPhoneOS16.5.sdk BOARD=cas bash darwin/userland/arcturus.sh
IOS=/root/ios26 DARWIN_SDK=/root/theos-sdks/iPhoneOS16.5.sdk BOARD=cas bash darwin/userland/root26-darwin.sh
# 系统卷（加 METAL=1 才是 Metal 镜像）
IOS=/root/ios26 METAL=1 LAUNCHDAEMONS=/root/ios26/jobs26 WORK=/root/ios26/image-tree-prune \
  python3 darwin/tools/mkimage26.py --prune /root/ios26/system26-ram4.apfs
python3 tools/apfs/mkapfs.py -z -o /root/ios26/system26-ram4.apfs System=/root/ios26/image-tree-prune
# payload
python3 /root/mkpay3.py   # 内含 cmdline: ... gpu=1 metal=1
# 引导（设备已在 xnuloader 状态时）
fastboot -s xnuloader oem stop; fastboot -s xnuloader oem ramdisk
fastboot -s xnuloader stage system26-ram4.apfs; fastboot -s xnuloader stage payload-rd3.bin
fastboot -s xnuloader oem run; sleep 90; fastboot -s xnuloader getvar result
fastboot -s xnuloader oem log; fastboot -s xnuloader get_staged live-rd13.log
```

## 6. 日志里的关键行（rd12）

```
adreno: cas: Adreno 650 (chip 0x6050002), 5 speeds up to 587 MHz, default 587 MHz
adreno: 21: the page reads 0x600dc0de: THE 3D CORE WRITES OUR MEMORY ON COMMAND
ArcturusEngine: metal=1: bound ArcturusDevice via ArcturusEngine.bundle (SM7325 Adreno 642L)
ArcturusEngine[backboardd 35]: device: Adreno 642L (Arcturus Engine 2.0, chip 0x6050002) ...
ArcturusEngine[SpringBoard 30]: refused: a render pipeline: the descriptor names no vertex function
SpringBoard[30] signal 6 ... MPSDeviceComputePipelineState.mm:156: failed assertion `metallib not found: default.metallib for identifier com.apple.MetalPerformanceShaders.MPSImage ...`
```

完整日志：`logs/cas-rd12-kernel.txt`（534 KB）、`logs/cas-rd11-kernel.txt`（483 KB）。
