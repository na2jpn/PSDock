$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$psdockPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $psdockPython)) {
    $psdockBootstrap = $null
    $psdockBootstrapArgs = @()
    if (Get-Command python -ErrorAction SilentlyContinue) {
        & python -c "import sys; assert sys.version_info >= (3,12); assert sys.maxsize > 2**32"
        if ($LASTEXITCODE -eq 0) { $psdockBootstrap = 'python' }
    }
    if (-not $psdockBootstrap -and (Get-Command py -ErrorAction SilentlyContinue)) {
        & py -3.12 -c "import sys; assert sys.maxsize > 2**32"
        if ($LASTEXITCODE -eq 0) { $psdockBootstrap = 'py'; $psdockBootstrapArgs = @('-3.12') }
    }
    if (-not $psdockBootstrap) { throw 'Python 3.12 or later (64-bit) is required to build PSDock.' }
    & $psdockBootstrap @psdockBootstrapArgs -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' }
}
& $psdockPython -c "import sys; assert sys.version_info >= (3,12); assert sys.maxsize > 2**32"
if ($LASTEXITCODE -ne 0) { throw 'The existing .venv needs Python 3.12 or later (64-bit).' }
& $psdockPython -m pip install -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
& $psdockPython tools/verify_hamlib.py
if ($LASTEXITCODE -ne 0) { throw 'Bundled Hamlib verification failed; extract the complete source ZIP again.' }
& $psdockPython -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw 'Tests failed' }
& $psdockPython tools/build.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
Write-Host 'Build complete. See release/PSDock and the versioned WINDOWS ZIP in release.'
