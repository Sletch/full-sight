# Builds dist\FullSightSetup.exe: the committed files, an embedded Python and psutil, packed by Inno Setup 6.
#   .\installer\build.ps1 -PythonZip python-3.13.3-embed-amd64.zip -Psutil <site-packages>\psutil
# PythonZip: python.org's "Windows embeddable package (64-bit)". Psutil: the psutil folder from any 64-bit
# Python 3 that has it (pip install psutil). Inno Setup 6: https://jrsoftware.org/isinfo.php
param(
    [Parameter(Mandatory)] [string]$PythonZip,
    [Parameter(Mandatory)] [string]$Psutil,
    [string]$Iscc = (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe')
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$stage = Join-Path $repo 'build\stage'
if (-not (Test-Path $Iscc)) { $Iscc = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe' }

# 1. Only committed files (git archive), so nothing local - data, logs, notes - can slip in.
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory $stage -Force | Out-Null
$zip = Join-Path $repo 'build\source.zip'
git -C $repo archive --format=zip -o $zip HEAD
if ($LASTEXITCODE) { throw 'git archive failed' }
Expand-Archive $zip $stage
Remove-Item $zip
'tests', '.gitattributes', '.gitignore', 'installer\FullSight.iss', 'installer\build.ps1' |
    ForEach-Object { Remove-Item (Join-Path $stage $_) -Recurse -Force -ErrorAction SilentlyContinue }
$version = (Select-String -Path (Join-Path $stage 'engine\collector.py') -Pattern '^VERSION = "([^"]+)"').Matches[0].Groups[1].Value

# 2. Embedded Python. Its ._pth file fixes the import path, so add the app folder ('..') to it.
$py = Join-Path $stage 'python'
Expand-Archive $PythonZip $py
$pth = Get-ChildItem $py -Filter 'python3*._pth' | Select-Object -First 1
Add-Content $pth.FullName '..'

# 3. psutil (and its licence) next to python.exe: embedded Python has no site-packages.
Copy-Item $Psutil (Join-Path $py 'psutil') -Recurse
Get-ChildItem (Split-Path $Psutil) -Directory -Filter 'psutil-*.dist-info' | Copy-Item -Destination $py -Recurse
@(Get-ChildItem $stage -Recurse -Directory -Force | Where-Object { $_.Name -eq '__pycache__' -or $_.FullName -like '*\psutil\tests' }) |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

# 4. Smoke tests: the bundled Python imports psutil and the engine, then the real server answers /api/health.
& (Join-Path $py 'python.exe') -B -c "import psutil, engine.collector as c; print('bundle OK: Full Sight', c.VERSION, '| psutil', psutil.__version__)"
if ($LASTEXITCODE) { throw 'import smoke test failed' }
$tmp = Join-Path $env:TEMP "fullsight-smoke-$PID"
$p = Start-Process (Join-Path $py 'python.exe') -ArgumentList '-B', 'server.py', '--no-browser', '--port', '1991', '--data', "`"$tmp`"" `
    -WorkingDirectory $stage -WindowStyle Hidden -PassThru
try {
    # Only the default port writes url.txt (a test copy must never take over FullSight.bat), so ask the ports
    # a test copy can end up on.
    $health = $null
    for ($i = 0; $i -lt 60 -and -not $health; $i++) {
        Start-Sleep -Milliseconds 500
        foreach ($port in 1991..2003) {
            try {
                $h = Invoke-RestMethod "http://127.0.0.1:$port/api/health" -TimeoutSec 1
                if ($h.app -eq 'fullsight' -and $h.version -eq $version) { $health = $h; break }
            } catch { }
        }
    }
    if (-not $health -or $health.version -ne $version) { throw "server smoke test failed: $($health | ConvertTo-Json -Compress)" }
    "server OK: $($health | ConvertTo-Json -Compress)"
}
finally {
    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 800
    Remove-Item $tmp, (Join-Path $stage 'data') -Recurse -Force -ErrorAction SilentlyContinue
    @(Get-ChildItem $stage -Recurse -Directory -Force | Where-Object Name -eq '__pycache__') | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
}

# 5. Pack it, stamped with the engine's version.
& $Iscc /Q "/DAppVersion=$version" (Join-Path $PSScriptRoot 'FullSight.iss')
if ($LASTEXITCODE) { throw 'Inno Setup failed' }
$exe = Join-Path $repo 'dist\FullSightSetup.exe'
"Built $exe (Full Sight $version)"
"SHA256 $((Get-FileHash $exe -Algorithm SHA256).Hash)"
