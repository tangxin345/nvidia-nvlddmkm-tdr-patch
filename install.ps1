# install.ps1 — 一键安装 (探测 → 生成 → 复验 → 签名 → 部署)
#
# 用法:
#   右键 → "使用 PowerShell 运行", 或在管理员 PowerShell 里:
#   .\install.ps1
#
#   .\install.ps1 -CheckOnly    只做环境核验, 不改任何东西
#   .\install.ps1 -Rollback     回滚到原版驱动
#
# 每步打印进度, 失败即停并给出原因。不会自动重启。

[CmdletBinding()]
param(
    [switch]$CheckOnly,
    [switch]$Rollback
)

$ErrorActionPreference = 'Stop'
$ROOT    = $PSScriptRoot
$PATCHKIT = Join-Path $ROOT 'scripts\patchkit'
$SIGNING  = Join-Path $ROOT 'scripts\signing'

# PowerShell 5.1 按控制台 OEM 码页解码原生命令输出, 中文会乱码
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = 'utf-8'

$script:Step = 0
function Step($msg) {
    $script:Step++
    Write-Host ''
    Write-Host ("=" * 68) -ForegroundColor Cyan
    Write-Host ("  步骤 {0} — {1}" -f $script:Step, $msg) -ForegroundColor Cyan
    Write-Host ("=" * 68) -ForegroundColor Cyan
}
function Ok($msg)   { Write-Host "  [OK]   $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "  [!]    $msg" -ForegroundColor Yellow }
function Die($msg, $hint) {
    Write-Host ''
    Write-Host "  [失败] $msg" -ForegroundColor Red
    if ($hint) { Write-Host "         $hint" -ForegroundColor Yellow }
    Write-Host ''
    Write-Host '  安装中止, 系统未被修改 (已完成的步骤不影响现有驱动)。' -ForegroundColor Yellow
    exit 1
}

function Run-Py($script, $argList) {
    # $ErrorActionPreference='Stop' 下, 原生命令写 stderr 会变成终止错误。
    # 脚本正常输出也可能走 stderr, 所以调原生命令时临时降级。
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $out = & $PY (Join-Path $PATCHKIT $script) @argList 2>&1 | Out-String
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prev
    Write-Host $out
    return $code
}

function Run-Native($exe, $argList) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $out = & $exe @argList 2>&1 | Out-String
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prev
    return @{ Out = $out; Code = $code }
}

# ---------------------------------------------------------------- 管理员
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
$isAdmin = (New-Object Security.Principal.WindowsPrincipal $id).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Host '需要管理员权限, 正在提权重启...' -ForegroundColor Yellow
    Start-Process powershell -Verb RunAs -ArgumentList @(
        '-NoExit', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"",
        $(if ($CheckOnly) { '-CheckOnly' }),
        $(if ($Rollback)  { '-Rollback' })
    ) -WorkingDirectory $ROOT
    exit 0
}

Write-Host ''
Write-Host '  nvlddmkm TDR 补丁安装器' -ForegroundColor White
Write-Host "  仓库: $ROOT" -ForegroundColor DarkGray

# ---------------------------------------------------------------- 回滚
if ($Rollback) {
    Step '回滚到原版驱动'
    $NV = (Get-ChildItem 'C:\Windows\System32\DriverStore\FileRepository' -Directory |
           Where-Object { $_.Name -like 'nv_dispi.inf_amd64_*' } |
           ForEach-Object { Join-Path $_.FullName 'nvlddmkm.sys' } |
           Where-Object { Test-Path $_ } | Select-Object -First 1)
    if (-not $NV) { Die '找不到 nvlddmkm.sys' }
    if (-not (Test-Path "$NV.orig")) { Die '找不到原版备份 (.orig)', '回滚需要 deploy.py 建的备份, 或手动重装驱动' }
    Copy-Item "$NV.orig" $NV -Force
    Ok '已覆盖回原版'
    Write-Host ''
    Warn '必须重启才生效'
    exit 0
}

# ---------------------------------------------------------------- 1 环境
Step '环境核验'

# 优先用仓库自带的 .venv, 其次 PATH 里的 python
$venvPy = Join-Path $ROOT '.venv\Scripts\python.exe'
if (Test-Path $venvPy) {
    $PY = $venvPy
    Ok '用仓库 .venv 的 python'
} else {
    if (-not (Get-Command python -EA SilentlyContinue)) {
        Die '找不到 python' '装 Python 3.8+: https://www.python.org/downloads/ (勾选 Add to PATH)'
    }
    $PY = 'python'
}
$r = Run-Native $PY @('--version')
if ($r.Code -ne 0) { Die "python 跑不起来: $($r.Out)" }
Ok "Python: $($r.Out.Trim())"

$r = Run-Native $PY @('-c', 'import capstone; print(capstone.__version__)')
if ($r.Code -ne 0) {
    Warn 'capstone 未安装, 正在装...'
    $r = Run-Native $PY @('-m', 'pip', 'install', 'capstone', '--quiet')
    if ($r.Code -ne 0) {
        Die 'capstone 安装失败' "手动跑: $PY -m pip install capstone"
    }
    Ok 'capstone 已装'
} else {
    Ok "capstone: $($r.Out.Trim())"
}

