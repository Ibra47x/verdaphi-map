<#
  Claude work backup  (copy only - never moves, renames or deletes anything of yours)

  Started by Claude Code itself on this laptop: when a session starts, after every reply,
  and when a session ends. When Claude isn't running, nothing runs. There is no timer,
  no Windows schedule and nothing left running in the background.

  Copies every folder where Claude sessions keep work on this laptop into
      Documents\Claude Archive\Auto backup\Latest\<folder>
  Before a file in Latest is replaced by a newer one, the older copy is kept in
      Documents\Claude Archive\Auto backup\Earlier versions\<date time>\<folder>\...
  Files that disappear from the original stay in Latest forever.

  Every run writes:
      Auto backup\LAST RUN.txt              plain status you can open in Explorer
      Auto backup\_logs\backup-log.txt      one line per run
      Auto backup\_logs\runs\<month>\...    the full list of files each run copied

  Test by hand:   powershell -ExecutionPolicy Bypass -File backup-claude-work.ps1 -DryRun
  (-DryRun only lists what it would copy and writes nothing except its report.)

  -Detach is what Claude Code's hook uses: it starts the copy in a hidden window and returns
  at once, so Claude never waits on the backup. -Hook says which hook started it.

  After the copy, the same run rebuilds the File life map from the transcripts and from the
  record of every copy it made (Auto backup\_logs\copies.tsv):
      Documents\Claude Archive\File life map\File life map.html
  It rebuilds whenever a session starts or ends, when you run this script by hand, and after
  a reply if the last build is over 10 minutes old. It only runs inside a backup run, so it
  never runs while Claude isn't running either.

  Windows PowerShell 5.1, no admin needed. ASCII only on purpose.
#>
param(
    [switch]$DryRun,
    [switch]$Detach,
    [string]$Hook = ''
)

if ($Detach) {
    # Called from a Claude Code hook: hand off to a hidden copy of this script and return right away.
    $a = @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', ('"' + $PSCommandPath + '"'))
    if ($Hook -match '^[A-Za-z]+$') { $a += @('-Hook', $Hook) }
    Start-Process -FilePath 'powershell.exe' -WindowStyle Hidden -ArgumentList $a
    exit 0
}

$ErrorActionPreference = 'Continue'

# ---------------------------------------------------------------- settings
$Documents    = (Join-Path $env:USERPROFILE 'Documents')
$ArchiveRoot  = Join-Path $Documents 'Claude Archive'
$BackupRoot   = Join-Path $ArchiveRoot 'Auto backup'
$LatestRoot   = Join-Path $BackupRoot 'Latest'
$VersionsRoot = Join-Path $BackupRoot 'Earlier versions'
$LogRoot      = Join-Path $BackupRoot '_logs'

# Stop copying (and warn) if the drive would drop below this much free space.
$MinFreeGB = 5

# A file that only grew (a chat transcript or log that got new lines added at the end)
# already contains its older copy word for word. $false = don't keep a duplicate of the
# older copy in that case. $true = keep every earlier copy anyway.
$KeepGrowthCopies = $false

# The File life map: where the map tool is installed and where the map is written.
$MapTool  = Join-Path $PSScriptRoot 'map'
$MapRoot  = Join-Path $ArchiveRoot 'File life map'
$MapEveryMinutes = 10     # after a reply, rebuild only if the last build is older than this

# Browser cache folders inside the Claude app's own state. They are not work, they change
# all the time, and keeping their earlier versions would bury the real files.
$AppCacheFolders = @('Cache','Code Cache','GPUCache','DawnCache','DawnGraphiteCache','DawnWebGPUCache','GrShaderCache','ShaderCache','Crashpad')

