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
$BackupRoot = Join-Path $TargetRoot (".persona-qa-backup\" + (Get-Date -Format "yyyyMMdd-HHmmss"))

# Anything we are about to replace is moved here first, never deleted.
function Backup-Existing([string]$Path, [string]$Rel) {
    $dest = Join-Path $BackupRoot $Rel
    New-Item -ItemType Directory -Force (Split-Path $dest -Parent) | Out-Null
    Move-Item $Path $dest
    Write-Host "  Backed up existing $Rel -> $dest" -ForegroundColor Yellow
}

function Get-TreeHash([string]$Dir) {
    (Get-ChildItem $Dir -Recurse -File | Sort-Object { $_.FullName.Substring($Dir.Length) } |
        ForEach-Object { $_.FullName.Substring($Dir.Length) + ":" + (Get-FileHash $_.FullName).Hash }) -join "|"
}

foreach ($f in Get-ChildItem (Join-Path $AssetsDir "qa") -File) {
    $dest = Join-Path $TargetRoot "qa\$($f.Name)"
    if ($f.Name -in @("qa.config.json", "roles.json", "project-context.md") -and (Test-Path $dest)) {
        Write-Host "  Keeping existing $($f.Name)" -ForegroundColor DarkGray
    } else {
        if ((Test-Path $dest) -and (Get-FileHash $dest).Hash -ne (Get-FileHash $f.FullName).Hash) {
            Backup-Existing $dest "qa\$($f.Name)"
        }
        Copy-Item $f.FullName $dest -Force
    }
}

$mcpDest = Join-Path $TargetRoot ".mcp.json"
if (-not (Test-Path $mcpDest)) {
    Copy-Item (Join-Path $AssetsDir "mcp.json") $mcpDest
}

foreach ($skill in Get-ChildItem (Join-Path $PSScriptRoot "skills") -Directory) {
    $sDest = Join-Path $TargetRoot ".claude\skills\$($skill.Name)"
    if (Test-Path $sDest) {
        if ((Get-TreeHash $sDest) -eq (Get-TreeHash $skill.FullName)) { Remove-Item -Recurse -Force $sDest }
        else { Backup-Existing $sDest ".claude\skills\$($skill.Name)" }
    }
    Copy-Item $skill.FullName $sDest -Recurse -Force
}

$gi = Join-Path $TargetRoot ".gitignore"
$giText = if (Test-Path $gi) { Get-Content $gi -Raw } else { "" }
$addLines = @()
if ($giText -notmatch "qa/local")    { $addLines += "/qa/local/" }
if ($giText -notmatch "qa/security") { $addLines += "/qa/security/" }
if ($giText -notmatch "persona-qa-backup") { $addLines += "/.persona-qa-backup/" }
if ($addLines.Count -gt 0) {
    Add-Content -Path $gi -Value ("`n# Persona-QA local state`n" + ($addLines -join "`n") + "`n")
}

# Pre-approve the tools the QA skills use, so no workflow stops at a permission prompt.
if (Get-Command python -ErrorAction SilentlyContinue) {
    & python (Join-Path $TargetRoot "qa\qa_cli.py") install-claude-settings | Out-Null
}

Write-Host "[Persona-QA] Installed! Open Claude Code in $TargetRoot and run /qa-init (or .\qa\run.ps1 setup)." -ForegroundColor Green
