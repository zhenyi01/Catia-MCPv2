$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$runtimeRoot = Join-Path $env:LOCALAPPDATA 'CatiaAgentMCPv2'
$tempRoot = Join-Path $runtimeRoot 'com-temp'
$logRoot = Join-Path $runtimeRoot 'logs'
$listener = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue
if ($listener) {
    throw "Port 8765 is already in use by PID $($listener.OwningProcess). Verify the running server before starting another."
}
New-Item -ItemType Directory -Path $tempRoot,$logRoot -Force | Out-Null
$oldTemp = $env:TEMP
$oldTmp = $env:TMP
try {
    $env:TEMP = $tempRoot
    $env:TMP = $tempRoot
    $process = Start-Process -FilePath (Join-Path $projectRoot '.venv\Scripts\python.exe') `
        -ArgumentList @('-m', 'catia_agent_mcpv2', '--config', ('"' + (Join-Path $projectRoot 'config\catia-v5-v2.toml') + '"'), '--transport', 'streamable-http') `
        -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logRoot 'http.stdout.log') `
        -RedirectStandardError (Join-Path $logRoot 'http.stderr.log')
    Write-Output "Started CATIA MCPv2 PID $($process.Id); endpoint http://127.0.0.1:8765/mcp"
} finally {
    $env:TEMP = $oldTemp
    $env:TMP = $oldTmp
}
