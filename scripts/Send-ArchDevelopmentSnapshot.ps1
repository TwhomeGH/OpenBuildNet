#Requires -Version 5.1

<#
.SYNOPSIS
從 Windows 將目前的 OpenBuildNet 開發檔案傳送至 Arch 節點。

.DESCRIPTION
封裝程式、Testing、Schema、範例及契約依賴清單，透過 SCP 傳送到 SSH 帳號的家目錄。
每次使用獨立的遠端目錄。預設會重建 Docker 映像並執行單節點驗收。
封裝內容保留在專案 data/runs/<UTC>-worker-bundle/，內含 version.json，供部署後比對版本。

.PARAMETER SshHost
Windows SSH 設定中的主機別名，或 user@host。預設為 build-arch。

.PARAMETER UploadOnly
上傳並解包，略過 Docker 建置和測試。

.PARAMETER PackageOnly
只在本機產生 data/runs 的封裝批次，不連線遠端。

.EXAMPLE
.\scripts\Send-ArchDevelopmentSnapshot.ps1 -UploadOnly
#>
[CmdletBinding()]
param(
    [ValidatePattern('\A(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]*@)?[a-zA-Z0-9_][a-zA-Z0-9_.-]*\z')]
    [string]$SshHost = 'build-arch',

    [switch]$UploadOnly,

    [switch]$PackageOnly
)

$ErrorActionPreference = 'Stop'
foreach ($tool in 'tar.exe', 'scp.exe', 'ssh.exe') {
    Get-Command -Name $tool -CommandType Application | Out-Null
}

$root = Split-Path -Parent $PSScriptRoot
$snapshot = 'openbuildnet-' + [guid]::NewGuid().ToString('N')
$stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
$bundle = Join-Path $root "data/runs/$stamp-worker-bundle"
$payload = Join-Path $bundle 'payload'
$archiveName = "$snapshot.tar.gz"
$archivePath = Join-Path $bundle $archiveName

New-Item -ItemType Directory -Force -Path $payload | Out-Null
foreach ($item in 'scripts', 'docker', 'examples', 'schemas', 'Testing', 'requirements-contracts.txt') {
    Copy-Item -LiteralPath (Join-Path $root $item) -Destination $payload -Recurse
}

$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { $python = 'python' }
& $python -B (Join-Path $root 'scripts/version_info.py') --write $payload
if ($LASTEXITCODE -ne 0) {
    throw "版本檔產生失敗（退出碼 $LASTEXITCODE）。"
}

Write-Host "正在封裝至 $archivePath"
& tar.exe -czf $archivePath -C $payload .
if ($LASTEXITCODE -ne 0) {
    throw "封裝失敗（退出碼 $LASTEXITCODE）。"
}

if ($PackageOnly) {
    Write-Host "已完成封裝：$bundle"
    return
}

Write-Host "正在上傳至 $SshHost"
& scp.exe $archivePath "${SshHost}:$archiveName"
if ($LASTEXITCODE -ne 0) {
    throw "上傳失敗（退出碼 $LASTEXITCODE）。"
}

# 目錄與檔名由本機產生，只含 ASCII 字母、數字、連字號及句點。
$remoteCommand = "umask 077 && mkdir $snapshot && tar -xzf $archiveName -C $snapshot && cd $snapshot && pwd"
if (-not $UploadOnly) {
    $remoteCommand += ' && docker build -t openbuildnet-dev:v0.1 docker/dev && python -B Testing/run_tests.py --suite integration'
}

& ssh.exe $SshHost $remoteCommand
if ($LASTEXITCODE -ne 0) {
    throw "遠端作業失敗（退出碼 $LASTEXITCODE）。請查看上方輸出。"
}
