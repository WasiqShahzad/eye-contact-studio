# Guided installation. Obtain the NVIDIA SDK Core yourself and review its terms first.
param([switch]$SkipFeatures, [switch]$SkipBuild, [string]$SampleRef = '', [switch]$CMakePolicyCompat)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$sdk = Join-Path $root 'data\ar-sdk'
$vendor = Join-Path $root 'src\vendor\ar-sdk-samples'
function Run-Native([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed (exit $LASTEXITCODE). Read the error above." }
}
if (-not [Environment]::Is64BitOperatingSystem -or $env:OS -ne 'Windows_NT') { throw 'Windows x64 is required.' }
Write-Host "Eye Contact Studio | Guided setup`nVersion 1.0.0`nProject: $root" -ForegroundColor Cyan
foreach ($name in @('py', 'git', 'cmake', 'pwsh')) { if (-not (Get-Command $name -ErrorAction SilentlyContinue)) { throw "$name is missing. Install the prerequisites in README.md, then open a new terminal." } }
Run-Native 'git' @('lfs', 'version')
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if (-not $SkipBuild) {
    if (-not (Test-Path $vswhere)) { throw 'Visual Studio 2022 Build Tools not found. Install Desktop development with C++ first.' }
    $vs = & $vswhere -version '[17.0,18.0)' -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if (-not $vs) { throw 'Visual Studio 2022 x64 C++ tools missing. Modify the installation to add them.' }
}
Run-Native 'py' @('-3.12', '-c', 'import struct; assert struct.calcsize(chr(80))==8; print(64)')
Run-Native 'py' @('-3.12', '-m', 'pip', 'install', '-r', (Join-Path $root 'requirements.txt'))
$ffmpegLocal = Join-Path $root 'data\ffmpeg\bin\ffmpeg.exe'
$ffprobeLocal = Join-Path $root 'data\ffmpeg\bin\ffprobe.exe'
if (-not ((Test-Path $ffmpegLocal) -or (Get-Command ffmpeg -ErrorAction SilentlyContinue)) -or -not ((Test-Path $ffprobeLocal) -or (Get-Command ffprobe -ErrorAction SilentlyContinue))) {
    Write-Host 'FFmpeg/FFprobe missing. Install from https://ffmpeg.org/download.html or use winget install --id Gyan.FFmpeg -e. Open a new terminal afterward.' -ForegroundColor Yellow
    throw 'Complete FFmpeg setup before continuing.'
}
$featureScript = Join-Path $sdk 'features\install_feature.ps1'
if (-not (Test-Path $featureScript)) { throw "NVIDIA SDK Core is missing. Download Windows x64 SDK Core from https://catalog.ngc.nvidia.com/orgs/nvidia/maxine/resources/ar_sdk_core/- and extract to $sdk. The features and bin folders must be directly inside it." }
if (-not $SkipFeatures) {
    if (-not (Get-Command ngc -ErrorAction SilentlyContinue)) { throw 'NGC CLI missing. Follow README account and CLI setup.' }
    Write-Host 'The NVIDIA installer will download GPU-specific models and runtime libraries from NGC. Review NVIDIA terms before proceeding.'
    if ((Read-Host 'Type YES to continue with the NVIDIA installer').Trim() -ne 'YES') { throw 'Installation stopped before the NVIDIA download.' }
    $secret = Read-Host 'Enter your own NVIDIA NGC personal API key (hidden)' -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
    $oldKey = $env:NGC_CLI_API_KEY
    try {
        $env:NGC_CLI_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
        Push-Location (Split-Path $featureScript)
        try {
            # A child PowerShell isolates the vendor script and its exit code.
            $featureShell = if (Get-Command pwsh -ErrorAction SilentlyContinue) { 'pwsh' } else { 'powershell.exe' }
            Run-Native $featureShell @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $featureScript, '-features', 'nvargazeredirection,nvarlandmarkdetection,nvarfaceboxdetection')
        } finally { Pop-Location }
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
        $secret.Dispose()
        if ($null -eq $oldKey) { Remove-Item Env:NGC_CLI_API_KEY -ErrorAction SilentlyContinue } else { $env:NGC_CLI_API_KEY = $oldKey }
    }
}
if (-not $SkipBuild) {
    if (-not (Test-Path (Join-Path $vendor '.git'))) {
        if (Test-Path $vendor) { throw "Sample directory exists but is not a Git checkout: $vendor. Move it aside and retry." }
        New-Item -ItemType Directory -Force (Split-Path $vendor) | Out-Null
        Run-Native 'git' @('clone', 'https://github.com/NVIDIA-Maxine/AR-SDK-Samples.git', $vendor)
    }
    Push-Location $vendor
    try {
        if ($SampleRef) { Run-Native 'git' @('checkout', $SampleRef) }
        Run-Native 'git' @('lfs', 'install', '--local')
        Run-Native 'git' @('lfs', 'pull')
        Run-Native 'git' @('rev-parse', 'HEAD')
        
        $cmakeArgs = @('-S', '.', '-B', 'build', '-G', 'Visual Studio 17 2022', '-A', 'x64', "-DARSDK_ROOT=$sdk")
        if ($CMakePolicyCompat) { $cmakeArgs += '-DCMAKE_POLICY_VERSION_MINIMUM=3.5' }
        Run-Native 'cmake' $cmakeArgs
        Run-Native 'cmake' @('--build', 'build', '--config', 'Release', '--target', 'GazeRedirectionApp')
    } finally { Pop-Location }
}
Push-Location $root
try { Run-Native 'py' @('-3.12', 'main.py', '--check') } finally { Pop-Location }
Write-Host 'Setup paths found. Run py -3.12 main.py and test a short clip. GPU inference is not verified by this script.' -ForegroundColor Cyan
