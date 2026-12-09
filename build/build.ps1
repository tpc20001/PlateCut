# PlateCut - one-click build + install (same pattern as VideoSift / TikLive Monitor)
# Builds the launcher EXE (onedir), runs a quick self-test, installs to Desktop\PlateCut, creates a shortcut, starts it.
param(
    [string]$InstallDir = (Join-Path ([Environment]::GetFolderPath('Desktop')) 'PlateCut'),
    [switch]$NoStart
)
$ErrorActionPreference = 'Stop'
$env:PYTHONIOENCODING = 'utf-8'
function Rest($a) { if ($a.Count -gt 1) { return $a[1..($a.Count-1)] } else { return @() } }
$kit = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$buildDir = Join-Path $kit 'build'
$appSrc = Join-Path $kit 'app'
$icon = Join-Path $kit 'PlateCut.ico'
function Step($t) { Write-Host ''; Write-Host "== $t" -ForegroundColor Cyan }

Step '[1/6] Python'
function Get-Py {
    foreach ($c in @(@('py','-3.12'),@('py','-3.11'),@('py','-3.13'),@('py','-3.10'),@('python'))) {
        try {
            $ra = Rest $c
            $v = (& $c[0] @ra -c "import sys;print(f'{sys.version_info[0]}.{sys.version_info[1]}')" 2>$null)
            if ($v -match '^3\.(10|11|12|13)$') { return ,$c }
        } catch {}
    }
    $cand = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'
    if (Test-Path $cand) { return ,@($cand) }
    return $null
}
$py = Get-Py
if (-not $py) {
    Write-Host 'Python 3.10-3.13 not found, installing Python 3.11.9 (per-user)...' -ForegroundColor Yellow
    $inst = Join-Path $env:TEMP 'python-3.11.9-amd64.exe'
    Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe' -OutFile $inst -UseBasicParsing
    Start-Process -FilePath $inst -ArgumentList '/quiet InstallAllUsers=0 PrependPath=0 Include_test=0' -Wait
    $py = Get-Py
    if (-not $py) { throw 'Python install finished but Python was not found.' }
}
Write-Host ('Using: ' + ($py -join ' ')) -ForegroundColor Green

Step '[2/6] Build environment'
$envDir = Join-Path $env:LOCALAPPDATA 'PlateCutBuilder\launcher-v1'
$venvPy = Join-Path $envDir '.venv\Scripts\python.exe'
New-Item -ItemType Directory -Force -Path $envDir | Out-Null
if (-not (Test-Path $venvPy)) {
    $ra = Rest $py
    & $py[0] @ra -m venv (Join-Path $envDir '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'venv creation failed' }
}
& $venvPy -m pip install --disable-pip-version-check -q --upgrade pip
& $venvPy -m pip install --disable-pip-version-check -q "PySide6-Essentials>=6.8,<7" pyinstaller
if ($LASTEXITCODE -ne 0) { throw 'package install failed' }

Step '[3/6] Check program files + self-test'
& $venvPy -c "import py_compile,sys,pathlib; [py_compile.compile(str(f), doraise=True) for f in pathlib.Path(sys.argv[1]).glob('*.py')]; print('all program files OK')" $appSrc
if ($LASTEXITCODE -ne 0) { throw 'Program files are broken (compile failed) - nothing was installed.' }
& $venvPy (Join-Path $buildDir 'selftest.py') $appSrc (Join-Path $kit 'tests')
if ($LASTEXITCODE -ne 0) { throw 'SELFTEST failed - nothing was installed. See the messages above.' }

Step '[4/6] Build launcher EXE'
$work = Join-Path $envDir 'work'
if (Test-Path $work) { Remove-Item $work -Recurse -Force }
New-Item -ItemType Directory -Force -Path $work | Out-Null
& $venvPy -m PyInstaller --noconfirm --clean --onedir --windowed --name PlateCut --icon $icon `
    --paths $buildDir --distpath (Join-Path $work 'dist') --workpath (Join-Path $work 'build') --specpath $work `
    --hidden-import _deps (Join-Path $buildDir 'launcher.py')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed' }
$dist = Join-Path $work 'dist\PlateCut'
if (-not (Test-Path (Join-Path $dist 'PlateCut.exe'))) { throw 'EXE was not created' }

Step ('[5/6] Install to ' + $InstallDir)
if (Get-Process -Name 'PlateCut' -ErrorAction SilentlyContinue) {
    Write-Host 'PlateCut is running - asking it to exit...' -ForegroundColor Yellow
    try { Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8481/api/quit' -TimeoutSec 5 | Out-Null } catch {}
    Start-Sleep -Seconds 3
    if (Get-Process -Name 'PlateCut' -ErrorAction SilentlyContinue) { throw 'PlateCut is still running. Exit it from the tray icon (right-click -> 結束), then run this again.' }
}
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
foreach ($d in @('_internal')) { $t = Join-Path $InstallDir $d; if (Test-Path $t) { Remove-Item $t -Recurse -Force } }
Copy-Item (Join-Path $dist '*') $InstallDir -Recurse -Force
$appDst = Join-Path $InstallDir 'app'
if (Test-Path $appDst) {
    $bk = Join-Path $InstallDir ('app_backup\' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '_before_install')
    New-Item -ItemType Directory -Force -Path $bk | Out-Null
    Copy-Item (Join-Path $appDst '*') $bk -Recurse -Force
    Remove-Item $appDst -Recurse -Force
}
Copy-Item $appSrc $appDst -Recurse -Force
Get-ChildItem $appDst -Directory -Filter '__pycache__' -Recurse | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item $icon $InstallDir -Force
foreach ($d in @('UPDATE','LOG','Data','NC輸出','NC收件')) { New-Item -ItemType Directory -Force -Path (Join-Path $InstallDir $d) | Out-Null }

Step '[6/6] Desktop shortcut'
$lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'PlateCut.lnk'
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($lnk); $sc.TargetPath = (Join-Path $InstallDir 'PlateCut.exe'); $sc.WorkingDirectory = $InstallDir; $sc.IconLocation = (Join-Path $InstallDir 'PlateCut.ico'); $sc.Save()

Write-Host ''
Write-Host ('Installed: ' + $InstallDir) -ForegroundColor Green
if (-not $NoStart) {
    Write-Host 'Starting PlateCut...' -ForegroundColor Green
    Start-Process -FilePath (Join-Path $InstallDir 'PlateCut.exe') -WorkingDirectory $InstallDir
}
Write-Host 'Start it from the desktop shortcut "PlateCut". Updates: 設定 -> 版本與更新 -> 選更新檔 (PC_V....zip), or put it into the UPDATE folder and start again.' -ForegroundColor Green
