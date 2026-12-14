# pl80e-print setup. From this folder:
#
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1
#
# Makes .venv, installs packages, renders a test label (no paper), finds your printer
# over Bluetooth and saves its address, then checks it (no paper). Safe to re-run.

$ErrorActionPreference = 'Stop'
$dir = $PSScriptRoot
Set-Location $dir
function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }

Step 'Python'
$py = $null
foreach ($c in @('py -3.13', 'py -3.12', 'py -3.11', 'python')) {
    $exe, $arg = $c -split ' ', 2
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
    $v = & $exe $arg -c "import sys; print(sys.version_info >= (3, 11))" 2>$null
    if ($v -eq 'True') { $py = @($exe) + @($arg | Where-Object { $_ }); break }
}
if (-not $py) { throw 'Python 3.11 or newer is needed: https://www.python.org/downloads/ . Then re-run.' }
Write-Host "using: $($py -join ' ')"

Step 'Virtual environment and packages'
$venvPy = Join-Path $dir '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) { & $py[0] $py[1..9] -m venv (Join-Path $dir '.venv') }
& $venvPy -m pip install --quiet --disable-pip-version-check -r (Join-Path $dir 'requirements.txt')
if ($LASTEXITCODE) { throw 'pip install failed' }

Step 'Render test (no paper)'
& $venvPy (Join-Path $dir 'note_printer.py') --dry-run (Join-Path $dir 'setup-test.png') "Morning:`n[ ] setup test"
if ($LASTEXITCODE) { throw 'rendering failed' }

Step 'Find the printer (no paper)'
Write-Host 'Turn the printer on. If it is not listed, add it once in Windows Settings > Bluetooth & devices.'
& $venvPy (Join-Path $dir 'note_printer.py') --scan
$found = -not $LASTEXITCODE

Step 'Check the printer (no paper)'
$ok = $false
if ($found) {
    & $venvPy (Join-Path $dir 'note_printer.py') --check
    $ok = -not $LASTEXITCODE
}
if (-not $ok) { Write-Warning 'Printer not reachable. Turn it on, bring it close, and re-run setup.' }

$cfgPy = $venvPy -replace '\', '/'
$cfgSrv = (Join-Path $dir 'mcp_server.py') -replace '\', '/'
Write-Host @"

To use it from an AI agent, add this MCP server (Claude Desktop: claude_desktop_config.json,
Hermes: config.yaml under mcp_servers:). Use forward slashes:

  command: $cfgPy
  args: [$cfgSrv]

Or try it by hand:  $venvPy note_printer.py "Hello"
"@
if ($ok) { Write-Host 'Setup complete.' -ForegroundColor Green } else { Write-Host 'Setup done except the printer.' -ForegroundColor Yellow }
