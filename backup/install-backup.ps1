<#
  Installs the Claude work backup and the File life map on this laptop, as one tool.

  What it does, and nothing else:
    1. Copies the tool into Documents\Claude Archive\_backup tool\ (a permanent place, not Temp):
       backup-claude-work.ps1, uninstall-backup.ps1, README.txt and the map\ folder.
       If an older copy is there and differs, it is kept in _backup tool\Earlier versions first.
    2. Sets up the map's own Python environment in _backup tool\map\venv and installs the open
       source libraries the map uses (numpy, scipy, scikit-learn, networkx, leidenalg,
       igraph, gensim, umap-learn). This needs Python 3.10 or newer from python.org and
       an internet connection, roughly 500 MB. Nothing is installed anywhere else on the computer.
       With -WithNeuralModel it also installs sentence-transformers (about 1.5 GB more, and the
       all-MiniLM-L6-v2 model downloads on the first build).
       If Python isn't there, the backup is still installed and the map waits; run this again
       after installing Python.
    3. Adds three hooks to your Claude Code settings (C:\Users\<you>\.claude\settings.json),
       so Claude Code starts the backup itself when a session starts, after every reply,
       and when a session ends. Your other settings and hooks are left as they are, and a
       copy of the settings file is saved first in _backup tool\Earlier settings.
    4. Runs the first backup, which builds the first map when it finishes.

  No Windows schedule, no timer, no admin rights. When Claude isn't running, nothing runs.
  The backup only copies. It never moves, renames or deletes your files.
  To remove it later: run uninstall-backup.ps1 (your backups and maps stay).

  Run:  powershell -ExecutionPolicy Bypass -File install-backup.ps1
        powershell -ExecutionPolicy Bypass -File install-backup.ps1 -WithNeuralModel
#>
param([switch]$WithNeuralModel)
$ErrorActionPreference = 'Stop'
$here     = Split-Path -Parent $MyInvocation.MyCommand.Path
$docs     = (Join-Path $env:USERPROFILE 'Documents')
$toolDir  = Join-Path $docs 'Claude Archive\_backup tool'
$settingsPath = Join-Path $env:USERPROFILE '.claude\settings.json'
$utf8 = New-Object System.Text.UTF8Encoding($false)
$when = Get-Date -Format 'yyyy-MM-dd HH.mm.ss'

