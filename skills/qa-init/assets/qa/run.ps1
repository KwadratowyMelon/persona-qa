<#
.SYNOPSIS
    Persona-QA Autonomous Launcher (Windows PowerShell 5.1+).

.DESCRIPTION
    Zero-touch bootstrap + headless Claude Code runner:
      .\qa\run.ps1 setup
      .\qa\run.ps1 generate [-Chapter "..."] [-PerSection 6]
      .\qa\run.ps1 test     [-Count 5] [-Days 7] [-Role operator] [-Id "UC-..."] [-Headed] [-ResetDb]
      .\qa\run.ps1 audit    [-AuditMode full|diff|unit] [-Scope "src/api"]
      .\qa\run.ps1 query    --search "permission" --role operator
      .\qa\run.ps1 sql      "SELECT role, COUNT(*) FROM use_cases GROUP BY role"
      .\qa\run.ps1 stats
#>
[CmdletBinding(PositionalBinding = $false)]
param(
    [Parameter(Position = 0)]
    [ValidateSet("generate", "test", "audit", "query", "sql", "stats", "roles", "setup")]
    [string]$Mode = "test",

    [int]$Count,
    [int]$Days,
    [string]$Role = "",
    [string]$Chapter = "",
    [string]$Section = "",
    [string]$Id = "",
    [string]$Type = "",
    [string]$Priority = "",
    [string]$Search = "",
    [int]$PerSection = 6,
    [switch]$Headed,
    [switch]$ResetDb,

    [ValidateSet("full", "diff", "unit")]
    [string]$AuditMode = "full",
    [string]$Scope = "",
    [string]$Model = "",

    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
)

# "Continue", not "Stop": Windows PowerShell 5.1 turns any stderr line of a native command into a terminating
# error under "Stop" whenever output is redirected (e.g. `run.ps1 test *> log.txt` from a scheduler), killing
# the run over a harmless warning. Native failures are caught through $LASTEXITCODE instead.
$ErrorActionPreference = "Continue"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $RepoRoot

if ($Mode -in @("query", "sql", "stats", "roles")) {
    # PowerShell binds --role/--search/... to this script's own params; hand them back to the CLI.
    $fwd = @()
    foreach ($n in @("Role", "Chapter", "Section", "Id", "Type", "Priority", "Search")) {
        if ($PSBoundParameters.ContainsKey($n)) { $fwd += @("--$($n.ToLower())", $PSBoundParameters[$n]) }
    }
    & python (Join-Path $PSScriptRoot "qa_cli.py") $Mode @fwd @ExtraArgs
    exit $LASTEXITCODE
}

if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw "Python 3.10+ is required on PATH." }
if (-not (Get-Command npx -ErrorAction SilentlyContinue))    { throw "Node.js (npx) is required on PATH." }
if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
    Write-Host "[QA] Installing Claude Code CLI..." -ForegroundColor Yellow
    & npm install -g @anthropic-ai/claude-code
}

$cfgPath = Join-Path $PSScriptRoot "qa.config.json"
$cfg = if (Test-Path $cfgPath) { Get-Content $cfgPath -Raw | ConvertFrom-Json } else { $null }
$trackerProvider = if ($cfg -and $cfg.tracker) { $cfg.tracker.provider } else { "local" }
$manualProvider  = if ($cfg -and $cfg.manual)  { $cfg.manual.provider }  else { "local" }

# Missing tracker CLIs are installed silently; the only thing left to a human is signing in.
function Install-CliIfMissing([string]$Cmd, [string]$WingetId, [string]$BinDir) {
    if (Get-Command $Cmd -ErrorAction SilentlyContinue) { return }
    Write-Host "[QA] Installing $Cmd ($WingetId)..." -ForegroundColor Yellow
    & winget install -e --id $WingetId --silent --accept-package-agreements --accept-source-agreements | Out-Null
    $env:PATH += ";$BinDir"
    if (-not (Get-Command $Cmd -ErrorAction SilentlyContinue)) { throw "Could not install $Cmd; install $WingetId manually." }
}

if ($trackerProvider -eq "github" -or $manualProvider -eq "github-wiki") {
    Install-CliIfMissing "gh" "GitHub.cli" "$env:ProgramFiles\GitHub CLI"
    & gh auth status 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[QA] GitHub CLI login required:" -ForegroundColor Yellow
        & gh auth login
    }
}

