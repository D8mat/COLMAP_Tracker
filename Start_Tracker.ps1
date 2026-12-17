$ErrorActionPreference = 'Stop'
$trackerRoot = $PSScriptRoot
$trackerConfigPath = Join-Path $trackerRoot 'config.json'
if (-not (Test-Path -LiteralPath $trackerConfigPath)) { throw 'Run Setup.cmd and configure config.json first.' }
$trackerConfig = Get-Content -LiteralPath $trackerConfigPath -Raw | ConvertFrom-Json
$trackerPython = [string]$trackerConfig.python
if (-not [System.IO.Path]::IsPathRooted($trackerPython)) { $trackerPython = Join-Path $trackerRoot $trackerPython }
if (-not (Test-Path -LiteralPath $trackerPython)) { throw 'Run Setup.cmd or set the Python executable in config.json.' }
# Existing environments skip Setup.cmd after a Git update.
$consolePython = Join-Path (Split-Path -Parent $trackerPython) 'python.exe'
if (Test-Path -LiteralPath $consolePython -PathType Leaf) {
    & $consolePython (Join-Path $trackerRoot 'app/tool_paths.py') --startup
    if ($LASTEXITCODE -ne 0) {
        Write-Warning 'Tool setup failed. See README.md or select the missing executable when starting tracking.'
    }
}
Start-Process -FilePath $trackerPython -ArgumentList @(('"' + (Join-Path $trackerRoot 'app/desktop.py') + '"')) -WorkingDirectory $trackerRoot
