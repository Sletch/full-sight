# Builds Full Sight's release files in dist\:
#   FullSightSetup.exe  the installer (Inno Setup 6)
#   FullSight.zip       the same files for the copy-paste setup, for PCs that block unknown installers
#   setup.ps1           the copy-paste setup itself (irm .../setup.ps1 | iex)
#
#   .\installer\build.ps1 -PythonZip python-3.13.3-embed-amd64.zip -Psutil <site-packages>\psutil [-SignTool "<command>"]
# PythonZip: python.org's "Windows embeddable package (64-bit)". Psutil: the psutil folder from any 64-bit Python 3
# that has it (pip install psutil). Inno Setup 6: https://jrsoftware.org/isinfo.php
# SignTool (once there is a code-signing certificate): a signing command with $f where the file goes, for example
#   -SignTool 'signtool.exe sign /fd sha256 /tr http://timestamp.digicert.com /td sha256 /a $f'
# Every unsigned program file in the bundle is signed with it, then the installer and its uninstaller.
param(
    [Parameter(Mandatory)] [string]$PythonZip,
    [Parameter(Mandatory)] [string]$Psutil,
    [string]$Iscc = (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'),
    [string]$SignTool = ''
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$stage = Join-Path $repo 'build\stage'
$dist = Join-Path $repo 'dist'
if (-not (Test-Path $Iscc)) { $Iscc = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe' }

# 1. Only committed files (git archive), so nothing local - data, logs, notes - can slip in.
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory $stage, $dist -Force | Out-Null
$zip = Join-Path $repo 'build\source.zip'
git -C $repo archive --format=zip -o $zip HEAD
if ($LASTEXITCODE) { throw 'git archive failed' }
Expand-Archive $zip $stage
Remove-Item $zip
'tests', 'docs', '.gitattributes', '.gitignore', 'installer\FullSight.iss', 'installer\build.ps1', 'installer\setup.ps1', 'installer\brand' |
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

# 5. Sign what isn't signed yet (Python's own files already carry the Python Software Foundation's signature).
$sign = { param($file) $cmd = $SignTool.Replace('$f', "`"$file`""); cmd.exe /d /c $cmd; if ($LASTEXITCODE) { throw "signing failed: $file" } }
if ($SignTool) {
    Get-ChildItem $stage -Recurse -File -Include *.exe, *.dll, *.pyd, *.ps1 |
        Where-Object { (Get-AuthenticodeSignature $_.FullName).Status -ne 'Valid' } | ForEach-Object { & $sign $_.FullName }
}

# 6. The copy-paste setup's files: the bundle zipped (Windows' own tar, forward slashes), and setup.ps1.
$fsZip = Join-Path $dist 'FullSight.zip'
Remove-Item $fsZip -ErrorAction SilentlyContinue
$top = @(Get-ChildItem $stage -Force | ForEach-Object Name)
tar.exe -a -c -f $fsZip -C $stage @top
if ($LASTEXITCODE) { throw 'zipping FullSight.zip failed' }
Copy-Item (Join-Path $PSScriptRoot 'setup.ps1') (Join-Path $dist 'setup.ps1') -Force
if ($SignTool) { & $sign (Join-Path $dist 'setup.ps1') }

# 7. The installer's terms page: TERMS.md as plain text, then the MIT License. Both are wrapped for an editor, so each
#    paragraph and list item is joined back into one line and the installer's box wraps it.
function Join-Paragraphs([string]$text) {
    $out = [System.Collections.Generic.List[string]]::new()
    foreach ($line in ($text -replace "`r", '') -split "`n") {
        if ($out.Count -and $out[$out.Count - 1].Trim() -and $line.Trim() -and $line -notmatch '^\s*- ') { $out[$out.Count - 1] += ' ' + $line.Trim() }
        else { $out.Add($line.TrimEnd()) }
    }
    ($out -join "`r`n").Trim()
}
$md = (Get-Content (Join-Path $repo 'TERMS.md') -Raw) -replace '(?m)^#+\s*', '' -replace '\*\*', '' -replace '`', '' -replace '\[([^\]]+)\]\([^)]+\)', '$1'
$terms = (Join-Paragraphs $md) + "`r`n`r`n`r`n" + (Join-Paragraphs (Get-Content (Join-Path $repo 'LICENSE') -Raw)) + "`r`n"
Set-Content (Join-Path $repo 'build\terms.txt') $terms -Encoding UTF8

# 8. Pack it, stamped with the engine's version.
$isccArgs = @('/Q', "/DAppVersion=$version")
if ($SignTool) { $isccArgs += "/Sfs=$SignTool", '/DSign' }
& $Iscc @isccArgs (Join-Path $PSScriptRoot 'FullSight.iss')
if ($LASTEXITCODE) { throw 'Inno Setup failed' }
$exe = Join-Path $dist 'FullSightSetup.exe'
"Built Full Sight $version in $dist"
foreach ($f in $exe, $fsZip, (Join-Path $dist 'setup.ps1')) { "SHA256 $((Get-FileHash $f -Algorithm SHA256).Hash)  $(Split-Path $f -Leaf)" }
