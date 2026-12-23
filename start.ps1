$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function New-DatabasePassword {
    $bytes = New-Object byte[] 32
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $random.GetBytes($bytes)
        return [System.BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
    } finally {
        $random.Dispose()
    }
}

try {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw 'Install Docker Desktop, open it, then run start.bat again.'
    }

    docker info --format '{{.ServerVersion}}' | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw 'Open Docker Desktop and wait for it to start, then run start.bat again.'
    }
    docker compose version | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw 'Docker Compose is required. Update Docker Desktop.'
    }

    $configPath = Join-Path $PSScriptRoot '.env.docker'
    if (-not (Test-Path -LiteralPath $configPath)) {
        Write-Host 'First launch. Create a bot with @BotFather (/newbot).'
        $secret = Read-Host 'Enter your new Telegram bot token' -AsSecureString
        $buffer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
        try {
            $token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($buffer).Trim()
        } finally {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($buffer)
        }
        if ($token -notmatch '^\d+:[A-Za-z0-9_-]+$') {
            throw 'Invalid token format. Run start.bat again and enter your bot token.'
        }
        $config = @("DOCKER_TELEGRAM_TOKEN=$token", "DOCKER_DB_PASSWORD=$(New-DatabasePassword)", "DOCKER_POSTGRES_PASSWORD=$(New-DatabasePassword)")
        [IO.File]::WriteAllLines($configPath, $config, [Text.Encoding]::ASCII)
        Write-Host 'Local configuration created.'
    }

    Write-Host 'Preparing PostgreSQL and the bot. Initial download may take a few minutes.'
    docker compose --env-file .env.docker up --build --abort-on-container-exit --exit-code-from bot
    if ($LASTEXITCODE -ne 0) {
        throw 'Startup failed. Review the messages above.'
    }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