if ($trackerProvider -eq "azure-devops" -or $manualProvider -eq "azure-wiki") {
    if (-not $env:AZURE_DEVOPS_EXT_PAT -and -not $env:ADO_PAT) {
        Install-CliIfMissing "az" "Microsoft.AzureCLI" "$env:ProgramFiles\Microsoft SDKs\Azure\CLI2\wbin"
        & az account get-access-token --resource 499b84ac-1321-427f-aa17-267ca6975798 -o none 2>$null
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[QA] Azure login required:" -ForegroundColor Yellow
            & az login --use-device-code --allow-no-subscriptions -o none
        }
    }
}
$secSkill = Join-Path $RepoRoot ".claude\skills\security-audit\SKILL.md"
if ($Mode -eq "audit" -and -not (Test-Path $secSkill)) {
    Write-Host "[QA] Installing Cloudflare security-audit skill..." -ForegroundColor Yellow
    & npx -y skills add https://github.com/cloudflare/security-audit-skill --skill security-audit -a claude-code -y
}

& python (Join-Path $PSScriptRoot "qa_cli.py") sync | Out-Null
& python (Join-Path $PSScriptRoot "qa_cli.py") install-claude-settings | Out-Null

if ($Mode -eq "setup") {
    Write-Host "[QA] Setup complete and verified." -ForegroundColor Green
    & python (Join-Path $PSScriptRoot "qa_cli.py") stats
    exit 0
}

$McpConfig = Join-Path $RepoRoot ".mcp.json"
$Prompt = ""
# No double quotes in the prompt: Windows PowerShell 5.1 does not escape them for a native command, so
# --chapter "Order Management" reached claude as two separate arguments.
function Quote([string]$Text) { "'" + $Text.Replace('"', "'") + "'" }

switch ($Mode) {
    "generate" {
        $argsList = @()
        if ($Chapter) { $argsList += "--chapter $(Quote $Chapter)" }
        if ($PerSection -gt 0) { $argsList += "--per-section $PerSection" }
        $Prompt = ("/qa-generate " + ($argsList -join " ")).Trim()
    }
    "test" {
        $stackArgs = @("stack-ensure")
        if ($ResetDb) { $stackArgs += "--reset-db" }
        & python (Join-Path $PSScriptRoot "qa_cli.py") @stackArgs
        if ($LASTEXITCODE -ne 0) { throw "Failed to start application stack." }
        if ($Headed) { $env:QA_HEADED = "1" }

        # Left out unless given, so testing.default_count and testing.cooldown_days in qa.config.json apply.
        $argsList = @()
        if ($PSBoundParameters.ContainsKey("Count")) { $argsList += "--count $Count" }
        if ($PSBoundParameters.ContainsKey("Days"))  { $argsList += "--days $Days" }
        if ($Role)     { $argsList += "--role $Role" }
        if ($Chapter)  { $argsList += "--chapter $(Quote $Chapter)" }
        if ($Section)  { $argsList += "--section $(Quote $Section)" }
        if ($Id)       { $argsList += "--id $Id" }
        if ($Type)     { $argsList += "--type $Type" }
        if ($Priority) { $argsList += "--priority $Priority" }
        if ($Search)   { $argsList += "--search $(Quote $Search)" }
        $Prompt = ("/qa-test " + ($argsList -join " ")).Trim()
    }
    "audit" {
        $Prompt = "/qa-audit $AuditMode"
        if ($Scope) { $Prompt += " $Scope" }
    }
}

Write-Host "[QA] Launching Claude Code: $Prompt" -ForegroundColor Green
# No --dangerously-skip-permissions: the agent reads wiki/manual text others can edit. The same rules as in
# .claude/settings.json go on the command line too: headless Claude ignores a project's allow rules until the
# folder has been trusted interactively once, which a fresh checkout or worktree never has.
$allowed = @(& python (Join-Path $PSScriptRoot "qa_cli.py") claude-allow)
$denied = @(& python (Join-Path $PSScriptRoot "qa_cli.py") claude-deny)
$claudeArgs = @("-p", $Prompt, "--allowedTools") + $allowed + @("--disallowedTools") + $denied + @("--mcp-config", $McpConfig, "--strict-mcp-config")
if ($Model) { $claudeArgs += @("--model", $Model) }
if ($ExtraArgs) { $claudeArgs += $ExtraArgs }

& claude @claudeArgs
exit $LASTEXITCODE
