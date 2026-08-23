[CmdletBinding()]
param(
    [switch]$NoBuild
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$Program,
        [Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments
    )
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Program failed with exit code: $LASTEXITCODE"
    }
}

if (-not (Test-Path (Join-Path $repoRoot '.git'))) {
    throw 'This directory is not a Git clone of HAPowerStats.'
}

$branch = (& git branch --show-current).Trim()
if (-not $branch) {
    throw 'The Git repository is detached. Switch to the branch to update first.'
}

$before = (& git rev-parse HEAD).Trim()
Invoke-Checked git fetch --prune origin
Invoke-Checked git pull --ff-only origin $branch
$after = (& git rev-parse HEAD).Trim()

if ($NoBuild) {
    Write-Host "Source updated: $before -> $after (container was not rebuilt)"
    exit 0
}

Invoke-Checked docker compose up -d --build --remove-orphans
Invoke-Checked docker compose ps
Write-Host "Update completed: $before -> $after"
