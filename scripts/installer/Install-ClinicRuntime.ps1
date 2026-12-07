    # postgres.exe -C starts PostgreSQL code and, like the server itself,
    # refuses to run from an elevated Administrators token. Query settings
    # under the unprivileged LocalService identity used by the database service.
    $taskName = "SaadatClinic-PostgresConfig-" + [Guid]::NewGuid().ToString("N")
    $diagnosticId = [Guid]::NewGuid().ToString("N")
    $outputFile = Join-Path $DataDirectory ("postgres-config-" + $diagnosticId + ".out")
    $errorFile = Join-Path $DataDirectory ("postgres-config-" + $diagnosticId + ".err")
    $exitFile = Join-Path $DataDirectory ("postgres-config-" + $diagnosticId + ".exit")
    $escapedExecutable = $Executable.Replace("'", "''")
    $escapedDataDirectory = $DataDirectory.Replace("'", "''")
    $escapedOutputFile = $outputFile.Replace("'", "''")
    $escapedErrorFile = $errorFile.Replace("'", "''")
    $escapedExitFile = $exitFile.Replace("'", "''")
    # Keep native stdout/stderr separate; avoid merging native error records
    # into the PowerShell success pipeline under Windows PowerShell 5.1.
    $command = '& ''{0}'' -D ''{1}'' -C ''{2}'' 1> ''{3}'' 2> ''{4}''; $exitCode = $LASTEXITCODE; [IO.File]::WriteAllText(''{5}'', [string]$exitCode); exit $exitCode' -f $escapedExecutable, $escapedDataDirectory, $Setting, $escapedOutputFile, $escapedErrorFile, $escapedExitFile
    $encodedCommand = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($command))
    $powerShell = Join-Path $PSHOME "powershell.exe"
    $action = New-ScheduledTaskAction -Execute $powerShell -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand $encodedCommand"
    $principal = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\LOCAL SERVICE" -LogonType ServiceAccount -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 2) -StartWhenAvailable
    $task = New-ScheduledTask -Action $action -Principal $principal -Settings $settings

    try {
        Register-ScheduledTask -TaskName $taskName -InputObject $task -Force | Out-Null
        Start-ScheduledTask -TaskName $taskName
        $deadline = [DateTime]::Now.AddMinutes(2)
        do {
            Start-Sleep -Seconds 1
            if (Test-Path -LiteralPath $exitFile -PathType Leaf) {
                $exitCodeText = [IO.File]::ReadAllText($exitFile).Trim()
                $exitCode = 1
                if (-not [int]::TryParse($exitCodeText, [ref]$exitCode)) {
                    throw "PostgreSQL configuration query '$Setting' returned an invalid exit status."
                }
                if ($exitCode -ne 0) {
                    $detail = if (Test-Path -LiteralPath $errorFile -PathType Leaf) { [IO.File]::ReadAllText($errorFile).Trim() } else { "No error output was captured." }
                    throw "PostgreSQL configuration query '$Setting' under LocalService failed (exit code $exitCode): $detail"
                }
                if (-not (Test-Path -LiteralPath $outputFile -PathType Leaf)) {
                    throw "PostgreSQL configuration query '$Setting' produced no standard output under LocalService."
                }
                return [IO.File]::ReadAllText($outputFile).Trim()
            }

            $taskState = Get-ScheduledTask -TaskName $taskName -ErrorAction Stop
            $taskInfo = Get-ScheduledTaskInfo -TaskName $taskName -ErrorAction Stop
            if ($taskInfo.LastRunTime -gt [DateTime]::MinValue -and $taskState.State -ne "Running") {
                $detail = if (Test-Path -LiteralPath $errorFile -PathType Leaf) { [IO.File]::ReadAllText($errorFile).Trim() } else { "The task ended without writing its exit status." }
                throw "PostgreSQL configuration task ended without a result marker (task result $($taskInfo.LastTaskResult)): $detail"
            }
        } while ([DateTime]::Now -lt $deadline)
        throw "Timed out waiting for PostgreSQL configuration query '$Setting' under LocalService."
    } finally {
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
        foreach ($temporaryFile in @($outputFile, $errorFile, $exitFile)) {
            Remove-Item -LiteralPath $temporaryFile -Force -ErrorAction SilentlyContinue
        }
    }
}

function Set-ClinicAdminSecretAcl {
    param([Parameter(Mandatory)][string]$Path, [switch]$Directory)
    $grants = if ($Directory) {
        @("*S-1-5-18:(OI)(CI)(F)", "*S-1-5-32-544:(OI)(CI)(F)")
    } else {
        @("*S-1-5-18:(F)", "*S-1-5-32-544:(F)")
    }
    & icacls.exe $Path /inheritance:r /grant:r @grants /C