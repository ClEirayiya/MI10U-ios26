# shutdown-cas.ps1
# cas port teardown script: verify progress -> summarize -> (optional) shutdown
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\shutdown-cas.ps1            # verify+summarize only (default, no shutdown)
#   powershell -ExecutionPolicy Bypass -File scripts\shutdown-cas.ps1 -Shutdown  # verify+summarize+shutdown in 60s (Ctrl+C to cancel)
#
# Created: 2026-12-21 21:03 (Asia/Shanghai), cas port static side closed.
# NOTE: pure ASCII body so both Windows PowerShell 5.1 and pwsh parse it regardless of BOM/codepage.

param(
    [switch]$Shutdown
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

Write-Output "=================================================="
Write-Output " cas port teardown script"
Write-Output (" workspace: {0}" -f $root)
Write-Output "=================================================="

# ---------- 1. progress integrity check ----------
$checks = @(
    "kernel\bsd\dev\lmi\lmi_qup_i2c.c",
    "kernel\bsd\dev\lmi\lmi_fts_probe.c",
    "kernel\bsd\dev\lmi\lmi_battery_cas.c",
    "kernel\bsd\dev\lmi\lmi_buttons.c",
    "kernel\bsd\dev\lmi\wifi\lmi_wifi_lx.c",
    "patches\kernel\k30pro-ios26-core-fixes.patch",
    "scripts\build_boot_img.py",
    "scripts\merge-cas.sh",
    "docs\cas-verification.md",
    "docs\cas-differences.md",
    "docs\cas-qupv3-se13-i2c-notes.md",
    "docs\cas-qupv3-se15-battery-notes.md"
)
# "progress.md" is stored under its Chinese filename (U+8FDB U+5EA6 + ".md");
# build it from code points so this file stays pure ASCII.
$checks += ([string][char]0x8FDB + [string][char]0x5EA6 + ".md")
$missing = @()
foreach ($f in $checks) {
    if (-not (Test-Path (Join-Path $root $f))) { $missing += $f }
}
if ($missing.Count -gt 0) {
    Write-Error ("PROGRESS FILE MISSING - DO NOT SHUT DOWN: {0}" -f ($missing -join ", "))
    exit 1
}
Write-Output ("[1/3] integrity OK: {0}/{0} key files present" -f $checks.Count)

# ---------- 2. status summary ----------
Write-Output "[2/3] status: static side closed (15 items). Remaining = on-device verification (7 items, needs device + macOS, see docs\cas-verification.md) + audio amp (upstream gap, needs human decision)."
Write-Output "      resume path: device -> scripts\merge-cas.sh on macOS -> extract firmware -> build_boot_img.py -> fastboot -> 8 acceptance checks"

# ---------- 3. shutdown (only with -Shutdown) ----------
if ($Shutdown) {
    Write-Output "[3/3] scheduling shutdown in 60 seconds (Ctrl+C to cancel)..."
    shutdown /s /t 60
    if ($LASTEXITCODE -eq 0) {
        Write-Output "      shutdown scheduled. Cancel with: shutdown /a"
    } else {
        Write-Error ("shutdown command failed (exit={0}). Check permissions." -f $LASTEXITCODE)
        exit 1
    }
} else {
    Write-Output "[3/3] no shutdown (default: verify+summarize only)."
    Write-Output "      to shutdown: powershell -ExecutionPolicy Bypass -File scripts\shutdown-cas.ps1 -Shutdown"
}

Write-Output "=================================================="
Write-Output " All progress preserved. Session can be closed safely."
Write-Output "=================================================="
