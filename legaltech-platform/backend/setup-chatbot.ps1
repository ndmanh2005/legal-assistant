param(
    [string]$Python = 'python',
    [switch]$WithModel,
    [switch]$DownloadModel
)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    & $Python -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ required"'
    if ($LASTEXITCODE -ne 0) { throw 'Can Python 3.11+ hop le. Dung -Python voi duong dan Python tren may.' }
    $chatPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    if (Test-Path -LiteralPath $chatPython) {
        & $chatPython -c 'import sys; print(sys.version.split()[0])'
        if ($LASTEXITCODE -ne 0) {
            & $Python -m venv --upgrade .venv
            if ($LASTEXITCODE -ne 0) { throw 'Khong sua duoc venv cu.' }
        }
    } else {
        & $Python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Khong tao duoc venv.' }
    }
    & $chatPython -m pip install -r requirements.lock.txt
    if ($LASTEXITCODE -ne 0) { throw 'Cai thu vien backend that bai.' }
    if (-not (Test-Path -LiteralPath '.env')) {
        Copy-Item -LiteralPath '.env.example' -Destination '.env'
    }
    if ($WithModel -or $DownloadModel) {
        & $chatPython -m pip install 'torch==2.14.1' --index-url https://download.pytorch.org/whl/cpu
        if ($LASTEXITCODE -ne 0) { throw 'Cai PyTorch CPU that bai.' }
        & $chatPython -m pip install -r training/requirements.cpu.lock.txt
        if ($LASTEXITCODE -ne 0) { throw 'Cai thu vien inference that bai.' }
    }
    & $chatPython -m data.migrate
    if ($LASTEXITCODE -ne 0) { throw 'Migration that bai; khong tiep tuc ingest.' }
    & $chatPython -m data.ingest
    if ($LASTEXITCODE -ne 0) { throw 'Ingest that bai.' }
    if ($DownloadModel) {
        & $chatPython -m training.prepare_runtime
        if ($LASTEXITCODE -ne 0) { throw 'Tai model nen that bai.' }
    }
    & $chatPython -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Xung dot thu vien; can xu ly truoc khi chay.' }
    Write-Host 'Da cai dat. Chay .\run-chatbot.ps1 -Mode sources hoac -Mode finetuned.'
    Write-Host 'Neu chua co inference/model local, chay lai voi -WithModel -DownloadModel.'
} finally {
    Pop-Location
}
