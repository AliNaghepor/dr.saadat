[CmdletBinding()]
param([string]$BundleRoot = "artifacts/offline")

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$root = if ([System.IO.Path]::IsPathRooted($BundleRoot)) {
    [System.IO.Path]::GetFullPath($BundleRoot)
} else {
    [System.IO.Path]::GetFullPath((Join-Path (Get-Location) $BundleRoot))
}

# The build host only needs a compatible Python 3.14 interpreter.
# The exact 3.14.10 installer below is the runtime shipped to target machines.
$pythonLauncher = Get-Command "py.exe" -ErrorAction SilentlyContinue
if (-not $pythonLauncher) {
    throw "A connected build machine with Python 3.14.x and the Windows py launcher is required."
}
$pythonVersion = & py -3.14 -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
if ($LASTEXITCODE -ne 0 -or $pythonVersion -notmatch '^3\.14\.\d+$') {
    throw "A Python 3.14.x interpreter is required on the connected build machine; found '$($pythonVersion.Trim())'."
}
[CmdletBinding()]
param([string]$BundleRoot = "artifacts/offline")

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$root = if ([System.IO.Path]::IsPathRooted($BundleRoot)) {
    [System.IO.Path]::GetFullPath($BundleRoot)
} else {
    [System.IO.Path]::GetFullPath((Join-Path (Get-Location) $BundleRoot))
}

# Validate the build host before touching an existing, potentially usable bundle.
$pythonLauncher = Get-Command "py.exe" -ErrorAction SilentlyContinue
if (-not $pythonLauncher) {
    throw "A connected build machine with Python 3.14.10 and the Windows py launcher is required."
}
$pythonVersion = & py -3.14 -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
if ($LASTEXITCODE -ne 0 -or $pythonVersion.Trim() -ne "3.14.10") {
    throw "Python 3.14.10 is required on the connected build machine; found '$($pythonVersion.Trim())'."
}
