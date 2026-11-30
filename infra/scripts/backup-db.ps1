param(
    [ValidateSet("dev", "prod")]
    [string]$Env = "dev",
    [string]$EnvFile = "",
    [string]$OutputDir = ".\backups",
    [ValidatePattern("^[a-z0-9][a-z0-9_-]*$")]
    [string]$ProjectName = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$composeArgs = @("compose")
if ($ProjectName) {
    $composeArgs += @("--project-name", $ProjectName)
}
if ($Env -eq "prod") {
    if (-not $EnvFile) { $EnvFile = ".env.prod" }
    $composeArgs += @("-f", "compose.yaml", "-f", "compose.prod.yaml", "--env-file", $EnvFile)
} elseif ($EnvFile) {
    $composeArgs += @("--env-file", $EnvFile)
}

$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
$backupLabel = if ($ProjectName) { $ProjectName } else { "posrest-$Env" }
$destPath = Join-Path (Resolve-Path $OutputDir).Path "$backupLabel-$timestamp.dump"
$containerDump = "/tmp/posrest-$Env-$timestamp.dump"

$stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
try {
    & docker @($composeArgs + @("exec", "-T", "db", "sh", "-c", "pg_dump -U `"`$POSTGRES_USER`" -d `"`$POSTGRES_DB`" -Fc -f `"$containerDump`""))
    if ($LASTEXITCODE -ne 0) {
        throw "pg_dump fallo con codigo $LASTEXITCODE."
    }

    & docker @($composeArgs + @("cp", "db:$containerDump", $destPath))
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose cp fallo con codigo $LASTEXITCODE."
    }

    if (-not (Test-Path -LiteralPath $destPath) -or (Get-Item -LiteralPath $destPath).Length -le 0) {
        throw "El archivo de respaldo no existe o esta vacio: $destPath"
    }

    $stopwatch.Stop()
    $sizeBytes = (Get-Item -LiteralPath $destPath).Length
    Write-Output "Respaldo completado: $destPath ($sizeBytes bytes, $([math]::Round($stopwatch.Elapsed.TotalSeconds, 2))s, PowerShell $($PSVersionTable.PSVersion))"
} finally {
    & docker @($composeArgs + @("exec", "-T", "db", "rm", "-f", $containerDump)) 2>$null | Out-Null
}
