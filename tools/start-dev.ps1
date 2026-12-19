[CmdletBinding()]
param([switch]$InstallStartup, [switch]$Check)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$pythonExe = Join-Path $projectRoot '.venv\Scripts\python.exe'
$backendRoot = Join-Path $projectRoot 'backend'
$frontendRoot = Join-Path $projectRoot 'frontend'
$viteEntry = Join-Path $frontendRoot 'node_modules\vite\bin\vite.js'
$runtimeRoot = Join-Path $projectRoot '.runtime'
$taskName = 'GradeLab-' + ([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($projectRoot)).Replace('/', '_').Replace('+', '-').TrimEnd('='))
$taskName = $taskName.Substring(0, [Math]::Min(180, $taskName.Length))

foreach ($required in @($pythonExe, $viteEntry)) {
    if (-not (Test-Path -LiteralPath $required)) { throw "Missing dependency: $required" }
}
$nodeExe = (Get-Command node.exe -ErrorAction Stop).Source
$dockerExe = (Get-Command docker.exe -ErrorAction Stop).Source
$dockerInstallRoot = Split-Path (Split-Path (Split-Path $dockerExe -Parent) -Parent) -Parent
$desktopExe = Join-Path $dockerInstallRoot 'Docker Desktop.exe'
if ($Check) {
    Write-Output 'Python, Node, Vite and Docker CLI are installed. No services changed.'
    exit 0
}
if ($InstallStartup) {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $PSCommandPath + '"') -WorkingDirectory $projectRoot
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity
    $principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    Start-ScheduledTask -TaskName $taskName
    Write-Output "Installed and started login task: $taskName"
    exit 0
}

# One supervisor per checkout. A restarted supervisor adopts surviving children.
$mutex = New-Object Threading.Mutex($false, ('Local\' + $taskName))
$ownsMutex = $false
try {
    try { $ownsMutex = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $ownsMutex = $true }
    if (-not $ownsMutex) { Write-Output 'This checkout already has a supervisor.'; exit 0 }
    New-Item -ItemType Directory -Path $runtimeRoot -Force | Out-Null
    $services = @(
        @{ Name = 'backend'; Exe = $pythonExe; Args = @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000'); Dir = $backendRoot; Match = '-m\s+uvicorn\s+app\.main:app'; Docker = $false },
        @{ Name = 'frontend'; Exe = $nodeExe; Args = @(('"' + $viteEntry + '"'), '--host', '127.0.0.1'); Dir = $frontendRoot; Match = 'vite[\\/]bin[\\/]vite\.js'; Docker = $false },
        @{ Name = 'objective'; Exe = $pythonExe; Args = @('-m', 'app.grading.worker', '--recover-interrupted-local', '--log-file', ('"' + (Join-Path $runtimeRoot 'objective.execution.log') + '"')); Dir = $backendRoot; Match = '-m\s+app\.grading\.worker(?:\s|$)'; Docker = $true },
        @{ Name = 'llm'; Exe = $pythonExe; Args = @('-m', 'app.llm_grading.worker'); Dir = $backendRoot; Match = '-m\s+app\.llm_grading\.worker(?:\s|$)'; Docker = $false },
        @{ Name = 'test-generation'; Exe = $pythonExe; Args = @('-m', 'app.test_generation.worker'); Dir = $backendRoot; Match = '-m\s+app\.test_generation\.worker(?:\s|$)'; Docker = $true }
    )
    while ($true) {
        try {
            # If process inspection fails, do not guess and start duplicate workers.
            $processes = @(Get-CimInstance Win32_Process -ErrorAction Stop)
            $status = @()
            $dockerReady = $null
            foreach ($service in $services) {
                $matches = @($processes | Where-Object {
                    $_.CommandLine -and $_.CommandLine -match [regex]::Escape($projectRoot) -and $_.CommandLine -match $service.Match
                })
                if ($matches.Count) {
                    $status += @{ service = $service.Name; status = 'RUNNING'; pids = @($matches.ProcessId) }
                    continue
                }
                if ($service.Docker) {
                    if ($null -eq $dockerReady) {
                        # Docker Desktop may still be starting after Windows login.
                        $dockerCheck = Start-Process -FilePath $dockerExe -ArgumentList 'info','--format','{{.ServerVersion}}' -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimeRoot 'docker.stdout.log') -RedirectStandardError (Join-Path $runtimeRoot 'docker.stderr.log')
                        # Retain the process handle before exit: Windows PowerShell
                        # otherwise sometimes returns a null ExitCode for Start-Process.
                        $null = $dockerCheck.Handle
                        if (-not $dockerCheck.WaitForExit(10000)) { $dockerCheck.Kill(); $dockerReady = $false }
                        else { $dockerCheck.Refresh(); $dockerReady = $dockerCheck.ExitCode -eq 0 }
                    }
                    if (-not $dockerReady) {
                        if ((Test-Path -LiteralPath $desktopExe) -and -not (Get-Process -Name 'Docker Desktop' -ErrorAction SilentlyContinue)) {
                            Start-Process -FilePath $desktopExe -WindowStyle Hidden | Out-Null
                        }
                        $status += @{ service = $service.Name; status = 'WAITING_FOR_DOCKER' }
                        continue
                    }
                }
                $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
                $child = Start-Process -FilePath $service.Exe -ArgumentList $service.Args -WorkingDirectory $service.Dir -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimeRoot ($service.Name + '-' + $stamp + '.stdout.log')) -RedirectStandardError (Join-Path $runtimeRoot ($service.Name + '-' + $stamp + '.stderr.log'))
                $status += @{ service = $service.Name; status = 'STARTING'; pids = @($child.Id) }
            }
            @{ checked_at = (Get-Date).ToUniversalTime().ToString('o'); services = $status } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $runtimeRoot 'status.json') -Encoding UTF8
        } catch {
            # Keep retrying through temporary database/daemon/startup failures.
            # Do not write environment variables or command output to this log.
            Add-Content -LiteralPath (Join-Path $runtimeRoot 'supervisor.log') -Value ((Get-Date).ToUniversalTime().ToString('o') + ' Service inspection/start failed; retrying.')
        }
        Start-Sleep -Seconds 10
    }
} finally {
    if ($ownsMutex) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
