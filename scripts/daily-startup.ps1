<#
.SYNOPSIS
    Daily startup script: wake computer at 6AM, start OmniRoute server (with retry), then start Hermes Agent.

.NOTES
    OmniRoute sometimes fails to start due to EADDRINUSE (port 20128 already in use from a stale process).
    This script handles that by killing stale processes and retrying up to 3 times.
    Then starts Hermes Agent gateway.
#>

param(
    [int]$MaxRetries = 3,
    [int]$RetryDelaySeconds = 5,
    [int]$HealthCheckTimeout = 30,
    [string]$OmniRoutePort = "20128",
    [string]$HermesProfile = "default"
)

$ErrorActionPreference = "Stop"

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Write-Host "[$timestamp] [$Level] $Message"
}

function Test-Port {
    param([int]$Port)
    try {
        $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Any, $Port)
        $listener.Start()
        $listener.Stop()
        return $false  # Port is free
    } catch {
        return $true   # Port is in use
    }
}

function Get-ProcessOnPort {
    param([int]$Port)
    $cmd = "netstat -ano | findstr :$Port"
    $result = cmd /c $cmd 2>$null
    if ($result) {
        $lines = $result -split "`r`n"
        foreach ($line in $lines) {
            if ($line -match 'LISTENING\s+(\d+)$') {
                return [int]$matches[1]
            }
        }
    }
    return $null
}

function Kill-Process {
    param([int]$PID)
    try {
        taskkill /PID $PID /F 2>$null | Out-Null
        Write-Log "Killed process $PID" "INFO"
        return $true
    } catch {
        Write-Log "Failed to kill process $PID" "WARN"
        return $false
    }
}

function Start-OmniRoute {
    param([int]$Port)
    Write-Log "Starting OmniRoute on port $Port..."
    
    $omniRoutePath = "$env:APPDATA\npm\node_modules\omniroute\bin\omniroute.mjs"
    if (-not (Test-Path $omniRoutePath)) {
        Write-Log "OmniRoute not found at $omniRoutePath" "ERROR"
        return $false
    }
    
    # Start as background process
    $proc = Start-Process -FilePath "node" -ArgumentList "$omniRoutePath serve --no-open --port $Port" `
        -WorkingDirectory "$env:APPDATA\npm\node_modules\omniroute" `
        -WindowStyle Hidden -PassThru
    
    if ($proc) {
        Write-Log "OmniRoute process started (PID: $($proc.Id))" "INFO"
        return $true
    } else {
        Write-Log "Failed to start OmniRoute process" "ERROR"
        return $false
    }
}

function Test-OmniRouteHealth {
    param([int]$Port, [int]$TimeoutSeconds = 30)
    Write-Log "Waiting for OmniRoute health check on port $Port..."
    
    $startTime = Get-Date
    while ((Get-Date) - $startTime -lt (New-TimeSpan -Seconds $TimeoutSeconds)) {
        try {
            $response = Invoke-WebRequest -Uri "http://localhost:$Port/healthz" -TimeoutSec 5 -ErrorAction Stop
            if ($response.Content -eq "ok") {
                Write-Log "OmniRoute health check PASSED" "INFO"
                return $true
            }
        } catch {
            # Health check not ready yet
        }
        Start-Sleep -Seconds 2
    }
    
    Write-Log "OmniRoute health check TIMEOUT after $TimeoutSeconds seconds" "ERROR"
    return $false
}

function Start-Hermes {
    param([string]$Profile)
    Write-Log "Starting Hermes Agent gateway..."
    
    try {
        # Start Hermes serve in background
        $proc = Start-Process -FilePath "hermes" -ArgumentList "serve --port 9119 --host 127.0.0.1" `
            -WindowStyle Hidden -PassThru
        
        if ($proc) {
            Write-Log "Hermes Agent gateway started (PID: $($proc.Id))" "INFO"
            return $true
        } else {
            Write-Log "Failed to start Hermes Agent gateway" "ERROR"
            return $false
        }
    } catch {
        Write-Log "Exception starting Hermes: $_" "ERROR"
        return $false
    }
}

# =============================================================================
# MAIN STARTUP FLOW
# =============================================================================

Write-Log "=== DAILY STARTUP INITIATED ===" "INFO"

# Step 1: Check if OmniRoute is already running and healthy
$port = [int]$OmniRoutePort
$omniHealthy = $false

if (Test-Port $port) {
    Write-Log "Port $port is in use - checking if OmniRoute is healthy..."
    $omniHealthy = Test-OmniRouteHealth -Port $port -TimeoutSeconds 10
    
    if (-not $omniHealthy) {
        Write-Log "Port $port is occupied but OmniRoute not responding - cleaning up..." "WARN"
        $stalePID = Get-ProcessOnPort -Port $port
        if ($stalePID) {
            Write-Log "Found stale process on port $port: PID $stalePID" "WARN"
            Kill-Process -PID $stalePID
            Start-Sleep -Seconds 2
        }
    }
}

# Step 2: Start OmniRoute if not healthy
$retryCount = 0
while (-not $omniHealthy -and $retryCount -lt $MaxRetries) {
    $retryCount++
    Write-Log "OmniRoute start attempt $retryCount of $MaxRetries..."
    
    # Ensure port is free
    if (Test-Port $port) {
        $stalePID = Get-ProcessOnPort -Port $port
        if ($stalePID) {
            Kill-Process -PID $stalePID
            Start-Sleep -Seconds 2
        }
    }
    
    if (Start-OmniRoute -Port $port) {
        Start-Sleep -Seconds 5  # Give it time to bind
        $omniHealthy = Test-OmniRouteHealth -Port $port -TimeoutSeconds $HealthCheckTimeout
    }
    
    if (-not $omniHealthy -and $retryCount -lt $MaxRetries) {
        Write-Log "Attempt $retryCount failed, waiting $RetryDelaySeconds seconds before retry..." "WARN"
        Start-Sleep -Seconds $RetryDelaySeconds
    }
}

if (-not $omniHealthy) {
    Write-Log "OmniRoute failed to start after $MaxRetries attempts - ABORTING" "ERROR"
    exit 1
}

Write-Log "OmniRoute is RUNNING and HEALTHY on port $port" "INFO"

# Step 3: Start Hermes Agent
Write-Log "Starting Hermes Agent gateway..."
$hermesStarted = Start-Hermes -Profile $HermesProfile

if ($hermesStarted) {
    # Verify Hermes is responding
    Start-Sleep -Seconds 3
    try {
        $hermesHealth = Invoke-WebRequest -Uri "http://localhost:9119/health" -TimeoutSec 5 -ErrorAction Stop
        Write-Log "Hermes Agent gateway is RUNNING and HEALTHY" "INFO"
    } catch {
        Write-Log "Hermes started but health check failed - may still be initializing" "WARN"
    }
} else {
    Write-Log "Failed to start Hermes Agent gateway" "ERROR"
    exit 1
}

Write-Log "=== DAILY STARTUP COMPLETE ===" "INFO"
Write-Log "OmniRoute: http://localhost:$port (dashboard)" "INFO"
Write-Log "Hermes Agent: http://localhost:9119 (gateway)" "INFO"

exit 0