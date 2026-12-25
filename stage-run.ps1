$fb = "C:\Users\User\AppData\Local\Android\Sdk\platform-tools\fastboot.exe"
Write-Output "[1] staging system.apfs ..."
& $fb -s xnuloader stage "E:\cas-ios165-src\payloads\system.apfs" 2>&1 | Select-Object -Last 3
Write-Output "[2] staging payload-clusterP.bin ..."
& $fb -s xnuloader stage "E:\ios26-kernel-output\cas-full-ios26-officialkernel\payload-clusterP.bin" 2>&1 | Select-Object -Last 3
Write-Output "[3] oem run ..."
& $fb -s xnuloader oem run 2>&1 | Select-Object -Last 3
Start-Sleep -Seconds 30
Write-Output "[4] getvar result ..."
& $fb -s xnuloader getvar result 2>&1 | Select-Object -Last 3
Write-Output DONE
