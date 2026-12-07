<#
  Windows helper, the PowerShell equivalent of the Makefile.
  Usage:  .\scripts\casebook.ps1 build
          .\scripts\casebook.ps1 run 18 [-Format markdown]
          .\scripts\casebook.ps1 test | lint | perf | list | db-up | db-down
#>
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet("install", "db-up", "db-down", "build", "list", "run", "test", "lint", "perf", "catalog")]
    [string]$Command,
    [Parameter(Position = 1)]
    [string]$Query = "1",
    [ValidateSet("text", "markdown", "csv")]
    [string]$Format = "text"
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not $env:DATABASE_URL) {
    $env:DATABASE_URL = "postgresql://casebook:casebook@localhost:5432/logistics_casebook"
}
if (-not $env:TEST_DATABASE_URL) {
    $env:TEST_DATABASE_URL = "postgresql://casebook:casebook@localhost:5432/logistics_casebook_test"
}
switch ($Command) {
    "install" { python -m pip install -r requirements-dev.txt }
    "db-up"   { docker compose up -d --wait }
    "db-down" { docker compose down }
    "build"   { python -m casebook build --seed 42 }
    "list"    { python -m casebook list }
    "run"     { python -m casebook run $Query --format $Format }
    "catalog" { python -m casebook catalog }
    "test"    { python -m pytest --cov }
    "lint"    { python -m ruff check .; python -m ruff format --check .; python -m sqlfluff lint sql/ }
    "perf"    { python -m casebook perf --runs 3 }
}
exit $LASTEXITCODE