# 1. put the tool in Documents (an older copy that differs is kept first)
New-Item -ItemType Directory -Force -Path $toolDir | Out-Null
$mapSrc = Join-Path (Split-Path -Parent $here) 'map'
$files = @('backup-claude-work.ps1', 'memory.py', 'map\actions.js', 'uninstall-backup.ps1', 'README.txt', 'map\filemap.py', 'map\previews.py', 'map\viewer.html', 'map\requirements.txt')
function Get-Source($f) { if ($f -eq 'map\actions.js') { return (Join-Path $here 'actions.js') } elseif ($f -like 'map\*') { return (Join-Path $mapSrc (Split-Path $f -Leaf)) } else { return (Join-Path $here $f) } }
foreach ($f in $files) {
    $from = Get-Source $f
    if (-not (Test-Path -LiteralPath $from)) { Write-Host "Missing from this folder: $f"; exit 1 }
}
foreach ($f in $files) {
    $from = Get-Source $f
    $to = Join-Path $toolDir $f
    New-Item -ItemType Directory -Force -Path (Split-Path $to) | Out-Null
    if ((Test-Path -LiteralPath $to) -and ((Get-FileHash -LiteralPath $from).Hash -ne (Get-FileHash -LiteralPath $to).Hash)) {
        $old = Join-Path $toolDir ('Earlier versions\' + $when + '\' + (Split-Path $f))
        New-Item -ItemType Directory -Force -Path $old | Out-Null
        Copy-Item -LiteralPath $to -Destination $old
    }
    Copy-Item -LiteralPath $from -Destination $to -Force
    Unblock-File -LiteralPath $to -ErrorAction SilentlyContinue
}
$script = Join-Path $toolDir 'backup-claude-work.ps1'
# double-click to open the map with its buttons
$open = '@echo off' + "`r`n" + 'start "" "' + (Join-Path $toolDir 'map\venv\Scripts\pythonw.exe') + '" "' + (Join-Path $toolDir 'memory.py') + '" serve' + "`r`n"
[System.IO.File]::WriteAllText((Join-Path (Split-Path $toolDir) 'Open my memory map.cmd'), $open, [System.Text.Encoding]::Default)

# 2. the map's own Python environment
$mapDir = Join-Path $toolDir 'map'
$venvPy = Join-Path $mapDir 'venv\Scripts\python.exe'
$mapNote = ''
function Test-Python([string]$Exe, [string[]]$Pre) {
    # True when this command runs a real Python 3.10 or newer (the Microsoft Store stub doesn't).
    try {
        $v = & $Exe @Pre -c 'import sys; print(1 if sys.version_info >= (3, 10) else 0)' 2>$null
        return ($LASTEXITCODE -eq 0 -and "$v".Trim() -eq '1')
    } catch { return $false }
}
if (-not (Test-Path -LiteralPath $venvPy)) {
    $base = $null; $pre = @()
    if (Get-Command py.exe -ErrorAction SilentlyContinue) { if (Test-Python 'py.exe' @('-3')) { $base = 'py.exe'; $pre = @('-3') } }
    if (-not $base -and (Get-Command python.exe -ErrorAction SilentlyContinue)) { if (Test-Python 'python.exe' @()) { $base = 'python.exe' } }
    if ($base) {
        Write-Host 'Setting up the map''s Python environment...'
        & $base @pre -m venv (Join-Path $mapDir 'venv')
    } else {
        $mapNote = 'Python 3.10 or newer was not found, so the map is not set up yet. Install Python from python.org, then run install-backup.ps1 again. The backup works without it.'
    }
}
$failed = @()
if (Test-Path -LiteralPath $venvPy) {
    Write-Host 'Installing the map''s libraries (one time, a few minutes)...'
    & $venvPy -m pip install --upgrade pip --quiet
    $pkgs = @(Get-Content -LiteralPath (Join-Path $mapDir 'requirements.txt') | Where-Object { $_ -match '^[A-Za-z]' })
    if ($WithNeuralModel) { $pkgs += 'sentence-transformers' }
    foreach ($pkg in $pkgs) {
        # one at a time, so a library without a build for this Python doesn't stop the others
        & $venvPy -m pip install --quiet $pkg
        if ($LASTEXITCODE -ne 0) { $failed += $pkg }
    }
    if ($failed.Count) {
        $mapNote = 'These map libraries did not install: ' + ($failed -join ', ') + '. The map still builds and says on its About panel what it used instead.'
    }
}

# 3. add the hooks to Claude Code's settings
New-Item -ItemType Directory -Force -Path (Split-Path $settingsPath) | Out-Null
if (Test-Path -LiteralPath $settingsPath) {
    $keep = Join-Path $toolDir ('Earlier settings\settings ' + $when + '.json')
    New-Item -ItemType Directory -Force -Path (Split-Path $keep) | Out-Null
    Copy-Item -LiteralPath $settingsPath -Destination $keep
    $raw = [System.IO.File]::ReadAllText($settingsPath)
    if ($raw.Trim().Length -eq 0) { $settings = New-Object psobject }
    else { $settings = $raw | ConvertFrom-Json }   # stops here, changing nothing, if the file isn't valid JSON
} else {
    $settings = New-Object psobject
}

if (-not $settings.PSObject.Properties['hooks']) {
    $settings | Add-Member -NotePropertyName hooks -NotePropertyValue (New-Object psobject)
}
foreach ($event in @('SessionStart', 'Stop', 'SessionEnd')) {
    # forward slashes work in every shell Claude Code may use for hooks
    $cmd = 'powershell.exe -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $script.Replace('\', '/') + '" -Detach -Hook ' + $event
    $list = @()
    if ($settings.hooks.PSObject.Properties[$event]) { $list = @($settings.hooks.$event) }
    # drop an older entry of this same backup, so it isn't added twice
    $list = @($list | Where-Object { -not (($_.hooks | ForEach-Object { $_.command }) -join ' ' -match 'backup-claude-work\.ps1') })
    $entry = [pscustomobject]@{ hooks = @([pscustomobject]@{ type = 'command'; command = $cmd; timeout = 15 }) }
    $list += $entry
    if ($settings.hooks.PSObject.Properties[$event]) { $settings.hooks.$event = $list }
    else { $settings.hooks | Add-Member -NotePropertyName $event -NotePropertyValue $list }
}
$json = $settings | ConvertTo-Json -Depth 50
$null = $json | ConvertFrom-Json   # make sure what we write reads back
[System.IO.File]::WriteAllText($settingsPath, $json, $utf8)

# 4. first backup, then the first map (it copies everything once, so it can take a while)
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $script -Detach

Write-Host ''
Write-Host 'Installed. Claude Code now backs up your work when a session starts, after every reply, and when a session ends,'
Write-Host 'and each run updates the File life map.'
Write-Host 'Sessions that were already open pick this up after a restart.'
Write-Host 'The first backup has started. Check it any time: Documents\Claude Archive\Auto backup\LAST RUN.txt'
Write-Host 'The map appears when it finishes:            Documents\Claude Archive\File life map\File life map.html'
if ($mapNote) { Write-Host ''; Write-Host $mapNote }
