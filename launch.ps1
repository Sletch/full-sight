# FULL SIGHT launcher - FullSight.bat runs this hidden.
#  1. Starts the engine with no window of its own (pythonw.exe), as admin: Windows shows one Yes/No prompt.
#     Click No and it still starts, in LIMITED mode (no packet radar, some system details hidden).
#  2. Opens the dashboard as an app window in your default browser (never elevated). While the engine runs, its eye
#     sits in the tray by the clock: close the window and Full Sight carries on there (unless its tray menu says to
#     stop with the window, and then it stops a minute later). Stop it with the power button or the eye's menu.
# Problems? The engine writes everything to data\engine.log.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$port = 1984
$server = Join-Path $root 'server.py'
# data\ next to Full Sight. An installed copy started without admin (LIMITED) uses a per-user folder instead.
$dataDirs = @((Join-Path $root 'data'), (Join-Path $env:LOCALAPPDATA 'Full Sight\data'))
$urlFiles = $dataDirs | ForEach-Object { Join-Path $_ 'url.txt' }

function Show-Message([string]$text, [int]$icon = 0x30) {
    try { (New-Object -ComObject WScript.Shell).Popup($text, 0, 'Full Sight', $icon) | Out-Null }
    catch {
        # Where Windows keeps PowerShell in Constrained Language mode (App Control, Smart App Control) there are no
        # message boxes, so the message opens in Notepad instead.
        $f = Join-Path $env:TEMP 'Full Sight - message.txt'
        Set-Content -Path $f -Value $text -ErrorAction SilentlyContinue
        Start-Process notepad.exe -ArgumentList "`"$f`"" -ErrorAction SilentlyContinue
    }
}

function Find-Python {
    # pythonw.exe = Python without a console window. Looks in order: the copy an installer bundles (python\ next to
    # this script), python on PATH, then any Python Windows has registered. Falls back to python.exe (a minimised
    # console) or pyw.exe.
    $list = @(Join-Path $root 'python\pythonw.exe')
    foreach ($n in 'python.exe', 'python3.exe') {
        Get-Command $n -All -ErrorAction SilentlyContinue | ForEach-Object { $list += $_.Source }
    }
    foreach ($h in 'HKCU:', 'HKLM:') {
        Get-ChildItem "$h\Software\Python\PythonCore" -ErrorAction SilentlyContinue | Sort-Object PSChildName -Descending | ForEach-Object {
            $ip = Get-ItemProperty (Join-Path $_.PSPath 'InstallPath') -ErrorAction SilentlyContinue
            if ($ip -and $ip.'(default)') { $list += (Join-Path $ip.'(default)' 'python.exe') }
        }
    }
    foreach ($p in $list) {
        if (-not $p -or $p -like '*\WindowsApps\*' -or -not (Test-Path $p)) { continue }  # skip the Store stub
        $w = Join-Path (Split-Path $p) 'pythonw.exe'
        if (Test-Path $w) { return $w }
        return $p
    }
    $c = Get-Command pyw.exe -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    return $null
}

function Get-BrowserExe {
    # The browser Windows opens web links with (Settings > Apps > Default apps). Newer Windows 11 keeps it under
    # UserChoiceLatest and can leave an older pick behind in UserChoice, so Latest wins (engine\desktop.py does the same).
    try {
        $assoc = 'HKCU:\Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https'
        $progId = (Get-ItemProperty "$assoc\UserChoiceLatest\ProgId" -ErrorAction SilentlyContinue).ProgId
        if (-not $progId) { $progId = (Get-ItemProperty "$assoc\UserChoice").ProgId }
        $cmd = (Get-ItemProperty "Registry::HKEY_CLASSES_ROOT\$progId\shell\open\command").'(default)'  # cmdlets only: Constrained Language mode allows these
        if ($cmd -match '^\s*"([^"]+)"' -or $cmd -match '^\s*(\S+)') { if (Test-Path $matches[1]) { return $matches[1] } }
    } catch { }
    return $null
}

function Open-Dashboard([string]$url) {
    $exe = Get-BrowserExe
    # Chromium-based browsers can show Full Sight as its own app window (no tabs, no address bar).
    # Others (Firefox...) get a normal tab. Your default browser only - never a browser you don't use.
    if ($exe -and ((Split-Path $exe -Leaf) -in 'chrome.exe', 'msedge.exe', 'brave.exe', 'vivaldi.exe', 'chromium.exe')) {
        Start-Process -FilePath $exe -ArgumentList "--app=$url", '--window-size=1680,1000'
    } else {
        Start-Process $url
    }
}

function Test-Running([string]$url) {
    try { return (Invoke-RestMethod "$($url.TrimEnd('/'))/api/health" -TimeoutSec 2).app -eq 'fullsight' } catch { return $false }
}

try {
    # Already running? Just open the window.
    $known = @("http://127.0.0.1:$port/")
    foreach ($f in $urlFiles) { if (Test-Path $f) { $known = @((Get-Content $f -Raw).Trim()) + $known } }
    foreach ($u in $known) { if ($u -and (Test-Running $u)) { Open-Dashboard $u; exit 0 } }

    $py = Find-Python
    if (-not $py) {
        Show-Message "Python 3 was not found.`n`nInstall it from python.org (tick 'Add to PATH'), then in a terminal run:`n    pip install psutil`nand double-click FullSight.bat again." 0x10
        exit 1
    }
    $urlFiles | ForEach-Object { Remove-Item $_ -ErrorAction SilentlyContinue }
    $pyArgs = @("`"$server`"", '--no-browser', '--auto-exit', '60')
    $style = if ((Split-Path $py -Leaf) -like 'pythonw*' -or (Split-Path $py -Leaf) -eq 'pyw.exe') { 'Normal' } else { 'Minimized' }
    try {
        Start-Process -FilePath $py -ArgumentList $pyArgs -WorkingDirectory $root -Verb RunAs -WindowStyle $style
    } catch {
        # "No" on the Windows prompt: start anyway, in LIMITED mode.
        Start-Process -FilePath $py -ArgumentList $pyArgs -WorkingDirectory $root -WindowStyle $style
    }
    # Wait for the new engine to answer (a url.txt left over in a folder we can't write to is skipped).
    $found = $null
    for ($i = 0; $i -lt 120 -and -not $found; $i++) {
        foreach ($f in $urlFiles) { if (-not $found -and (Test-Path $f)) { $u = (Get-Content $f -Raw).Trim(); if ($u -and (Test-Running $u)) { $found = $u } } }
        if (-not $found) { Start-Sleep -Milliseconds 250 }
    }
    if (-not $found) {
        $log = $dataDirs | ForEach-Object { Join-Path $_ 'engine.log' } | Where-Object { Test-Path $_ } | Select-Object -First 1
        $tail = if ($log) { (Get-Content $log -Tail 12) -join "`n" } else { '(no log yet)' }
        $hint = ''
        if ($tail -match 'Application Control|Device Guard|Smart App Control') {
            $hint = "`n`nWindows blocked part of Full Sight (Smart App Control or App Control: Full Sight isn't code-signed yet). " +
                'Turn Smart App Control off in Windows Security > App & browser control > Smart App Control settings, then open Full Sight again.'
        }
        Show-Message "Full Sight's engine did not start.`n`nLast lines of engine.log:`n`n$tail$hint" 0x10
        exit 1
    }
    Open-Dashboard $found
} catch {
    Show-Message "Full Sight could not start:`n`n$($_.Exception.Message)" 0x10
    exit 1
}
