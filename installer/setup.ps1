# Full Sight copy-paste setup: for PCs where Windows blocks installers it doesn't know (Smart App Control), or if you'd
# rather not run one. Paste this line into PowerShell (Start > type PowerShell > Enter). It needs no admin:
#
#   irm https://github.com/Sletch/full-sight/releases/latest/download/setup.ps1 | iex
#
# It downloads FullSight.zip from the same release (Full Sight plus its own copy of Python), unpacks it into
# %LOCALAPPDATA%\Programs\Full Sight, then adds a Start-menu shortcut and a Settings > Apps entry and opens Full Sight.
# Running it again updates Full Sight and keeps your data. Uninstall it from Settings > Apps, like any app.
# It uses only Windows' own curl and tar and Full Sight's own Python, so it also works where Windows keeps PowerShell
# in Constrained Language mode.
& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    $app = Join-Path $env:LOCALAPPDATA 'Programs\Full Sight'
    $url = 'https://github.com/Sletch/full-sight/releases/latest/download/FullSight.zip'
    $more = @()
    if ($env:FULLSIGHT_ZIP_URL) { $url = $env:FULLSIGHT_ZIP_URL }  # a build before it's released (tests)
    if ($env:FULLSIGHT_DIR) { $app = $env:FULLSIGHT_DIR; $more = @('--no-open', '--name', 'Full Sight TEST') }
    $zip = Join-Path $env:TEMP "FullSight-$PID.zip"

    Write-Host ''
    Write-Host '  FULL SIGHT setup  (by Sletcher Systems)' -ForegroundColor Cyan
    Write-Host "  Installing into $app"
    if (-not (Get-Command curl.exe -ErrorAction SilentlyContinue) -or -not (Get-Command tar.exe -ErrorAction SilentlyContinue)) {
        Write-Host '  This needs Windows 10 version 1803 or later (it uses Windows'' own curl and tar).' -ForegroundColor Red
        return
    }

    # 1. An update: stop the copy that runs from here, so its files can be replaced. Only this copy - the engine
    #    writes data\url.txt, and an installed or developer copy elsewhere keeps running.
    $urlTxt = Join-Path $app 'data\url.txt'
    if (Test-Path $urlTxt) {
        try {
            $u = (Get-Content $urlTxt -Raw).Trim().TrimEnd('/')
            $page = (Invoke-WebRequest "$u/" -UseBasicParsing -TimeoutSec 3).Content
            if ($page -match 'FS_TOKEN = "([^"]+)"') {
                Invoke-RestMethod "$u/api/action" -Method Post -ContentType 'application/json' -Headers @{ 'X-FS-Token' = $matches[1] } `
                    -Body '{"action":"shutdown"}' -TimeoutSec 5 | Out-Null
                Write-Host '  Stopped the running Full Sight to update it.'
                Start-Sleep -Seconds 3
            }
        } catch { }
    }
    Get-Process python, pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$app\*" } |
        Stop-Process -Force -ErrorAction SilentlyContinue

    # 2. Download, with Windows' own curl (about 11 MB).
    Write-Host '  Downloading Full Sight...'
    curl.exe -fsSL --retry 2 -o $zip $url
    if ($LASTEXITCODE) { Write-Host "  The download failed (curl exit $LASTEXITCODE). Check your connection and paste the line again." -ForegroundColor Red; return }

    # 3. Replace the program files. data\ stays: your undo journal, backups and settings.
    if (Test-Path $app) {
        try {
            Get-ChildItem -LiteralPath $app -Force | Where-Object { $_.Name -ne 'data' } | Remove-Item -Recurse -Force
        } catch {
            Write-Host '  Full Sight is still running from this folder. Stop it with its power button, then paste the line again.' -ForegroundColor Red
            Remove-Item $zip -ErrorAction SilentlyContinue
            return
        }
    }
    New-Item -ItemType Directory -Force -Path $app | Out-Null
    tar.exe -xf $zip -C $app
    $code = $LASTEXITCODE
    Remove-Item $zip -ErrorAction SilentlyContinue
    if ($code) { Write-Host "  Unpacking failed (tar exit $code)." -ForegroundColor Red; return }

    # 4. Shortcut, Settings > Apps entry, then open it: Full Sight's own Python does these.
    & (Join-Path $app 'python\python.exe') -B (Join-Path $app 'installer\setup.py') @more
    if ($LASTEXITCODE) { Write-Host '  Setup could not finish (see the message above).' -ForegroundColor Red; return }
    Write-Host ''
    Write-Host '  Done. Next time, open Full Sight from the Start menu.' -ForegroundColor Green
    Write-Host ''
}
