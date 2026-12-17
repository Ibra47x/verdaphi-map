<#
  Stops the Claude work backup and the File life map. It only takes their three hooks out of
  your Claude Code settings (a copy of the settings file is saved first). Every backup stays in
  Documents\Claude Archive\Auto backup, and every map in Documents\Claude Archive\File life map.
  Run:  powershell -ExecutionPolicy Bypass -File uninstall-backup.ps1
#>
$ErrorActionPreference = 'Stop'
$settingsPath = Join-Path $env:USERPROFILE '.claude\settings.json'
$toolDir = Join-Path ((Join-Path $env:USERPROFILE 'Documents')) 'Claude Archive\_backup tool'
if (-not (Test-Path -LiteralPath $settingsPath)) { Write-Host 'No Claude Code settings file found. Nothing changed.'; exit 0 }

$keep = Join-Path $toolDir ('Earlier settings\settings ' + (Get-Date -Format 'yyyy-MM-dd HH.mm.ss') + '.json')
New-Item -ItemType Directory -Force -Path (Split-Path $keep) | Out-Null
Copy-Item -LiteralPath $settingsPath -Destination $keep

$settings = [System.IO.File]::ReadAllText($settingsPath) | ConvertFrom-Json
$removed = 0
if ($settings.PSObject.Properties['hooks']) {
    foreach ($event in @('SessionStart', 'Stop', 'SessionEnd')) {
        if (-not $settings.hooks.PSObject.Properties[$event]) { continue }
        $before = @($settings.hooks.$event)
        $after = @($before | Where-Object { -not (($_.hooks | ForEach-Object { $_.command }) -join ' ' -match 'backup-claude-work\.ps1') })
        $removed += $before.Count - $after.Count
        if ($after.Count -eq 0) { $settings.hooks.PSObject.Properties.Remove($event) } else { $settings.hooks.$event = $after }
    }
}
$json = $settings | ConvertTo-Json -Depth 50
[System.IO.File]::WriteAllText($settingsPath, $json, (New-Object System.Text.UTF8Encoding($false)))
if ($removed -gt 0) { Write-Host "Backup hooks removed. Your backups and maps are untouched in Documents\Claude Archive." }
else { Write-Host 'No backup hooks were found. Nothing changed.' }
