#Requires -Version 5.1

<#
.SYNOPSIS
驗證單節點 Docker 基線的成功、失敗、逾時或隔離案例。

.DESCRIPTION
使用本機開發映像建立獨立容器，核對日誌、退出碼與產物。
此腳本保留可逐項執行的基線驗收；完整 Python 測試由 Testing/run_tests.py 管理。

.PARAMETER Image
已建置的本機 Docker 映像標籤。

.PARAMETER OutputRoot
輸出批次的上層目錄。預設為專案 data/runs，保留供事後追查；
自動測試會指定暫存目錄，結束後由測試清除。

.PARAMETER TestFailure
驗證命令以退出碼 7 結束。

.PARAMETER TestTimeout
驗證等待期限後能停止容器並保留日誌。

.PARAMETER TestIsolation
驗證主機測試檔、Docker socket 與外部網路介面的隔離。

.EXAMPLE
pwsh -File Testing/integration/Test-SingleNodeDocker.ps1 -TestIsolation
#>
param(
    [string]$Image = 'openbuildnet-dev:v0.1',
    [string]$OutputRoot = '',
    [switch]$TestFailure,
    [switch]$TestTimeout,
    [switch]$TestIsolation
)

$ErrorActionPreference = 'Stop'
if (@($TestFailure, $TestTimeout, $TestIsolation).Where({ $_ }).Count -gt 1) { throw 'Choose one test case.' }
$taskId = [Guid]::NewGuid().ToString('N')
$container = "openbuildnet-smoke-$taskId"
if (-not $OutputRoot) {
    $OutputRoot = Join-Path (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path 'data/runs'
}
$case = if ($TestFailure) { 'failure' } elseif ($TestTimeout) { 'timeout' } elseif ($TestIsolation) { 'isolation' } else { 'success' }
$stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
$output = New-Item -ItemType Directory -Force -Path (Join-Path $OutputRoot "$stamp-single-node-$case-$($taskId.Substring(0, 8))")

docker info --format '{{.OSType}}' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Cannot connect to the Docker engine.' }

$expectedExitCode = 0
$command = 'cat /tmp/input.txt > /tmp/result.txt && echo build-complete'
if ($TestFailure) {
    $expectedExitCode = 7
    $command = 'echo build-failed >&2; exit 7'
}

if ($TestTimeout) {
    $command = 'echo build-started; sleep 60'
}

if ($TestIsolation) {
    $sentinel = "host-only-$taskId"
    Set-Content -LiteralPath (Join-Path $output.FullName $sentinel) -Value 'host only'
    $command = 'test ! -e /tmp/{0} && test ! -e /run/docker.sock && test "$(ls /sys/class/net)" = lo && echo isolation-ok' -f $sentinel
}
try {
    docker create --pull never --name $container --network none --memory 128m --cpus 1 --pids-limit 32 $Image sh -c $command
    if ($LASTEXITCODE -ne 0) { throw "Container creation failed. Ensure the local image exists: $Image" }

    $isolation = docker inspect --format '{{.HostConfig.NetworkMode}} {{.HostConfig.Privileged}} {{len .Mounts}}' $container
    if ($LASTEXITCODE -ne 0 -or $isolation -ne 'none false 0') {
        throw "Expected no network, no privileged mode and no mounts. Docker reported: $isolation"
    }

    Set-Content -LiteralPath (Join-Path $output.FullName 'input.txt') -Value 'OpenBuildNet smoke test' -Encoding ascii
    docker cp (Join-Path $output.FullName 'input.txt') "${container}:/tmp/input.txt"
    if ($LASTEXITCODE -ne 0) { throw 'Input transfer failed.' }

    $logPath = Join-Path $output.FullName 'build.log'
    if ($TestTimeout) {
        docker start $container | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Container start failed.' }

        Start-Sleep -Seconds 3
        $running = docker inspect --format '{{.State.Running}}' $container
        if ($LASTEXITCODE -ne 0 -or $running -ne 'true') {
            throw 'Expected the container to still be running at the deadline.'
        }

        docker kill $container | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Container stop failed.' }

        $running = docker inspect --format '{{.State.Running}}' $container
        if ($LASTEXITCODE -ne 0 -or $running -ne 'false') { throw 'Container did not stop.' }

        docker logs $container | Set-Content -LiteralPath $logPath
        if ($LASTEXITCODE -ne 0 -or -not (Select-String -LiteralPath $logPath -SimpleMatch 'build-started' -Quiet)) {
            throw "Startup message missing from $logPath"
        }
        [pscustomobject]@{ TaskId = $taskId; Status = 'timed_out'; OutputDirectory = $output.FullName }
        return
    }

    $PSNativeCommandUseErrorActionPreference = $false
    docker start --attach $container 2>&1 | Set-Content -LiteralPath $logPath
    $attachExitCode = $LASTEXITCODE
    $exitCode = docker inspect --format '{{.State.ExitCode}}' $container
    if ($LASTEXITCODE -ne 0 -or $exitCode -ne "$expectedExitCode" -or $attachExitCode -ne $expectedExitCode) {
        throw "Expected exit code $expectedExitCode. Container: $exitCode. Docker attach: $attachExitCode. Output: $output"
    }

    if ($TestFailure) {
        if (-not (Select-String -LiteralPath $logPath -SimpleMatch 'build-failed' -Quiet)) {
            throw "Failure message missing from $logPath"
        }
        [pscustomobject]@{ TaskId = $taskId; ExitCode = [int]$exitCode; OutputDirectory = $output.FullName }
        return
    }

    if ($TestIsolation) {
        if (-not (Select-String -LiteralPath $logPath -SimpleMatch 'isolation-ok' -Quiet)) {
            throw "Isolation confirmation missing from $logPath"
        }
        [pscustomobject]@{ TaskId = $taskId; Status = 'isolation_verified'; OutputDirectory = $output.FullName }
        return
    }

    docker cp "${container}:/tmp/result.txt" (Join-Path $output.FullName 'result.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Artifact collection failed.' }
    if ((Get-Content -LiteralPath (Join-Path $output.FullName 'result.txt')) -ne 'OpenBuildNet smoke test') {
        throw 'Artifact contents did not match the input.'
    }

    [pscustomobject]@{ TaskId = $taskId; ExitCode = [int]$exitCode; OutputDirectory = $output.FullName }
}
finally {
    docker rm -f $container | Out-Null
}
