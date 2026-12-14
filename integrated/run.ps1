$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Test-Path .venv\Scripts\python.exe)) { throw 'setup.ps1을 먼저 실행하세요.' }
& .\.venv\Scripts\python.exe -m uvicorn pillcare.main:app --host 127.0.0.1 --port 8000 --no-access-log
