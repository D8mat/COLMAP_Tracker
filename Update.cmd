@echo off
setlocal
set "TRACKER_UPDATE=%~f0"
(
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$code=[IO.File]::ReadAllText($env:TRACKER_UPDATE); & ([scriptblock]::Create(($code -split ('# POWER'+'SHELL-BEGIN'),2)[1]))"
if errorlevel 1 (
    echo Update failed. Read the message above.
    pause
    exit /b 1
)
echo Update complete. Run Start_Tracker.cmd.
pause
exit /b 0
)
# POWERSHELL-BEGIN
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $env:TRACKER_UPDATE
Set-Location -LiteralPath $root
if (!(Test-Path -LiteralPath 'app\desktop.py') -or !(Test-Path -LiteralPath 'Start_Tracker.cmd')) {
    throw 'Place Update.cmd in the ALIEN TRACKER folder beside Start_Tracker.cmd.'
}
Write-Host 'Close ALIEN TRACKER before updating.'
if (Test-Path -LiteralPath '.git') {
    $changes = git status --porcelain --untracked-files=no
    if ($LASTEXITCODE -ne 0 -or $changes) { throw 'Check Git status. Save local edits before updating.' }
    $remote = git remote get-url origin
    if ($LASTEXITCODE -ne 0 -or $remote -notmatch '^(https://github\.com/|git@github\.com:)D8mat/COLMAP_Tracker(\.git)?/?$') {
        throw 'Unexpected origin. Check git remote -v.'
    }
    $branch = git branch --show-current
    if ($branch -notin @('main','macos-apple-silicon')) { throw 'Switch to main or macos-apple-silicon first.' }
    git pull --ff-only origin $branch
    if ($LASTEXITCODE -ne 0) { throw 'Git update failed.' }
} else {
    $branch = if ((Split-Path -Leaf $root) -like '*-macos-apple-silicon') {'macos-apple-silicon'} else {'main'}
    $work = Join-Path $env:TEMP ('AlienUpdate-' + [guid]::NewGuid())
    $backup = Join-Path $root ('.setup\backup-' + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $work | Out-Null
    $zip = Join-Path $work 'tracker.zip'
    $ProgressPreference = 'SilentlyContinue'
    Write-Host "Downloading $branch from GitHub..."
    Invoke-WebRequest -UseBasicParsing -Uri "https://codeload.github.com/D8mat/COLMAP_Tracker/zip/refs/heads/$branch" -OutFile $zip
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($zip,$work)
    $source = Join-Path $work "COLMAP_Tracker-$branch"
    foreach ($required in 'app\desktop.py','Setup.ps1','Start_Tracker.cmd','requirements.txt') {
        if (!(Test-Path -LiteralPath (Join-Path $source $required) -PathType Leaf)) { throw "Missing $required in download." }
    }
    $files = Get-ChildItem -LiteralPath $source -Recurse -File | ForEach-Object {
        $rel = $_.FullName.Substring($source.Length+1)
        if ($rel -match '^(app\\.+|desktop\.py|README\.md|requirements\.txt|config\.example\.json|Setup\.(cmd|ps1)|Start_Tracker\.(cmd|ps1)|Update\.cmd)$') {
            $dest = Join-Path $root $rel
            if (Test-Path -LiteralPath $dest) {
                if ([Convert]::ToBase64String([IO.File]::ReadAllBytes($dest)) -ceq [Convert]::ToBase64String([IO.File]::ReadAllBytes($_.FullName))) { return }
                $saved = Join-Path $backup $rel
                [IO.Directory]::CreateDirectory((Split-Path -Parent $saved)) | Out-Null
                [IO.File]::Copy($dest,$saved)
            }
            [pscustomobject]@{Source=$_.FullName; Target=$dest}
        }
    }
    if (Test-Path -LiteralPath $backup) { Write-Host "Previous files saved in $backup" }
    foreach ($file in $files) {
        [IO.Directory]::CreateDirectory((Split-Path -Parent $file.Target)) | Out-Null
        [IO.File]::Copy($file.Source,$file.Target,$true)
    }
}
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1
if ($LASTEXITCODE -ne 0) { throw 'Setup failed. Check the errors above.' }
