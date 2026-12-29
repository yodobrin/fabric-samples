#Requires -Version 7.2
# Windows preview. Check tools only, without installing or signing in.
[CmdletBinding()]
param([switch]$Live)

$failed = $false
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
function Test-Tool($Name, $Arguments, $Pattern, $Fix, [version]$Minimum, [version]$Below) {
    $tool = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($tool) {
        $output = & $tool.Source @Arguments 2>&1
        if ($LASTEXITCODE -eq 0 -and ($output -join "`n") -match $Pattern) {
            $version = $Matches[1]
            if ((!$Minimum -or [version]$version -ge $Minimum) -and
                (!$Below -or [version]$version -lt $Below)) {
                Write-Output "PASS $Name $version"
                return
            }
        }
    }
    Write-Output "FAIL $Fix"
    $script:failed = $true
}

Test-Tool git @('--version') '^git version (\d+\.\d+\.\d+)' `
    'Install Git 2.30 or newer and put it on PATH.' '2.30'
$probe = 'import ensurepip, sys, venv; print(sys.version.split()[0])'
Test-Tool py @('-3.11', '-c', $probe) '^(3\.11\.\d+)' `
    'Install the Python launcher and Python 3.11 with venv and ensurepip.'
$java = if ($env:JAVA_HOME) { Join-Path $env:JAVA_HOME 'bin/java.exe' } else { 'java' }
Test-Tool $java @('-version') 'version "(17(?:\.\d+){0,3})(?:[-+][^"]*)?"' `
    'Install Java 17 and check JAVA_HOME or PATH.'

if ($Live) {
    $checkpoint = $env:CHECKPOINT_DISABLE
    $telemetry = $env:AZURE_CORE_COLLECT_TELEMETRY
    try {
        $env:CHECKPOINT_DISABLE = '1'
        $env:AZURE_CORE_COLLECT_TELEMETRY = 'no'
        Test-Tool terraform @('version') '^Terraform v(\d+\.\d+\.\d+)(?:\s|$)' `
            'Install Terraform >= 1.11 and < 2.0 and put it on PATH.' '1.11' '2.0'
        Test-Tool az @('version', '-o', 'json') '"azure-cli"\s*:\s*"(\d+\.\d+\.\d+)"' `
            'Install Azure CLI and check that az version works.'
    } finally {
        $env:CHECKPOINT_DISABLE = $checkpoint
        $env:AZURE_CORE_COLLECT_TELEMETRY = $telemetry
    }
}

if ($failed) {
    Write-Output 'Fix the failed checks and rerun before continuing.'
    exit 1
}
Write-Output 'Machine checks passed. No tenant access or permissions tested.'
exit 0
