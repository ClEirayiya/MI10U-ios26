$ErrorActionPreference = "Continue"
$fb  = "C:\Users\User\AppData\Local\Android\Sdk\platform-tools\fastboot.exe"
$sysimg  = "E:\ios26-kernel-output\cas-full-ios26-officialkernel\system26-ram3.apfs"
$payload = "E:\ios26-kernel-output\cas-full-ios26-officialkernel\payload-rd3.bin"
$log = "E:\ios26-小米\boot-rd9.log"
function Say($m) { $line = "$(Get-Date -Format 'HH:mm:ss') $m"; Write-Output $line; Add-Content -Path $log -Value $line }
Set-Content -Path $log -Value "boot-rd9b $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
Say "[0] devices"
& $fb devices 2>&1 | ForEach-Object { Say "    $_" }
Say "[1] oem ramdisk"
& $fb -s xnuloader oem ramdisk 2>&1 | Select-Object -Last 1 | ForEach-Object { Say "    $_" }
Say "[2] stage system26-ram3.apfs (3.99 GB, takes minutes)"
& $fb -s xnuloader stage $sysimg 2>&1 | Select-Object -Last 2 | ForEach-Object { Say "    $_" }
Say "[3] stage payload-rd3.bin (new island lib)"
& $fb -s xnuloader stage $payload 2>&1 | Select-Object -Last 2 | ForEach-Object { Say "    $_" }
Say "[4] oem run"
& $fb -s xnuloader oem run 2>&1 | Select-Object -Last 1 | ForEach-Object { Say "    $_" }
Start-Sleep -Seconds 90
Say "[5] getvar result"
& $fb -s xnuloader getvar result 2>&1 | Select-Object -Last 1 | ForEach-Object { Say "    $_" }
Say "[6] oem log -> live-rd9.log"
& $fb -s xnuloader oem log 2>&1 | Select-Object -Last 1 | ForEach-Object { Say "    $_" }
& $fb -s xnuloader get_staged 'E:\ios26-小米\live-rd9.log' 2>&1 | Select-Object -Last 1 | ForEach-Object { Say "    $_" }
Say "DONE"
