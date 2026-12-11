# boot_verify.ps1 — 重启后自动取证 (RunOnce 触发, 写 patch/boot_verify.log)
#
# 注册: install.ps1 部署后自动写 RunOnce, 下次登录时跑一次。
$ErrorActionPreference='SilentlyContinue'
$ROOT=(Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$log="$ROOT\patch\boot_verify.log"
New-Item -ItemType Directory -Force -Path "$ROOT\patch" | Out-Null
$NVDIR=(Get-ChildItem 'C:\Windows\System32\DriverStore\FileRepository' -Directory |
        Where-Object { $_.Name -like 'nv_dispi.inf_amd64_*' } |
        ForEach-Object { Join-Path $_.FullName 'nvlddmkm.sys' } |
        Where-Object { Test-Path $_ } | Select-Object -First 1 |
        ForEach-Object { Split-Path $_ -Parent })
$SGT=(Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin\*\x64\signtool.exe' -EA SilentlyContinue |
      Sort-Object FullName -Descending | Select-Object -First 1).FullName
"=== boot verify $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" | Out-File $log -Encoding utf8
"--- 1. 驱动身份 (补丁点字节特征) ---" | Out-File $log -Append -Encoding utf8
# PowerShell 5.1 按控制台 OEM 码页 (中文系统是 GBK) 解码原生命令输出,
# 不设这两项 Python 打的中文会被重新编码成乱码
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING='utf-8'
python "$ROOT\scripts\patchkit\identify.py" "$NVDIR\nvlddmkm.sys" 2>&1 | Out-File $log -Append -Encoding utf8
"--- 2. 签名 ---" | Out-File $log -Append -Encoding utf8
if ($SGT) {
  & $SGT verify /pa /v 'C:\Windows\System32\Drivers\dxgkrnl.sys' 2>&1 | Select-Object -First 10 | Out-File $log -Append -Encoding utf8
  & $SGT verify /pa /v "$NVDIR\nvlddmkm.sys" 2>&1 | Select-Object -First 10 | Out-File $log -Append -Encoding utf8
} else {
  "signtool.exe 未找到 (没装 Windows SDK), 跳过签名验证" | Out-File $log -Append -Encoding utf8
}
"--- 3. 显示适配器 PnP ---" | Out-File $log -Append -Encoding utf8
Get-PnpDevice -Class Display | Format-List FriendlyName,Status,InstanceId | Out-File $log -Append -Encoding utf8
"--- 4. 驱动服务状态 ---" | Out-File $log -Append -Encoding utf8
Get-CimInstance Win32_SystemDriver | Where-Object {$_.Name -in 'nvlddmkm','dxgkrnl'} | Format-List Name,State,Started,StartMode,PathName | Out-File $log -Append -Encoding utf8
"--- 5. 本次开机以来 System 日志 (Display/nvlddmkm/SCM/Kernel-PnP) ---" | Out-File $log -Append -Encoding utf8
$boot=(Get-CimInstance Win32_OperatingSystem).LastBootUpTime
Get-WinEvent -FilterHashtable @{LogName='System';StartTime=$boot} | Where-Object {$_.ProviderName -match 'Display|nvlddmkm|Service Control Manager|Kernel-PnP'} | Select-Object -First 50 TimeCreated,Id,ProviderName,LevelDisplayName,@{n='Msg';e={$_.Message.Substring(0,[Math]::Min(160,$_.Message.Length))}} | Format-List | Out-File $log -Append -Encoding utf8
"--- 6. testsigning ---" | Out-File $log -Append -Encoding utf8
bcdedit 2>&1 | Select-String -Pattern 'testsigning' | Out-File $log -Append -Encoding utf8
"--- 7. .bak/.patched 残留 ---" | Out-File $log -Append -Encoding utf8
Get-ChildItem 'C:\Windows\System32\Drivers\dxgkrnl.sys*' | Format-Table Name,Length | Out-File $log -Append -Encoding utf8
Get-ChildItem "$NVDIR\nvlddmkm.sys*" | Format-Table Name,Length | Out-File $log -Append -Encoding utf8
"--- 8. 证书 ---" | Out-File $log -Append -Encoding utf8
Get-ChildItem Cert:\LocalMachine\Root | Where-Object {$_.Subject -match 'NvTDR'} | Format-List Subject,Thumbprint,NotAfter | Out-File $log -Append -Encoding utf8
Get-ChildItem Cert:\LocalMachine\My | Where-Object {$_.Subject -match 'NvTDR'} | Format-List Subject,Thumbprint,NotAfter | Out-File $log -Append -Encoding utf8
"=== done ===" | Out-File $log -Append -Encoding utf8