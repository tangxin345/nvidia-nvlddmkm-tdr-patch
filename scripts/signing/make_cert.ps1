# make_cert.ps1 — 重建自签 CodeSigning 证书 + 导入 Root (幂等)
$ErrorActionPreference = 'Stop'
$CN = 'NvTDR ResetPatch Test'

# 已有就复用
$existing = Get-ChildItem Cert:\LocalMachine\My -EA SilentlyContinue |
            Where-Object { $_.Subject -eq "CN=$CN" -and $_.HasPrivateKey }
if ($existing) {
    Write-Host "证书已存在: $($existing.Thumbprint)" -ForegroundColor Green
} else {
    $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject "CN=$CN" `
        -CertStoreLocation Cert:\LocalMachine\My `
        -TextExtension @('2.5.29.37={text}1.3.6.1.5.5.7.3.3') `
        -KeyUsage DigitalSignature -KeyExportPolicy Exportable
    Write-Host "已建证书: $($cert.Thumbprint)" -ForegroundColor Green
}

# Root 导入 (ThirdPartyRoot 常不存在 -> try/catch)
$cer = Join-Path $env:TEMP 'NvTDR.cer'
$cert2 = Get-ChildItem Cert:\LocalMachine\My | Where-Object { $_.Subject -eq "CN=$CN" } | Select-Object -First 1
Export-Certificate -Cert $cert2 -FilePath $cer -Force | Out-Null
Write-Host "导出: $cer"

try {
    Import-Certificate -FilePath $cer -CertStoreLocation Cert:\LocalMachine\Root | Out-Null
    Write-Host "Root 导入 OK" -ForegroundColor Green
} catch {
    Write-Host "Root 导入异常 (可忽略, Root 单独足够): $($_.Exception.Message)" -ForegroundColor Yellow
}

Write-Host "`n--- 验证 ---"
Get-ChildItem Cert:\LocalMachine\My | Where-Object { $_.Subject -eq "CN=$CN" } |
    ForEach-Object { "My  : $($_.Subject) | $($_.Thumbprint) | PrivKey=$($_.HasPrivateKey)" }
Get-ChildItem Cert:\LocalMachine\Root | Where-Object { $_.Subject -eq "CN=$CN" } |
    ForEach-Object { "Root: $($_.Subject) | $($_.Thumbprint)" }