$drv = Get-CimInstance Win32_PnPSignedDriver |
       Where-Object { $_.DeviceName -like '*GeForce*' } |
       Select-Object -First 1
if (-not $drv) { Die '没找到 NVIDIA GeForce 显卡' }
if ($drv.DriverVersion -ne '32.0.16.1742') {
    Die "驱动版本不符: $($drv.DriverVersion)" '本补丁只适用 32.0.16.1742 (NVIDIA 581.42 WHQL, 2026-09-30)'
}
Ok "驱动版本: $($drv.DriverVersion)  ($($drv.DeviceName))"

$sb = Confirm-SecureBootUEFI
if ($sb) {
    Die 'Secure Boot 开着, 自签驱动会被 winload 拒载' '进 BIOS 关掉 (Settings → Security → Secure Boot → Disabled), 开机后重跑'
}
Ok 'Secure Boot: 关'

$ts = (Run-Native 'bcdedit' @('/enum', '{current}')).Out
if ($ts -notmatch 'testsigning\s+Yes') {
    Warn 'testsigning 未开, 正在开...'
    $r = Run-Native 'bcdedit' @('/set', 'testsigning', 'on')
    if ($r.Code -ne 0) { Die '开 testsigning 失败' }
    Warn 'testsigning 已开, 需要重启一次才生效 —— 重启后重新跑本脚本'
    exit 0
}
Ok 'testsigning: 开'

if ($CheckOnly) {
    Write-Host ''
    Ok '环境核验通过 (CheckOnly 模式, 未做任何修改)'
    exit 0
}

# ---------------------------------------------------------------- 2 状态
Step '检查当前驱动状态'
$code = Run-Py 'identify.py' @()
if ($code -ne 0) { Die '驱动身份判定失败' }

# ---------------------------------------------------------------- 3 生成
Step '生成补丁 (dry-run 校验)'
$code = Run-Py 'build.py' @()
if ($code -ne 0) { Die '补丁校验失败', '驱动版本不对, 或找不到未打补丁的原版驱动' }

Step '生成补丁 (落盘)'
$code = Run-Py 'build.py' @('--apply')
if ($code -ne 0) { Die '补丁生成失败' }

# ---------------------------------------------------------------- 4 复验
Step '反汇编复验 (抓 off-by-one)'
$code = Run-Py 'verify.py' @()
if ($code -ne 0) { Die '反汇编复验失败', 'rel32/rel8 算错会跳进 int3 = 开机蓝屏, 不能继续' }

# ---------------------------------------------------------------- 5 签名
Step '签名'
& powershell -ExecutionPolicy Bypass -File (Join-Path $SIGNING 'make_cert.ps1')
if ($LASTEXITCODE -ne 0) { Die '建证书失败' }

$ST = (Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin\*\x64\signtool.exe' -EA SilentlyContinue |
       Sort-Object FullName -Descending | Select-Object -First 1).FullName
if (-not $ST) {
    Die '找不到 signtool.exe' '装 Windows SDK: https://developer.microsoft.com/windows/downloads/windows-sdk/'
}
$patched = Join-Path $ROOT 'patch\nvlddmkm.sys.p7patched'
$r = Run-Native $ST @('sign', '/sm', '/s', 'My', '/n', 'NvTDR ResetPatch Test', '/fd', 'sha256', $patched)
if ($r.Code -ne 0) { Die "签名失败:`n$($r.Out)" }
$r = Run-Native $ST @('verify', '/pa', $patched)
if ($r.Out -notmatch 'Successfully verified') { Die "签名验证失败:`n$($r.Out)" }
Ok '签名完成并验证通过'

# ---------------------------------------------------------------- 6 部署
Step '部署 (暂存 + 埋 PFRO)'
Copy-Item $patched 'C:\Windows\Temp\nvlddmkm.sys.p7patched' -Force
Ok '已暂存到 C:\Windows\Temp'

$code = Run-Py 'deploy.py' @()
if ($code -ne 0) { Die '部署失败', 'PFRO 已有驱动条目, 或原版备份建不出来' }

# 注册重启后自动取证
$bv = Join-Path $SIGNING 'boot_verify.ps1'
Set-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\RunOnce' `
    -Name 'NvTdrPatchVerify' -Value "powershell -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$bv`"" -Force
Ok '已注册重启后自动取证 (RunOnce)'

# ---------------------------------------------------------------- 完成
Write-Host ''
Write-Host ("=" * 68) -ForegroundColor Green
Write-Host '  安装完成' -ForegroundColor Green
Write-Host ("=" * 68) -ForegroundColor Green
Write-Host ''
Write-Host '  现在手动重启。重启后:' -ForegroundColor White
Write-Host '    - 驱动自动换成补丁版'
Write-Host '    - 日志写到 patch\boot_verify.log'
Write-Host '    - 用 python scripts\patchkit\identify.py 确认判定为「完整补丁版」'
Write-Host ''
Write-Host '  回滚: .\install.ps1 -Rollback' -ForegroundColor DarkGray
Write-Host '  应急恢复 (进不了系统): 见 README「应急恢复」' -ForegroundColor DarkGray
Write-Host ''
