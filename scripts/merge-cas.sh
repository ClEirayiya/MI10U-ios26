#!/bin/bash
# merge-cas.sh — 一键合入 cas(小米10 Ultra)改版到 XNU 源码树并构建
#
# 用法:
#   ./scripts/merge-cas.sh [XNU_SRC]
#   - XNU_SRC: XNU 内核源码树路径;缺省取环境变量 XNU_SRC,再缺省为 ../xnu
#   - 工作区为本仓库根(cas 改版全部文件所在)
#
# 本脚本对应 docs/BUILD.md 第 3-5 节,按 cas 改版自动执行:
#   1. 校验本地关键文件
#   2. 复制 kernel/bsd/dev/lmi/ 整目录 + redwood_*.h + RedwoodWLAN.cpp
#   3. git apply 核心补丁(--check 先行)
#   4. 检查 WiFi 固件 .incbin 路径
#   5. 提示构建命令
#
# 创建:2026-12-21 21:04 (Asia/Shanghai),cas 改版收口轮

set -euo pipefail

# ---------- 0. 定位 ----------
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
XNU_SRC="${1:-${XNU_SRC:-$ROOT/xnu}}"

PATCH="$ROOT/patches/kernel/k30pro-ios26-core-fixes.patch"

echo "== cas 一键合入 =="
echo "  工作区 : $ROOT"
echo "  XNU 树 : $XNU_SRC"

# ---------- 1. 本地关键文件校验 ----------
echo ""
echo "[1/5] 校验本地关键文件..."
MISSING=0
check_file() {
    local p="$1"
    case "$p" in
        /*) [ -f "$p" ] || { echo "  [缺失] $p"; MISSING=1; } ;;
        *)  [ -f "$ROOT/$p" ] || { echo "  [缺失] $ROOT/$p"; MISSING=1; } ;;
    esac
}
for f in \
    "kernel/bsd/dev/lmi/lmi_qup_i2c.c" \
    "kernel/bsd/dev/lmi/lmi_fts_probe.c" \
    "kernel/bsd/dev/lmi/lmi_battery_cas.c" \
    "kernel/bsd/dev/lmi/lmi_buttons.c" \
    "kernel/bsd/dev/lmi/wifi/lmi_wifi_lx.c" \
    "kernel/bsd/sys/redwood_annibaleair.h" \
    "kernel/iokit/Kernel/RedwoodWLAN.cpp" \
    "scripts/build_boot_img.py" \
    "scripts/merge-cas.sh" ; do
    check_file "$f"
done
check_file "$PATCH"
# redwood_*.h 以通配符处理(文件名可能不同)
shopt -s nullglob
REDWOOD_H=("$ROOT"/kernel/bsd/sys/redwood_*.h)
shopt -u nullglob
if [ ${#REDWOOD_H[@]} -eq 0 ]; then
    echo "  [缺失] kernel/bsd/sys/redwood_*.h (一个都没有)"
    MISSING=1
else
    echo "  [OK] redwood_*.h: ${REDWOOD_H[*]##*/}"
fi
if [ "$MISSING" -ne 0 ]; then
    echo "  !! 本地文件缺失,中止(请先确认工作区完整)。"
    exit 1
fi
echo "  OK: 本地文件齐全。"

# ---------- 2. 复制到 XNU 树 ----------
echo ""
echo "[2/5] 复制到 XNU 树..."
[ -d "$XNU_SRC" ] || { echo "  !! XNU_SRC 不存在: $XNU_SRC"; exit 1; }
mkdir -p "$XNU_SRC/bsd/dev/lmi"
cp -R "$ROOT/kernel/bsd/dev/lmi/." "$XNU_SRC/bsd/dev/lmi/"
echo "  -> bsd/dev/lmi/ (整目录,含 wifi/、lmi_battery_cas.c)"
cp "$ROOT"/kernel/bsd/sys/redwood_*.h "$XNU_SRC/bsd/sys/"
echo "  -> bsd/sys/redwood_*.h"
mkdir -p "$XNU_SRC/iokit/Kernel"
cp "$ROOT/kernel/iokit/Kernel/RedwoodWLAN.cpp" "$XNU_SRC/iokit/Kernel/"
echo "  -> iokit/Kernel/RedwoodWLAN.cpp"

# ---------- 3. 应用补丁 ----------
echo ""
echo "[3/5] 应用核心补丁..."
git -C "$XNU_SRC" apply --check "$PATCH"
echo "  --check 通过(exit 0)"
git -C "$XNU_SRC" apply "$PATCH"
echo "  git apply 完成。"

# ---------- 4. WiFi 固件检查 ----------
echo ""
echo "[4/5] WiFi 固件 .incbin 检查..."
FW="$XNU_SRC/bsd/dev/lmi/wifi/lmi_wifi_fw.S"
if [ -f "$FW" ] && grep -q '\.incbin' "$FW"; then
    echo "  当前 incbin 引用:"
    grep '\.incbin' "$FW" | sed 's/^/    /'
    echo "  注意: bd_*.elf 为 K30 Pro 板卡文件;cas 若板卡 ID 不同,"
    echo "        请从 cas 设备 /vendor/firmware 提取后修改 .incbin 路径(见 docs/cas-differences.md)。"
else
    echo "  !! 未找到 lmi_wifi_fw.S 或其中无 .incbin,请人工检查。"
fi

# ---------- 5. 构建提示 ----------
echo ""
echo "[5/5] 构建:"
echo "  cd \"$ROOT\" && python3 scripts/build_boot_img.py"
echo "  输出: boot-cas-ios26-gpu-670-async-pac-jit.img"
echo ""
echo "== 合入完成 =="
