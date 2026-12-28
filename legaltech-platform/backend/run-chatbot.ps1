param(
    [ValidateSet('finetuned', 'sources')][string]$Mode = 'finetuned',
    [ValidateRange(1024, 65535)][int]$Port = 8000
)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
$previousProvider = $env:LLM_PROVIDER
$previousEncoding = $env:PYTHONUTF8
try {
    $chatPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $chatPython)) {
        throw 'Chua co Python venv. Tao bang python -m venv .venv va cai requirements.lock.txt theo CHATBOT.md.'
    }
    & $chatPython -c 'import sys; assert sys.version_info >= (3, 11)'
    if ($LASTEXITCODE -ne 0) { throw 'Venv hong hoac Python qua cu. Xem CHATBOT.md de tao lai moi truong.' }
    $env:PYTHONUTF8 = '1'
    $env:LLM_PROVIDER = if ($Mode -eq 'sources') { 'demo' } else { 'finetuned' }
    Write-Host "Chatbot mode: $Mode | http://127.0.0.1:$Port/docs | Ctrl+C de dung."
    & $chatPython -m uvicorn app.main:app --host 127.0.0.1 --port $Port
    $serverExitCode = $LASTEXITCODE
} finally {
    $env:LLM_PROVIDER = $previousProvider
    $env:PYTHONUTF8 = $previousEncoding
    Pop-Location
}
exit $serverExitCode