# ---------------------------------------------------------------- sources
$Sources = New-Object System.Collections.ArrayList
function Get-LongPath([string]$Path) {
    # Windows can hand out short names like C:\Users\USERNA~1. Claude's transcripts use the long
    # names, so the map can only join a copy to its file when both use the long form.
    if ($Path -notmatch '~') { return $Path }
    try {
        $parts = $Path.TrimEnd('\').Split('\')
        $cur = $parts[0] + '\'
        for ($i = 1; $i -lt $parts.Count; $i++) {
            $seg = $parts[$i]
            $hit = $null
            if ($seg -match '~') { $hit = @((New-Object System.IO.DirectoryInfo $cur).GetDirectories($seg)) }
            if ($hit -and $hit.Count -eq 1) { $cur = $hit[0].FullName } else { $cur = Join-Path $cur $seg }
        }
        return $cur
    } catch { return $Path }
}
function Add-Source([string]$Name, [string]$Path, [bool]$SkipCaches = $false) {
    [void]$Sources.Add([pscustomobject]@{ Name = $Name; Path = (Get-LongPath $Path.TrimEnd('\')); SkipCaches = $SkipCaches })
}

Add-Source 'temp-claude' (Join-Path $env:TEMP 'claude')               # every session's scratch folder
Add-Source 'temp-skdl'   (Join-Path $env:TEMP 'skdl')
Add-Source 'dot-claude'  (Join-Path $env:USERPROFILE '.claude')       # transcripts, memory, skills, uploads, settings
Add-Source 'app-logs'    (Join-Path $env:LOCALAPPDATA 'Claude\logs')
Add-Source 'app-roaming-claude' (Join-Path $env:APPDATA 'Claude') $true  # desktop app (non-Store install), if present

# Claude desktop app from the Microsoft Store (package folder name starts with Claude_)
$pkgRoot = Join-Path $env:LOCALAPPDATA 'Packages'
if (Test-Path -LiteralPath $pkgRoot) {
    foreach ($pkg in (Get-ChildItem -LiteralPath $pkgRoot -Directory -Filter 'Claude_*' -ErrorAction SilentlyContinue)) {
        $tag = $pkg.Name
        Add-Source "app-$tag-roaming" (Join-Path $pkg.FullName 'LocalCache\Roaming') $true
        Add-Source "app-$tag-cli"     (Join-Path $pkg.FullName 'LocalCache\Local\claude-cli-nodejs')
    }
}

# ---------------------------------------------------------------- helpers
function ConvertTo-LongPath([string]$p) {
    # long-path form so paths over 260 characters still work
    if ($p.StartsWith('\\?\')) { return $p }
    if ($p.StartsWith('\\'))   { return '\\?\UNC\' + $p.Substring(2) }
    return '\\?\' + $p
}

function Get-FileList([string]$Root, [bool]$SkipCaches) {
    # All files under Root, skipping junctions and symbolic links (robocopy /XJ does the same).
    $out = New-Object System.Collections.Generic.List[object]
    $stack = New-Object System.Collections.Stack
    $stack.Push((New-Object System.IO.DirectoryInfo (ConvertTo-LongPath $Root)))
    while ($stack.Count -gt 0) {
        $dir = $stack.Pop()
        try { $items = $dir.EnumerateFileSystemInfos() } catch { continue }
        try {
            foreach ($it in $items) {
                if ($it.Attributes -band [IO.FileAttributes]::ReparsePoint) { continue }
                if ($it -is [System.IO.DirectoryInfo]) {
                    if ($SkipCaches -and ($AppCacheFolders -contains $it.Name)) { continue }
                    $stack.Push($it)
                } else {
                    $out.Add($it)
                }
            }
        } catch { }
    }
    return $out
}

function Find-ScratchWorkspaces {
    # Cowork scratch folders live in a folder named scratch-workspaces somewhere under the
    # Claude app's data. Look a few levels deep under LOCALAPPDATA\Claude* and the Store package.
    $roots = @()
    $roots += Get-ChildItem -LiteralPath $env:LOCALAPPDATA -Directory -Filter 'Claude*' -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }
    if (Test-Path -LiteralPath $pkgRoot) {
        $roots += Get-ChildItem -LiteralPath $pkgRoot -Directory -Filter 'Claude_*' -ErrorAction SilentlyContinue | ForEach-Object { Join-Path $_.FullName 'LocalCache' }
    }
    $found = @()
    foreach ($r in $roots) {
        $queue = New-Object System.Collections.Queue
        $queue.Enqueue(@($r, 0))
        while ($queue.Count -gt 0) {
            $pair = $queue.Dequeue(); $p = $pair[0]; $depth = $pair[1]
            $subs = Get-ChildItem -LiteralPath $p -Directory -Force -ErrorAction SilentlyContinue
            foreach ($s in $subs) {
                if ($s.Attributes -band [IO.FileAttributes]::ReparsePoint) { continue }
                if ($s.Name -eq 'scratch-workspaces') { $found += $s.FullName; continue }
                if ($depth -lt 5 -and -not ($AppCacheFolders -contains $s.Name)) { $queue.Enqueue(@($s.FullName, $depth + 1)) }
            }
        }
    }
    return $found | Sort-Object -Unique
}

function Get-Sha256([string]$Path, [long]$Length = -1) {
    # Hash a file (or only its first $Length bytes) while letting other programs keep writing to it.
    $fs = $null
    try {
        $fs = New-Object System.IO.FileStream((ConvertTo-LongPath $Path), [IO.FileMode]::Open, [IO.FileAccess]::Read, ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete))
        $sha = [System.Security.Cryptography.SHA256]::Create()
        if ($Length -lt 0) {
            $h = $sha.ComputeHash($fs)
        } else {
            $buf = New-Object byte[] 1048576
            $left = $Length
            while ($left -gt 0) {
                $n = $fs.Read($buf, 0, [int][Math]::Min($buf.Length, $left))
                if ($n -le 0) { break }
                [void]$sha.TransformBlock($buf, 0, $n, $null, 0)
                $left -= $n
            }
            [void]$sha.TransformFinalBlock($buf, 0, 0)
            if ($left -gt 0) { return $null }
            $h = $sha.Hash
        }
        return ([BitConverter]::ToString($h) -replace '-', '')
    } catch {
        return $null
    } finally {
        if ($fs) { $fs.Dispose() }
    }
}

function Test-OnlyGrew($OldCopy, $NewFile) {
    # True when the new file starts with exactly the bytes of the old copy (lines were only added).
    if ($NewFile.Length -le $OldCopy.Length) { return $false }
    if ($OldCopy.Length -gt 512MB) { return $false }
    $a = Get-Sha256 $OldCopy.FullName.Replace('\\?\', '')
    $b = Get-Sha256 $NewFile.FullName.Replace('\\?\', '') $OldCopy.Length
    return ($a -and $b -and ($a -eq $b))
}

function Copy-OneFile([string]$From, [string]$To) {
    [void][System.IO.Directory]::CreateDirectory((ConvertTo-LongPath ([System.IO.Path]::GetDirectoryName($To))))
    [System.IO.File]::Copy((ConvertTo-LongPath $From), (ConvertTo-LongPath $To), $false)
    $fromInfo = New-Object System.IO.FileInfo (ConvertTo-LongPath $From)
    $toInfo   = New-Object System.IO.FileInfo (ConvertTo-LongPath $To)
    $toInfo.LastWriteTimeUtc = $fromInfo.LastWriteTimeUtc
}

function Copy-AndCheck($SrcFile, [string]$To) {
    # Copy the original into Latest. The original is read while other programs may keep writing
    # to it, the bytes are hashed as they are read, and the finished copy is hashed again.
    # The copy is written to a .partial file first, so Latest never holds a half-written file.
    $script:LastCopyHash = ''
    $mtime = $SrcFile.LastWriteTimeUtc
    $len   = $SrcFile.Length
    $tmp   = $To + '.backup-partial'
    $in = $null; $out = $null
    try {
        [void][System.IO.Directory]::CreateDirectory((ConvertTo-LongPath ([System.IO.Path]::GetDirectoryName($To))))
        $in  = New-Object System.IO.FileStream((ConvertTo-LongPath $SrcFile.FullName), [IO.FileMode]::Open, [IO.FileAccess]::Read, ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete), 4194304)
        $out = New-Object System.IO.FileStream((ConvertTo-LongPath $tmp), [IO.FileMode]::Create, [IO.FileAccess]::Write, [IO.FileShare]::None, 4194304)
        $sha = [System.Security.Cryptography.SHA256]::Create()
        $buf = New-Object byte[] 4194304
        while (($n = $in.Read($buf, 0, $buf.Length)) -gt 0) {
            $out.Write($buf, 0, $n)
            [void]$sha.TransformBlock($buf, 0, $n, $null, 0)
        }
        [void]$sha.TransformFinalBlock($buf, 0, 0)
        $readHash = [BitConverter]::ToString($sha.Hash) -replace '-', ''
        $out.Flush($true); $out.Dispose(); $out = $null
        $in.Dispose(); $in = $null
    } catch {
        if ($out) { $out.Dispose() }
        if ($in)  { $in.Dispose() }
        if (Test-Path -LiteralPath (ConvertTo-LongPath $tmp)) { [System.IO.File]::Delete((ConvertTo-LongPath $tmp)) }   # our own half-written temp file only
        return "NOT COPIED (in use or blocked: $($_.Exception.Message.Trim())), next run tries again"
    }
    if ((Get-Sha256 $tmp) -ne $readHash) {
        [System.IO.File]::Delete((ConvertTo-LongPath $tmp))   # our own temp file only; Latest keeps its previous copy
        return 'COPY DID NOT MATCH, Latest keeps its previous copy, next run tries again'
    }
    $script:LastCopyHash = $readHash
    try {
        if ([System.IO.File]::Exists((ConvertTo-LongPath $To))) {
            [System.IO.File]::Replace((ConvertTo-LongPath $tmp), (ConvertTo-LongPath $To), [NullString]::Value)   # older copy was already kept above
        } else {
            [System.IO.File]::Move((ConvertTo-LongPath $tmp), (ConvertTo-LongPath $To))
        }
        $fi = New-Object System.IO.FileInfo (ConvertTo-LongPath $To)
        $fi.LastWriteTimeUtc = $mtime
    } catch {
        return "NOT COPIED (could not put the copy in place: $($_.Exception.Message.Trim())), next run tries again"
    }
    $SrcFile.Refresh()
    if ($SrcFile.Length -ne $len -or $SrcFile.LastWriteTimeUtc -ne $mtime) {
        return 'OK, but the original was still being written; next run copies the newer one'
    }
    return 'OK'
}

function Show-Alert([string]$Text) {
    try {
        Add-Type -AssemblyName System.Windows.Forms, System.Drawing
        $n = New-Object System.Windows.Forms.NotifyIcon
        $n.Icon = [System.Drawing.SystemIcons]::Warning
        $n.Visible = $true
        $n.ShowBalloonTip(15000, 'Claude work backup', $Text, [System.Windows.Forms.ToolTipIcon]::Warning)
        Start-Sleep -Seconds 16
        $n.Dispose()
    } catch { }
}

function Format-Size([double]$b) {
    if ($b -ge 1GB) { return ('{0:N2} GB' -f ($b / 1GB)) }
    if ($b -ge 1MB) { return ('{0:N1} MB' -f ($b / 1MB)) }
    if ($b -ge 1KB) { return ('{0:N0} KB' -f ($b / 1KB)) }
    return ('{0:N0} bytes' -f $b)
}

function Save-CopyRows {
    # One line per copy in Auto backup\_logs\copies.tsv: when, which folder, the original path,
    # where the copy is, NEW or CHANGED, size, the copy's SHA-256, where the version before it
    # was kept, and the result. The File life map reads this to show every copy in each file's story.
    if ($DryRun -or $copyRows.Count -eq 0) { return }
    $tsv = Join-Path $LogRoot 'copies.tsv'
    $enc = New-Object System.Text.UTF8Encoding($false)
    if (-not (Test-Path -LiteralPath $tsv)) {
        [System.IO.File]::WriteAllText($tsv, "when`tsource`toriginal`tbackup`tkind`tbytes`tsha256`tkept`tstatus`r`n", $enc)
    }
    [System.IO.File]::AppendAllText($tsv, (($copyRows -join "`r`n") + "`r`n"), $enc)
    $copyRows.Clear()
}

function Build-FileMap {
    # Rebuild the File life map. Returns one line saying what happened. It never touches the
    # backup itself: the map is written to Documents\Claude Archive\File life map.
    $py   = Join-Path $MapTool 'venv\Scripts\python.exe'
    $tool = Join-Path $MapTool 'filemap.py'
    if (-not (Test-Path -LiteralPath $py) -or -not (Test-Path -LiteralPath $tool)) {
        return 'not built: the map tool is not installed yet (install-backup.ps1 sets it up)'
    }
    $mapLogs = Join-Path $MapRoot '_logs'
    [void][System.IO.Directory]::CreateDirectory($mapLogs)
    $lastFile = Join-Path $mapLogs 'last-build.txt'
    if ($Hook -eq 'Stop' -and (Test-Path -LiteralPath $lastFile)) {
        $age = (Get-Date) - (Get-Item -LiteralPath $lastFile).LastWriteTime
        if ($age.TotalMinutes -lt $MapEveryMinutes) {
            return "not rebuilt after this reply (built $([int]$age.TotalMinutes) min ago; it rebuilds when a session starts or ends, and after a reply once $MapEveryMinutes minutes have passed)"
        }
    }
    $stage = Join-Path $MapRoot '_building'
    $pvLive = Join-Path $MapRoot 'previews'; $pvStage = Join-Path $stage 'previews'
    # The previews cache is kept between runs. If an earlier run was cut off while the cache sat in the build folder, put it back first.
    if ((Test-Path -LiteralPath $pvStage) -and -not (Test-Path -LiteralPath $pvLive)) { Move-Item -LiteralPath $pvStage -Destination $pvLive }
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }   # this script's own unfinished build, nothing of yours
    [void][System.IO.Directory]::CreateDirectory($stage)
    # Hand the cache to the builder (a rename on the same drive, nothing is copied or deleted); it comes back after the build.
    if (Test-Path -LiteralPath $pvLive) { Move-Item -LiteralPath $pvLive -Destination $pvStage }
    $putBack = { if ((Test-Path -LiteralPath $pvStage) -and -not (Test-Path -LiteralPath $pvLive)) { Move-Item -LiteralPath $pvStage -Destination $pvLive } }
    $env:PYTHONUTF8 = '1'; $env:PYTHONIOENCODING = 'utf-8'
    $argList = @($tool, '--transcripts', (Join-Path $env:USERPROFILE '.claude\projects\**\*.jsonl'),
                 '--backup-root', $BackupRoot, '--viewer', (Join-Path $MapTool 'viewer.html'), '--out', $stage, '--state', (Join-Path $MapTool 'shape.json'),
                 '--local-log', (Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Claude Archive\Local model log')) |
               ForEach-Object { '"' + $_ + '"' }
    $outLog = Join-Path $mapLogs 'last-build-output.txt'
    $errLog = Join-Path $mapLogs 'last-build-errors.txt'
    $began = Get-Date
    $p = Start-Process -FilePath $py -ArgumentList $argList -NoNewWindow -PassThru -RedirectStandardOutput $outLog -RedirectStandardError $errLog
    $null = $p.Handle   # keeps the exit code readable in Windows PowerShell 5.1
    if (-not $p.WaitForExit(20 * 60 * 1000)) {
        try { $p.Kill() } catch { }
        & $putBack
        return 'not built: the build ran over 20 minutes and was stopped; the previous map is unchanged'
    }
    if ($p.ExitCode -ne 0) {
        & $putBack
        return 'not built: the builder hit an error (File life map\_logs\last-build-errors.txt); the previous map is unchanged'
    }
    $names = @('File life map.html', 'file-life-map.json', 'file-life-map.graphml')
    foreach ($nm in $names) {
        if (-not (Test-Path -LiteralPath (Join-Path $stage $nm))) { & $putBack; return "not built: the builder finished without writing $nm; the previous map is unchanged" }
    }
    # Keep the map being replaced: the last map of each day stays in Earlier maps\<day>.
    foreach ($nm in $names) {
        $cur = Join-Path $MapRoot $nm
        if (Test-Path -LiteralPath $cur) {
            $day = (Get-Item -LiteralPath $cur).LastWriteTime.ToString('yyyy-MM-dd')
            $keepDir = Join-Path (Join-Path $MapRoot 'Earlier maps') $day
            [void][System.IO.Directory]::CreateDirectory($keepDir)
            Copy-Item -LiteralPath $cur -Destination (Join-Path $keepDir $nm) -Force
        }
        Copy-Item -LiteralPath (Join-Path $stage $nm) -Destination $cur -Force
    }
    & $putBack   # the previews cache goes back beside the map before the build folder is cleared
    Remove-Item -LiteralPath $stage -Recurse -Force   # its copies are now in place
    $secs = [int]((Get-Date) - $began).TotalSeconds
    [System.IO.File]::WriteAllText($lastFile, (Get-Date).ToString('o'))
    Add-Content -LiteralPath (Join-Path $mapLogs 'build-log.txt') -Value ("{0}  rebuilt in {1} s  (started by: {2})" -f (Get-Date).ToString('yyyy-MM-dd HH.mm.ss'), $secs, $(if ($Hook) { $Hook } else { 'hand' }))
    return "rebuilt in $secs s"
}

# ---------------------------------------------------------------- one run at a time
$mutex = New-Object System.Threading.Mutex($false, 'Local\ClaudeWorkBackup')
$runAgainFlag = Join-Path $LogRoot 'run-again.flag'
$gotIt = $false
try { $gotIt = $mutex.WaitOne(0) } catch { $gotIt = $true }   # last run was cut off
if (-not $gotIt) {
    # A copy is already going. Leave a note so it goes over everything once more when it
    # finishes, which picks up whatever Claude just wrote. Then stop.
    if (-not $DryRun) {
        [void][System.IO.Directory]::CreateDirectory($LogRoot)
        [System.IO.File]::WriteAllText($runAgainFlag, (Get-Date).ToString('o'))
    }
    exit 0
}

try {
    $start   = Get-Date
    $stamp   = $start.ToString('yyyy-MM-dd HH.mm.ss')
    $monthDir = Join-Path (Join-Path $LogRoot 'runs') $start.ToString('yyyy-MM')
    foreach ($d in @($BackupRoot, $LatestRoot, $LogRoot, $monthDir)) {
        if (-not $DryRun) { [void][System.IO.Directory]::CreateDirectory($d) }
    }
    if ($DryRun) { $monthDir = $env:TEMP }   # dry run report goes to Temp and is printed to the screen

    $n = 1
    foreach ($ws0 in (Find-ScratchWorkspaces)) {
        $ws = Get-LongPath $ws0
        $inside = $false
        foreach ($s in $Sources) { if ($ws.StartsWith($s.Path + '\', [StringComparison]::OrdinalIgnoreCase)) { $inside = $true } }
        if (-not $inside) { Add-Source "cowork-scratch-$n" $ws; $n++ }   # skip ones already inside another source
    }

    $report   = New-Object System.Collections.Generic.List[string]
    $problems = New-Object System.Collections.Generic.List[string]
    $tot = @{ New = 0; Changed = 0; Kept = 0; Grew = 0; Verified = 0; Bytes = [long]0 }
    $versionRun = Join-Path $VersionsRoot $stamp
    $drive = New-Object System.IO.DriveInfo ([System.IO.Path]::GetPathRoot($Documents))
    $stoppedForSpace = $false
    $copyRows = New-Object System.Collections.Generic.List[string]

    $report.Add("Claude work backup run $stamp" + $(if ($DryRun) { '  (DRY RUN - nothing copied)' } else { '' }))
    $report.Add("Backup folder: $BackupRoot")
    $report.Add('')

    # copies you released to a drive (memory.py) stay released while the original is unchanged
    $released = @{}
    $relFile = Join-Path $ArchiveRoot 'released.tsv'
    if (Test-Path -LiteralPath $relFile) {
        foreach ($line in [System.IO.File]::ReadAllLines($relFile)) { $c = $line.Split("`t"); if ($c.Count -ge 2) { $released[$c[0]] = $c[1] } }
    }

    # newest copies that share storage with an identical file: their own dates are recorded here
    $linked = @{}
    $linkFile = Join-Path $ArchiveRoot 'linked-dates.tsv'
    if (Test-Path -LiteralPath $linkFile) {
        foreach ($line in [System.IO.File]::ReadAllLines($linkFile)) { $c = $line.Split("`t"); if ($c.Count -eq 3) { $linked[$c[0]] = $c[1] + '>' + $c[2] } }
    }

    foreach ($src in $Sources) {
        if (-not (Test-Path -LiteralPath $src.Path)) {
            $report.Add("[$($src.Name)] not on this computer, skipped: $($src.Path)")
            continue
        }
        $dstRoot = Join-Path $LatestRoot $src.Name
        $files = Get-FileList $src.Path $src.SkipCaches
        $srcLP = (ConvertTo-LongPath $src.Path).TrimEnd('\')
        $todo = New-Object System.Collections.Generic.List[object]

        foreach ($f in $files) {
            $rel = $f.FullName.Substring($srcLP.Length)
            $dstPath = $dstRoot + $rel
            $d = New-Object System.IO.FileInfo (ConvertTo-LongPath $dstPath)
            if (-not $d.Exists -and $released[$dstPath] -eq "$($f.Length)|$($f.LastWriteTimeUtc.Ticks)") { continue }
            if (-not $d.Exists) {
                $todo.Add([pscustomobject]@{ Kind = 'NEW'; Rel = $rel; Src = $f; Dst = $dstPath })
            } elseif (($d.Length -ne $f.Length -or $d.LastWriteTimeUtc -ne $f.LastWriteTimeUtc) -and $linked[$dstPath] -ne "$($f.Length)|$($f.LastWriteTimeUtc.Ticks)>$($d.LastWriteTimeUtc.Ticks)") {
                $todo.Add([pscustomobject]@{ Kind = 'CHANGED'; Rel = $rel; Src = $f; Dst = $dstPath; Old = $d })
            }
        }

        $report.Add("[$($src.Name)] $($src.Path)  ->  Latest\$($src.Name)   files: $($files.Count), to copy: $($todo.Count)")
        if ($todo.Count -eq 0) { continue }

        $need = [long]0
        foreach ($t in $todo) { $need += $t.Src.Length; if ($t.Kind -eq 'CHANGED') { $need += $t.Old.Length } }
        if (($drive.AvailableFreeSpace - $need) -lt ($MinFreeGB * 1GB)) {
            $msg = "Not enough free space on $($drive.Name) to back up $($src.Name): needs $(Format-Size $need), free $(Format-Size $drive.AvailableFreeSpace), keeping $MinFreeGB GB spare. Nothing from this folder was copied this run."
            $problems.Add($msg); $report.Add("   STOPPED: $msg"); $stoppedForSpace = $true
            continue
        }

        # 1. keep the older copy of every file that is about to be replaced
        foreach ($t in ($todo | Where-Object { $_.Kind -eq 'CHANGED' })) {
            if (-not $KeepGrowthCopies -and (Test-OnlyGrew $t.Old $t.Src)) {
                $t | Add-Member -NotePropertyName Note -NotePropertyValue 'only grew, older copy is inside the new one'
                $tot.Grew++
                continue
            }
            $keepTo = Join-Path (Join-Path $versionRun $src.Name) $t.Rel.TrimStart('\')
            if ($DryRun) {
                $t | Add-Member -NotePropertyName Note -NotePropertyValue "older copy would be kept"
                $tot.Kept++
                continue
            }
            try {
                Copy-OneFile $t.Dst $keepTo
                $t | Add-Member -NotePropertyName Note -NotePropertyValue "older copy kept in Earlier versions\$stamp"
                $t | Add-Member -NotePropertyName Kept -NotePropertyValue $keepTo
                $tot.Kept++
            } catch {
                $t | Add-Member -NotePropertyName Note -NotePropertyValue 'COULD NOT KEEP OLDER COPY, file not updated'
                $t.Kind = 'HELD'
                $problems.Add("Could not keep the older copy of $($src.Name)$($t.Rel): $($_.Exception.Message)")
            }
        }

        # 2. copy new and changed files, then check each copy byte for byte
        foreach ($t in $todo) {
            if ($t.Kind -eq 'HELD') { $report.Add("   HELD     $($t.Rel)   ($($t.Note))"); continue }
            if ($t.Kind -eq 'NEW') { $tot.New++ } else { $tot.Changed++ }
            $tot.Bytes += $t.Src.Length
            $note = if ($t.Note) { "   ($($t.Note))" } else { '' }
            if ($DryRun) { $report.Add(("   {0,-8} {1}   {2}{3}" -f $t.Kind, $t.Rel, (Format-Size $t.Src.Length), $note)); continue }

            $status = Copy-AndCheck $t.Src $t.Dst
            if ($status -like 'OK*') { $tot.Verified++ }
            else { $problems.Add("$($src.Name)$($t.Rel): $status") }
            $report.Add(("   {0,-8} {1}   {2}   {3}{4}" -f $t.Kind, $t.Rel, (Format-Size $t.Src.Length), $status, $note))
            $copyRows.Add((@(
                (Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz', [Globalization.CultureInfo]::InvariantCulture), $src.Name, ($src.Path + $t.Rel), $t.Dst, $t.Kind,
                [string]$t.Src.Length, $(if ($status -like 'OK*') { $script:LastCopyHash } else { '' }),
                [string]$t.Kept, $status) | ForEach-Object { ([string]$_) -replace "[`t`r`n]", ' ' }) -join "`t")
        }
        Save-CopyRows
    }

    # identical copies share one place on disk (hard links); done when a session ends
    $mem = Join-Path $PSScriptRoot 'memory.py'
    $vpy = Join-Path $MapTool 'venv\Scripts\python.exe'
    if (-not $DryRun -and $Hook -eq 'SessionEnd' -and (Test-Path -LiteralPath $mem) -and (Test-Path -LiteralPath $vpy)) {
        try { $report.Add('   ' + [string](& $vpy -I $mem compress --inside-backup)) } catch { }
        try { $report.Add('   ' + [string](& $vpy -I $mem dedupe --inside-backup)) } catch { }
    }

    # ------------------------------------------------------------ write the logs
    $mins = [Math]::Round(((Get-Date) - $start).TotalMinutes, 1)
    $summary = "{0}  new {1}, updated {2}, earlier versions kept {3}, only-grew {4}, checked OK {5}, size {6}, problems {7}, {8} min" -f `
        $stamp, $tot.New, $tot.Changed, $tot.Kept, $tot.Grew, $tot.Verified, (Format-Size $tot.Bytes), $problems.Count, $mins
    $report.Insert(1, $summary)
    if ($problems.Count -gt 0) {
        $report.Add(''); $report.Add('Problems this run:')
        foreach ($p in $problems) { $report.Add("   $p") }
    }

    $runFile = Join-Path $monthDir ("$stamp" + $(if ($DryRun) { ' DRY RUN' } else { '' }) + '.txt')
    if ($DryRun -or $tot.New -gt 0 -or $tot.Changed -gt 0 -or $problems.Count -gt 0) {
        [System.IO.File]::WriteAllLines($runFile, $report)
    }

    if ($DryRun) {
        $report | Where-Object { -not $_.StartsWith('   ') -or $_.StartsWith('   STOPPED') } | ForEach-Object { Write-Output $_ }
        Write-Output ''
        Write-Output "Full list of every file it would copy: $runFile"
    } else {
        Add-Content -LiteralPath (Join-Path $LogRoot 'backup-log.txt') -Value ($summary + $(if ($problems.Count) { '  <-- see run file' } else { '' }))
        $last = @(
            'Claude work backup'
            ''
            "Last run: $($start.ToString('dddd d MMMM yyyy, h:mm tt'))"
            $(if ($problems.Count -eq 0) { 'Result: everything copied and checked.' } else { "Result: $($problems.Count) file(s) need another try or attention. Details: _logs\runs\$($start.ToString('yyyy-MM'))\$stamp.txt" })
            ''
            "New files copied:        $($tot.New)"
            "Updated files:           $($tot.Changed)"
            "Earlier versions kept:   $($tot.Kept)   (in Earlier versions\$stamp)"
            "Checked against original: $($tot.Verified)"
            ''
            'Latest\            newest copy of every Claude folder (nothing is ever removed from here)'
            'Earlier versions\  older copies, one folder per run that replaced something'
            '_logs\             backup-log.txt has one line per run; runs\ has every file each run copied'
        )
        [System.IO.File]::WriteAllLines((Join-Path $BackupRoot 'LAST RUN.txt'), $last)
        $mapResult = ''
        try { $mapResult = [string](Build-FileMap) } catch { $mapResult = "not built: $($_.Exception.Message)" }
        Add-Content -LiteralPath (Join-Path $BackupRoot 'LAST RUN.txt') -Value @('', "File life map: $mapResult", "   (Documents\Claude Archive\File life map\File life map.html)")
        Add-Content -LiteralPath (Join-Path $LogRoot 'backup-log.txt') -Value ("                     map: $mapResult")
        if ($stoppedForSpace) { Show-Alert "Backup stopped: the drive is nearly full. Open Documents\Claude Archive\Auto backup\LAST RUN.txt" }
    }
} catch {
    $err = "Backup run crashed: $($_.Exception.Message)"
    try {
        [void][System.IO.Directory]::CreateDirectory($LogRoot)
        Add-Content -LiteralPath (Join-Path $LogRoot 'backup-log.txt') -Value "$((Get-Date).ToString('yyyy-MM-dd HH.mm.ss'))  $err"
    } catch { }
    if (-not $DryRun) { Show-Alert $err } else { Write-Output $err }
} finally {
    $again = (-not $DryRun) -and (Test-Path -LiteralPath $runAgainFlag)
    if ($again) { Remove-Item -LiteralPath $runAgainFlag -Force -ErrorAction SilentlyContinue }   # this script's own note, not your files
    $mutex.ReleaseMutex()
    $mutex.Dispose()
    if ($again) {
        # the extra pass counts as "after a reply", so the map's 10-minute spacing still applies
        Start-Process -FilePath 'powershell.exe' -WindowStyle Hidden -ArgumentList @(
            '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', ('"' + $PSCommandPath + '"'), '-Hook', 'Stop')
    }
}
