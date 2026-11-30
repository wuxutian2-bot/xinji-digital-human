# Start the two loopback GPU services, then run the FRP client in this console.
[CmdletBinding()]
param(
    [string] $OrpoExecutable,
    [string] $BreezeExecutable = $env:XINJI_BREEZE_EXE,
    [string] $BreezeModel = $env:XINJI_BREEZE_MODEL,
    [string] $FrpcExecutable = 'frpc.exe',
    [string] $FrpcConfig = (Join-Path $PSScriptRoot 'frpc.toml.example'),
    [ValidateRange(1, 900)] [int] $StartupTimeoutSeconds = 180
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$python = Join-Path $repo '.venv/Scripts/python.exe'

if ([string]::IsNullOrWhiteSpace($env:FRP_TOKEN)) {
    throw 'Set FRP_TOKEN in the current PowerShell environment.'
}
if ($FrpcConfig -eq (Join-Path $PSScriptRoot 'frpc.toml.example') -and (
    -not $env:FRP_TRUSTED_CA_FILE -or
    -not (Test-Path -LiteralPath $env:FRP_TRUSTED_CA_FILE -PathType Leaf)
)) {
    throw 'Set FRP_TRUSTED_CA_FILE to the trusted FRP server certificate or CA file.'
}

$frpc = (Get-Command $FrpcExecutable -CommandType Application -ErrorAction Stop).Source
$config = (Resolve-Path -LiteralPath $FrpcConfig).Path

Add-Type -AssemblyName System.Net.Http
$handler = [System.Net.Http.HttpClientHandler]::new()
$handler.UseProxy = $false
$http = [System.Net.Http.HttpClient]::new($handler)
$http.Timeout = [TimeSpan]::FromSeconds(2)

function Test-LocalService {
    param([string] $Url, [switch] $Orpo)
    $request = [System.Net.Http.HttpRequestMessage]::new('GET', $Url)
    try {
        if ($Orpo -and $env:LOCAL_ORPO_API_KEY) {
            $request.Headers.Authorization = [System.Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer', $env:LOCAL_ORPO_API_KEY)
        }
        $response = $http.SendAsync($request).GetAwaiter().GetResult()
        try {
            if ($Orpo -and $response.StatusCode -eq 401 -and -not $env:LOCAL_ORPO_API_KEY) {
                return $true
            }
            return $response.IsSuccessStatusCode
        } finally {
            $response.Dispose()
        }
    } catch [System.Net.Http.HttpRequestException], [System.Threading.Tasks.TaskCanceledException] {
        return $false
    } finally {
        $request.Dispose()
    }
}

function Wait-LocalService {
    param([string] $Name, [string] $Url, [Diagnostics.Process] $Process, [switch] $Orpo)
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalSeconds -lt $StartupTimeoutSeconds) {
        if (Test-LocalService -Url $Url -Orpo:$Orpo) { return }
        if ($Process.HasExited) {
            throw "$Name exited with code $($Process.ExitCode) before it became ready."
        }
        Start-Sleep -Seconds 1
    }
    throw "$Name was not ready within $StartupTimeoutSeconds seconds."
}

try {
    & $frpc verify -c $config
    if ($LASTEXITCODE -ne 0) { throw "frpc configuration verification failed ($LASTEXITCODE)." }

    $orpoUrl = 'http://127.0.0.1:8000/v1/models'
    if (-not (Test-LocalService -Url $orpoUrl -Orpo)) {
        $launcher = Join-Path $repo 'scripts/run_dialogue_api.py'
        $orpoArguments = '"{0}" --adapter orpo' -f $launcher
        if ($OrpoExecutable) {
            $orpo = (Resolve-Path -LiteralPath $OrpoExecutable).Path
            $orpoArguments += ' --executable "{0}"' -f $orpo
        }
        $startOrpo = @{
            FilePath = $python
            ArgumentList = $orpoArguments
            WorkingDirectory = $repo
            WindowStyle = 'Hidden'
            PassThru = $true
        }
        $process = Start-Process @startOrpo
        Wait-LocalService -Name ORPO -Url $orpoUrl -Process $process -Orpo
    }
    Write-Host 'ORPO is ready on 127.0.0.1:8000.'

    $breezeUrl = 'http://127.0.0.1:8080/health'
    if (-not (Test-LocalService -Url $breezeUrl)) {
        if (-not $BreezeExecutable -or -not $BreezeModel) {
            throw 'Specify -BreezeExecutable and -BreezeModel or set XINJI_BREEZE_EXE and XINJI_BREEZE_MODEL.'
        }
        $breeze = (Resolve-Path -LiteralPath $BreezeExecutable).Path
        $model = (Resolve-Path -LiteralPath $BreezeModel).Path
        $startBreeze = @{
            FilePath = $breeze
            ArgumentList = ('"{0}" --host 127.0.0.1 --port 8080 --ws-port -1' -f $model)
            WorkingDirectory = (Split-Path -Parent $breeze)
            WindowStyle = 'Hidden'
            PassThru = $true
        }
        $process = Start-Process @startBreeze
        Wait-LocalService -Name Breeze -Url $breezeUrl -Process $process
    }
    Write-Host 'Breeze is ready on 127.0.0.1:8080.'

    Write-Host 'Starting frpc. Press Ctrl+C to disconnect the GPU node.'
    & $frpc -c $config
    if ($LASTEXITCODE -ne 0) { throw "frpc exited ($LASTEXITCODE)." }
} finally {
    $http.Dispose()
}
