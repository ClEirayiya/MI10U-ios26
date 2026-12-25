$ErrorActionPreference = "Continue"
$adb = "C:\Users\User\AppData\Local\Android\Sdk\platform-tools\adb.exe"
$fb  = "C:\Users\User\AppData\Local\Android\Sdk\platform-tools\fastboot.exe"
$loader  = "E:\cas-ios165-src\payloads\loader-big.img"
$sysimg  = "E:\ios26-kernel-output\cas-full-ios26-officialkernel\system26-ram3.apfs"
$payload = "E:\ios26-kernel-output\cas-full-ios26-officialkernel\payload-rd3.bin"
$log = "E:\ios26-小米\boot-rd9.log"
function Say($m) { $line = "$(Get-Date -Format 'HH:mm:ss') $m"; Write-Output $line; Add-Content -Path $log -Value $line }
Set-Content -Path $log -Value "boot-rd9 $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
Say "[0] adb devices"
& $adb devices 2>&1 | ForEach-Object { Say "    $_" }
Say "[1] reboot to bootloader"
& $adb -s 18ef1444 reboot bootloader
Start-Sleep -Seconds 8
& $fb devices 2>&1 | ForEach-Object { Say "    $_" }
Say "[2] boot the 16.5 loader"
& $fb -s 18ef1444 boot $loader 2>&1 | Select-Object -Last 2 | ForEach-Object { Say "    $_" }
Start-Sleep -Seconds 8
& $fb devices 2>&1 | ForEach-Object { Say "    $_" }
Say "[3] oem stop"
& $fb -s xnuloader oem stop 2>&1 | Select-Object -Last 1 | ForEach-Object { Say "    $_" }
Say "[4] oem ramdisk"
& $fb -s xnuloader oem ramdisk 2>&1 | Select-Object -Last 1 | ForEach-Object { Say "    $_" }
Say "[5] stage system26-ram3.apfs (3.99 GB, takes minutes)"
& $fb -s xnuloader stage $sysimg 2>&1 | Select-Object -Last 2 | ForEach-Object { Say "    $_" }
Say "[6] stage payload-rd3.bin"
& $fb -s xnuloader stage $payload 2>&1 | Select-Object -Last 2 | ForEach-Object { Say "    $_" }
Say "[7] oem run"
& $fb -s xnuloader oem run 2>&1 | Select-Object -Last 1 | ForEach-Object { Say "    $_" }
Start-Sleep -Seconds 90
Say "[8] getvar result"
& $fb -s xnuloader getvar result 2>&1 | Select-Object -Last 1 | ForEach-Object { Say "    $_" }
Say "[9] oem log -> live-rd9.log"
& $fb -s xnuloader oem log 2>&1 | Select-Object -Last 1 | ForEach-Object { Say "    $_" }
& $fb -s xnuloader get_staged 'E:\ios26-小米\live-rd9.log' 2>&1 | Select-Object -Last 1 | ForEach-Object { Say "    $_" }
Say "DONE"
