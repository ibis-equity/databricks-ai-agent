param(
    [Parameter(Mandatory)]
    [ValidateSet('test', 'dev', 'production')]
    [string]$Environment,
    [Parameter(Mandatory)]
    [ValidatePattern('^[A-Za-z0-9_-]+$')]
    [string]$Organization,
    [Parameter(Mandatory)]
    [ValidatePattern('^[A-Za-z0-9_-]+$')]
    [string]$WorkspacePrefix,
    [switch]$PlanOnly
)

$ErrorActionPreference = 'Stop'
$originalLocation = Get-Location
$terraformDirectory = Join-Path (Split-Path $PSScriptRoot -Parent) 'terraform'
$backendPath = Join-Path $terraformDirectory 'backend.ci.json'
$planPath = Join-Path $terraformDirectory 'deployment.tfplan'

function Invoke-Terraform {
    param([string[]]$Arguments)
    & terraform @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Terraform failed: $($Arguments[0]) (exit $LASTEXITCODE)"
    }
}

try {
    Set-Location $terraformDirectory
    $backend = @{
        hostname = 'app.terraform.io'
        organization = $Organization
        workspaces = @{ name = "$WorkspacePrefix-$Environment" }
    } | ConvertTo-Json
    [System.IO.File]::WriteAllText($backendPath, $backend, [System.Text.UTF8Encoding]::new($false))

    Invoke-Terraform -Arguments @('init', '-input=false', '-reconfigure', '-lockfile=readonly',
        "-backend-config=$backendPath")
    Invoke-Terraform -Arguments @('validate')
    Invoke-Terraform -Arguments @('plan', '-input=false', '-lock-timeout=5m',
        "-var-file=environments\$Environment.tfvars", "-out=$planPath")

    $rawPlan = & terraform show -json $planPath
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not inspect Terraform plan'
    }
    $plan = ($rawPlan -join "`n") | ConvertFrom-Json
    $destructiveChanges = @($plan.resource_changes | Where-Object {
        $_.change.actions -contains 'delete'
    })
    if ($destructiveChanges.Count -gt 0) {
        throw "Deletion/replacement blocked: $($destructiveChanges.address -join ', ')"
    }
    if (-not $PlanOnly) {
        Invoke-Terraform -Arguments @('apply', '-input=false', '-lock-timeout=5m', $planPath)
        Invoke-Terraform -Arguments @('output')
    }
}
finally {
    foreach ($path in @($backendPath, $planPath)) {
        if (Test-Path -LiteralPath $path) {
            Remove-Item -LiteralPath $path -Force
        }
    }
    Set-Location $originalLocation
}
