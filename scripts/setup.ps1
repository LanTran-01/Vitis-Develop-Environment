param(
    [switch]$Force
)

$ErrorActionPreference = "Stop"

# Also support --force passed via setup.bat
if ($args -contains "--force" -or $args -contains "-f") {
    $Force = $true
}

$Root     = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$ToolsDir = Join-Path $Root "tools"
$DlDir    = Join-Path $ToolsDir "_downloads"

$PythonUrl     = "https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip"
$NinjaUrl      = "https://github.com/ninja-build/ninja/releases/download/v1.12.1/ninja-win.zip"
$ArmGccUrl     = "https://developer.arm.com/-/media/Files/downloads/gnu/11.2-2022.02/binrel/gcc-arm-11.2-2022.02-mingw-w64-i686-aarch64-none-elf.zip"
$EmbeddedSwUrl = "https://github.com/Xilinx/embeddedsw/archive/refs/tags/xilinx_v2022.2.zip"

function Say([string]$Msg) {
    Write-Host "==> $Msg" -ForegroundColor Cyan
}

function Download-File([string]$Url, [string]$OutFile) {
    if ((Test-Path $OutFile) -and -not $Force) {
        return
    }
    Say "Downloading $(Split-Path -Leaf $OutFile) ..."
    & curl.exe -L --fail --retry 3 --retry-delay 2 -o $OutFile $Url
    if ($LASTEXITCODE -ne 0) {
        if (Test-Path $OutFile) { Remove-Item -Force $OutFile }
        throw "Download failed ($LASTEXITCODE): $Url"
    }
}

function Extract-Zip([string]$ZipPath, [string]$DestDir) {
    if (Test-Path $DestDir) {
        Remove-Item -Recurse -Force $DestDir
    }
    New-Item -ItemType Directory -Force -Path $DestDir | Out-Null
    & tar.exe -xf $ZipPath -C $DestDir
    if ($LASTEXITCODE -ne 0) {
        Say "tar.exe failed, falling back to Expand-Archive..."
        Expand-Archive -Path $ZipPath -DestinationPath $DestDir -Force
    }
}

function Flatten-SingleSubdir([string]$Dir) {
    $items = @(Get-ChildItem -Force $Dir)
    if ($items.Count -eq 1 -and $items[0].PSIsContainer) {
        $inner = $items[0].FullName
        $tmp   = "$Dir._tmp_flatten"
        if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
        Move-Item -Path $inner -Destination $tmp
        Remove-Item -Recurse -Force $Dir
        Move-Item -Path $tmp -Destination $Dir
    }
}

New-Item -ItemType Directory -Force -Path $ToolsDir | Out-Null
New-Item -ItemType Directory -Force -Path $DlDir | Out-Null

# 1. Portable Python 3.11.9 (embeddable)
$PythonDir = Join-Path $ToolsDir "python"
$PythonExe = Join-Path $PythonDir "python.exe"
if ($Force -or -not (Test-Path $PythonExe)) {
    $zip = Join-Path $DlDir "python-3.11.9-embed-amd64.zip"
    Download-File $PythonUrl $zip
    Say "Extracting portable Python -> tools\python"
    Extract-Zip $zip $PythonDir
    # Allow importing scripts\py modules cleanly
    $pth = Join-Path $PythonDir "python311._pth"
    if (Test-Path $pth) {
        $content = Get-Content $pth -Raw
        if ($content -notmatch "scripts\\py") {
            Add-Content -Path $pth -Value "`r`n..\..\scripts\py"
        }
    }
} else {
    Say "Portable Python already installed (tools\python)"
}

# 2. Portable Ninja
$NinjaDir = Join-Path $ToolsDir "ninja"
$NinjaExe = Join-Path $NinjaDir "ninja.exe"
if ($Force -or -not (Test-Path $NinjaExe)) {
    $zip = Join-Path $DlDir "ninja-win.zip"
    Download-File $NinjaUrl $zip
    Say "Extracting portable Ninja -> tools\ninja"
    Extract-Zip $zip $NinjaDir
} else {
    Say "Portable Ninja already installed (tools\ninja)"
}

# 3. Portable Arm GNU Toolchain (aarch64-none-elf 11.2-2022.02)
$GccDir = Join-Path $ToolsDir "arm-gnu-toolchain"
$GccExe = Join-Path $GccDir "bin\aarch64-none-elf-gcc.exe"
if ($Force -or -not (Test-Path $GccExe)) {
    $zip = Join-Path $DlDir "gcc-arm-11.2-2022.02-aarch64-none-elf.zip"
    Download-File $ArmGccUrl $zip
    Say "Extracting Arm GNU Toolchain -> tools\arm-gnu-toolchain (this takes ~1-2 min)..."
    Extract-Zip $zip $GccDir
    Flatten-SingleSubdir $GccDir
} else {
    Say "Arm GNU Toolchain already installed (tools\arm-gnu-toolchain)"
}

# 4. Xilinx EmbeddedSW (xilinx_v2022.2)
$EswDir   = Join-Path $ToolsDir "embeddedsw"
$EswCheck = Join-Path $EswDir "lib\bsp\standalone\src\arm\ARMv8\64bit\gcc\boot.S"
if ($Force -or -not (Test-Path $EswCheck)) {
    $zip = Join-Path $DlDir "embeddedsw-xilinx_v2022.2.zip"
    Download-File $EmbeddedSwUrl $zip
    Say "Extracting Xilinx EmbeddedSW xilinx_v2022.2 -> tools\embeddedsw ..."
    Extract-Zip $zip $EswDir
    Flatten-SingleSubdir $EswDir
} else {
    Say "Xilinx EmbeddedSW already installed (tools\embeddedsw)"
}

# Clean up downloaded zip archives to save disk space
if (Test-Path $DlDir) {
    Remove-Item -Recurse -Force $DlDir
}

# Verify all tools
Say "Verifying installed tools..."
$pyVer    = & $PythonExe --version 2>&1
$ninjaVer = & $NinjaExe --version 2>&1
$gccVer   = (& $GccExe --version 2>&1 | Select-Object -First 1)
if (-not (Test-Path $EswCheck)) {
    throw "EmbeddedSW verification failed: missing $EswCheck"
}

Write-Host ""
Write-Host "Setup complete! Installed portable tools in tools\:" -ForegroundColor Green
Write-Host "  Python     : $pyVer"
Write-Host "  Ninja      : $ninjaVer"
Write-Host "  Arm GCC    : $gccVer"
Write-Host "  EmbeddedSW : xilinx_v2022.2 ($EswDir)"
Write-Host ""
Write-Host "Next steps:"
Write-Host "  1. Drop your .xsa file into hw\"
Write-Host "  2. Run .\scripts\xsa_info.bat"
Write-Host "  3. Run .\scripts\build_platform.bat"
Write-Host "  4. Put your code in src\ and run .\scripts\build_app.bat"
