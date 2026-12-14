$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Test-Path .venv\Scripts\python.exe)) { python -m venv .venv; if ($LASTEXITCODE -ne 0) { throw 'Python 가상환경 생성 실패' } }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw '의존성 설치 실패' }
if (!(Test-Path .env)) { Copy-Item .env.example .env }
Write-Host '설치 완료. README.md에 따라 데이터 적재 후 run.ps1을 실행하세요.'
