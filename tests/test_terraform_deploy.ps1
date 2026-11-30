$ErrorActionPreference = 'Stop'
$scriptPath = Join-Path (Split-Path $PSScriptRoot -Parent) 'scripts\terraform_deploy.ps1'
$terraformDirectory = Join-Path (Split-Path $PSScriptRoot -Parent) 'terraform'

function global:terraform {
    $global:terraformCommands.Add([string]$args[0])
    $global:LASTEXITCODE = 0
    switch ($args[0]) {
        'init' {
            $backend = Get-Content -LiteralPath (Join-Path $terraformDirectory 'backend.ci.json') -Raw |
                ConvertFrom-Json
            if ($backend.workspaces.name -ne 'agent-test') {
                throw 'Wrong state workspace selected'
            }
            if ($global:failInit) {
                $global:LASTEXITCODE = 1
            }
        }
        'show' {
            if ($global:deleteResource) {
                '{"resource_changes":[{"address":"databricks_job.refresh_sales","change":{"actions":["delete","create"]}}]}'
            }
            else {
                '{"resource_changes":[{"address":"databricks_job.refresh_sales","change":{"actions":["update"]}}]}'
            }
        }
    }
}

try {
    foreach ($scenario in @('apply', 'plan-only', 'deletion', 'init-failure')) {
        $global:terraformCommands = [System.Collections.Generic.List[string]]::new()
        $global:deleteResource = $scenario -eq 'deletion'
        $global:failInit = $scenario -eq 'init-failure'
        $originalLocation = (Get-Location).Path
        $failed = $false
        try {
            & $scriptPath -Environment test -Organization example -WorkspacePrefix agent `
                -PlanOnly:($scenario -eq 'plan-only')
        }
        catch {
            $failed = $true
            if ($scenario -notin @('deletion', 'init-failure')) {
                throw
            }
        }
        if (($scenario -in @('deletion', 'init-failure')) -and -not $failed) {
            throw "Expected failure for $scenario"
        }
        $didApply = $global:terraformCommands.Contains('apply')
        if ($didApply -ne ($scenario -eq 'apply')) {
            throw "Incorrect apply behavior for $scenario"
        }
        if ((Get-Location).Path -ne $originalLocation) {
            throw 'Deployment script did not restore working directory'
        }
        if (Test-Path -LiteralPath (Join-Path $terraformDirectory 'backend.ci.json')) {
            throw 'Temporary backend configuration was not removed'
        }
    }
    Write-Output 'Terraform deployment script: 4 scenarios passed'
}
finally {
    Remove-Item -LiteralPath Function:\terraform
    Remove-Variable terraformCommands, deleteResource, failInit -Scope Global
}
