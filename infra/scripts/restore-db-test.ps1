param(
    [Parameter(Mandatory = $true)]
    [string]$DumpPath,
    [ValidateSet("dev", "prod")]
    [string]$Env = "dev",
    [string]$EnvFile = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $DumpPath)) {
    Write-Error "No existe el archivo de respaldo: $DumpPath"
    exit 1
}

$resolvedDump = (Resolve-Path -LiteralPath $DumpPath).Path
$composeArgs = @("compose")
if ($Env -eq "prod") {
    if (-not $EnvFile) { $EnvFile = ".env.prod" }
    $composeArgs += @("-f", "compose.yaml", "-f", "compose.prod.yaml", "--env-file", $EnvFile)
} elseif ($EnvFile) {
    $composeArgs += @("--env-file", $EnvFile)
}

$stamp = Get-Date -Format "yyyyMMddHHmmss"
$tempDb = "posrest_restore_test_$stamp"
$containerDump = "/tmp/posrest-restore-$stamp.dump"
$stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
$dbCreated = $false

try {
    & docker @($composeArgs + @("cp", $resolvedDump, "db:$containerDump"))
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose cp fallo con codigo $LASTEXITCODE."
    }

    & docker @($composeArgs + @("exec", "-T", "db", "sh", "-c", "createdb -U `"`$POSTGRES_USER`" `"$tempDb`""))
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo crear la base temporal $tempDb (codigo $LASTEXITCODE)."
    }
    $dbCreated = $true

    & docker @($composeArgs + @("exec", "-T", "db", "sh", "-c", "pg_restore -U `"`$POSTGRES_USER`" -d `"$tempDb`" --no-owner --exit-on-error `"$containerDump`""))
    if ($LASTEXITCODE -ne 0) {
        throw "pg_restore fallo con codigo $LASTEXITCODE. El archivo puede estar corrupto o invalido."
    }

    $sqlCheck = "SELECT (SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'), (SELECT count(*) FROM accounts_user);"
    $verification = ($sqlCheck | & docker @($composeArgs + @("exec", "-T", "db", "sh", "-c", "psql -v ON_ERROR_STOP=1 -U `"`$POSTGRES_USER`" -d `"$tempDb`" -t -A")))
    if ($LASTEXITCODE -ne 0 -or -not ($verification -match "^\d+\|\d+$")) {
        throw "Fallo la consulta de verificacion sobre $tempDb (salida: $verification)."
    }

    $stopwatch.Stop()
    Write-Output "Restauracion verificada en $tempDb (tablas_public|usuarios=$verification, $([math]::Round($stopwatch.Elapsed.TotalSeconds, 2))s, PowerShell $($PSVersionTable.PSVersion))"
} finally {
    if ($dbCreated) {
        & docker @($composeArgs + @("exec", "-T", "db", "sh", "-c", "dropdb --if-exists -U `"`$POSTGRES_USER`" `"$tempDb`"")) 2>$null | Out-Null
    }
    & docker @($composeArgs + @("exec", "-T", "db", "rm", "-f", $containerDump)) 2>$null | Out-Null
}
