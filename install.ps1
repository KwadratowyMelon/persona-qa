<#
.SYNOPSIS
    Install Persona-QA into a target project directory (Windows PowerShell).
.EXAMPLE
    .\install.ps1 -Target C:\path\to\my-web-app
#>
param(
    [Parameter(Mandatory = $false, Position = 0)]
    [string]$Target = (Get-Location).Path
)

$ErrorActionPreference = "Stop"
$TargetRoot = (Resolve-Path $Target).Path
$AssetsDir  = Join-Path $PSScriptRoot "skills\qa-init\assets"

Write-Host "[Persona-QA] Installing harness into $TargetRoot ..." -ForegroundColor Cyan

New-Item -ItemType Directory -Force (Join-Path $TargetRoot "qa"), (Join-Path $TargetRoot ".claude\skills") | Out-Null

foreach ($f in Get-ChildItem (Join-Path $AssetsDir "qa") -File) {
    $dest = Join-Path $TargetRoot "qa\$($f.Name)"
    if ($f.Name -in @("qa.config.json", "roles.json", "project-context.md") -and (Test-Path $dest)) {
        Write-Host "  Keeping existing $($f.Name)" -ForegroundColor DarkGray
    } else {
        Copy-Item $f.FullName $dest -Force
    }
}

$mcpDest = Join-Path $TargetRoot ".mcp.json"
if (-not (Test-Path $mcpDest)) {
    Copy-Item (Join-Path $AssetsDir "mcp.json") $mcpDest
}

foreach ($skill in Get-ChildItem (Join-Path $PSScriptRoot "skills") -Directory) {
    $sDest = Join-Path $TargetRoot ".claude\skills\$($skill.Name)"
    if (Test-Path $sDest) { Remove-Item -Recurse -Force $sDest }
    Copy-Item $skill.FullName $sDest -Recurse -Force
}

$gi = Join-Path $TargetRoot ".gitignore"
$giText = if (Test-Path $gi) { Get-Content $gi -Raw } else { "" }
$addLines = @()
if ($giText -notmatch "qa/local")    { $addLines += "/qa/local/" }
if ($giText -notmatch "qa/security") { $addLines += "/qa/security/" }
if ($addLines.Count -gt 0) {
    Add-Content -Path $gi -Value ("`n# Persona-QA local state`n" + ($addLines -join "`n") + "`n")
}

Write-Host "[Persona-QA] Installed! Open Claude Code in $TargetRoot and run /qa-init (or .\qa\run.ps1 setup)." -ForegroundColor Green
