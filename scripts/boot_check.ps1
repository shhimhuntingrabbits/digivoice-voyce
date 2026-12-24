# Digivoice: boot an image from reset in digikit's emulator, headless, and report.
# Runs stock 1.11 first as a control, then the image. Writes a new results file
# in firmware\boot_checks; never changes or deletes anything else.
#
# Uses digikit's boot_gate (https://github.com/ElekLabs/digikit, AGPL-3.0-or-later),
# and the two fault watches dnfw uses for OS 1.11 (scripts/boot_gate_pairs.py in
# https://github.com/angellinares/dn2_firmware_explore): the firmware's fault
# reporter (0x4011ea6a) and the uploader's refusal (0x400cf678).

param(
    [string]$Image = "",
    [string]$Stock = "firmware\stock\Digitone_II_OS1.11.syx",
    [string]$Gate  = "external\digikit\target\release\examples\boot_gate.exe"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path $Gate)) { throw "boot_gate not found at $Gate (build it first, see README)" }
if ($Image -eq "") {
    $Image = (Get-ChildItem firmware\builds\*.syx | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName
}
if (-not (Test-Path $Image)) { throw "Image not found: $Image" }

$watches = @("0x4011ea6a", "0x400cf678")
New-Item -ItemType Directory -Force -Path firmware\boot_checks | Out-Null
$stamp = Get-Date -Format "yyMMdd-HHmmss"
$report = "firmware\boot_checks\boot_$stamp.txt"

$allOk = $true
foreach ($img in @($Stock, $Image)) {
    foreach ($w in $watches) {
        Write-Host "Booting $(Split-Path -Leaf $img), watching $w ... (can take a few minutes)"
        $out = & $Gate $img --watch $w 2>&1
        $json = ($out | Where-Object { "$_".StartsWith("{") } | Select-Object -Last 1)
        $line = "$(Split-Path -Leaf $img)  watch $w  exit $LASTEXITCODE  $json"
        Add-Content -Path $report -Value $line
        Write-Host $line
        if ($LASTEXITCODE -ne 0) { $allOk = $false }
    }
}

if ($allOk) {
    Write-Host "`nBOOTED: stock and image both reached the main UI with no fault hits. Results: $report"
} else {
    Write-Host "`nNOT OK: at least one run did not boot cleanly (exit 1 = fault, 2 = no UI). Results: $report"
}
