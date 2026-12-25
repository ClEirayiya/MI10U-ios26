$ErrorActionPreference = "Continue"
$adb = "C:\Users\User\AppData\Local\Android\Sdk\platform-tools\adb.exe"
$fb  = "C:\Users\User\AppData\Local\Android\Sdk\platform-tools\fastboot.exe"
$loader = "E:\cas-ios165-src\payloads\loader-big.img"
$sysimg = "E:\cas-ios165-src\payloads\system.apfs"
$payload = "E:\ios26-kernel-output\cas-full-ios26-officialkernel\payload-rd2.bin"

Write-Output "[1] reboot to bootloader"
& $adb -s 18ef1444 reboot bootloader
Start-Sleep -Seconds 6
& $fb devices
Write-Output "[2] boot the 16.5 loader"
& $fb -s 18ef1444 boot $loader 2>&1 | Select-Object -Last 2
Start-Sleep -Seconds 8
& $fb devices
Write-Output "[3] oem stop"
& $fb -s xnuloader oem stop 2>&1 | Select-Object -Last 1
Write-Output "[4] oem ramdisk"
& $fb -s xnuloader oem ramdisk 2>&1 | Select-Object -Last 1
Write-Output "[5] stage system.apfs"
& $fb -s xnuloader stage $sysimg 2>&1 | Select-Object -Last 1
Write-Output "[6] stage payload-rd2.bin"
& $fb -s xnuloader stage $payload 2>&1 | Select-Object -Last 1
Write-Output "[7] oem run"
& $fb -s xnuloader oem run 2>&1 | Select-Object -Last 1
Start-Sleep -Seconds 60
Write-Output "[8] getvar result"
& $fb -s xnuloader getvar result 2>&1 | Select-Object -Last 1
Write-Output DONE
