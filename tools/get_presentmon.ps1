# Descarga la última versión de Intel PresentMon (CLI, x64) desde su GitHub oficial a esta carpeta.
# Downloads the latest Intel PresentMon (CLI, x64) from its official GitHub into this folder.
$ErrorActionPreference = 'Stop'
$dest = $PSScriptRoot
if (Get-ChildItem -Path $dest -Filter 'PresentMon*.exe' -ErrorAction SilentlyContinue) {
    Write-Host 'PresentMon ya está en tools/ (already present).'
    exit 0
}
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$rel = Invoke-RestMethod -Uri 'https://api.github.com/repos/GameTechDev/PresentMon/releases/latest' -Headers @{ 'User-Agent' = 'GVOptimizer-setup' }
$asset = $rel.assets | Where-Object { $_.name -match '^PresentMon-[\d\.]+-x64\.exe$' } | Select-Object -First 1
if (-not $asset) { throw "No se encontró el ejecutable x64 en la release $($rel.tag_name)" }
$out = Join-Path $dest $asset.name
Write-Host "Descargando $($asset.name) ($([math]::Round($asset.size / 1MB, 1)) MB)..."
Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $out -UseBasicParsing
$sig = Get-AuthenticodeSignature $out
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Intel') {
    Remove-Item $out -Force
    throw "La firma digital no es válida o no es de Intel ($($sig.Status)). Archivo borrado."
}
Write-Host "Listo: $out (firmado por Intel)"
