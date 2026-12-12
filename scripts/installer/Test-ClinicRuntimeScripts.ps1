[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$installerRoot = $PSScriptRoot
$modulePath = Join-Path $installerRoot "ClinicRuntime.Common.psm1"
$scriptPaths = @(
    $modulePath,
    (Join-Path $installerRoot "Install-ClinicRuntime.ps1"),
    (Join-Path $installerRoot "Invoke-ClinicRuntimeInstaller.ps1"),
    (Join-Path $installerRoot "Remove-ClinicRuntime.ps1"),
    (Join-Path $installerRoot "Test-OfflinePrerequisiteBundle.ps1")
)

$repoRoot = [IO.Path]::GetFullPath((Join-Path $installerRoot "..\.."))
$nsisPath = Join-Path $repoRoot "desktop\installer.nsh"
$desktopPackagePath = Join-Path $repoRoot "desktop\package.json"
$scriptPaths += @(
    (Join-Path $repoRoot "scripts\Download-OfflinePrerequisites.ps1"),
    (Join-Path $repoRoot "scripts\Refresh-OfflineBackendWheel.ps1"),
    (Join-Path $repoRoot "scripts\New-OfflinePrerequisiteManifest.ps1"),
    (Join-Path $repoRoot "scripts\Test-OfflinePrerequisiteBundle.ps1"),
    (Join-Path $repoRoot "scripts\Test-OfflinePrerequisiteBundle.Tests.ps1")
)
if (-not (Test-Path -LiteralPath $nsisPath -PathType Leaf)) { throw "NSIS installer include is missing." }
$nsisContent = Get-Content -LiteralPath $nsisPath -Raw
foreach ($requiredMacro in @("!macro customWelcomePage", "!macro customFinishPage", "!macro customInstall", "!macro customUnInstall", '${StrStr}')) {
    if (-not $nsisContent.Contains($requiredMacro)) { throw "NSIS installer include is missing required declaration: $requiredMacro" }
}
foreach ($nsisX64Contract in @(
    '$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe',
    '-InstallRoot $\"$PROGRAMFILES64\SaadatClinic$\"',
    '-InstallRoot "$PROGRAMFILES64\SaadatClinic"'
)) {
    if (-not $nsisContent.Contains($nsisX64Contract)) {
        throw "NSIS installer and uninstaller must launch native 64-bit PowerShell and target the 64-bit Program Files directory: $nsisX64Contract"
    }
}
$installScriptContent = Get-Content -LiteralPath (Join-Path $installerRoot "Install-ClinicRuntime.ps1") -Raw
$visualCppFunctionMatch = [regex]::Match(
    $installScriptContent,
    '(?ms)^function Ensure-ClinicVisualCppRuntime\s*\{(?<body>.*?)^\}'
)
if (-not $visualCppFunctionMatch.Success) {
    throw "Installer is missing its Visual C++ runtime provisioning function."
}
$visualCppFunctionContent = $visualCppFunctionMatch.Groups["body"].Value
foreach ($visualCppContract in @(
    '$visualCppProcess = Start-Process',
    '-FilePath $InstallerPath',
    '-ArgumentList @("/install", "/quiet", "/norestart")',
    '-Wait',
    '-PassThru',
    '$exitCode = [int]$visualCppProcess.ExitCode'
)) {
    if (-not $visualCppFunctionContent.Contains($visualCppContract)) {
        throw "Visual C++ runtime installation must capture the native process exit code explicitly: $visualCppContract"
    }
}
$visualCppTokens = $null
$visualCppParseErrors = $null
[void][System.Management.Automation.Language.Parser]::ParseInput(
    $visualCppFunctionContent,
    [ref]$visualCppTokens,
    [ref]$visualCppParseErrors
)
if ($visualCppParseErrors.Count -gt 0) {
    throw "Visual C++ runtime function could not be parsed for exit-code validation."
}
$lastExitCodeVariableTokens = @($visualCppTokens | Where-Object {
    $_.Kind -eq [System.Management.Automation.Language.TokenKind]::Variable -and
    $_.Text -ieq '$LASTEXITCODE'
})
if ($lastExitCodeVariableTokens.Count -gt 0) {
    throw "Visual C++ runtime installation must not read an uninitialized LASTEXITCODE under StrictMode."
}
$projectContent = Get-Content -LiteralPath (Join-Path $repoRoot "pyproject.toml") -Raw
if (-not $projectContent.Contains('version = "0.1.1"') -or
    -not $installScriptContent.Contains('"dr-saadat-backend==0.1.1"')) {
    throw "Installer must install the exact backend wheel version produced by this source revision."
}
$commonModuleContent = Get-Content -LiteralPath $modulePath -Raw
$programFilesContracts = @(
    "function Get-ClinicProgramFilesRoot",
    '[Environment]::GetEnvironmentVariable("ProgramW6432", "Process")',
    "Saadat Clinic runtime provisioning must run in 64-bit Windows PowerShell."
)
foreach ($programFilesContract in $programFilesContracts) {
    if (-not $commonModuleContent.Contains($programFilesContract)) {
        throw "Windows x64 runtime installation is missing its native Program Files/process-architecture contract: $programFilesContract"
    }
}
foreach ($installPathContract in @(
    '[string]$InstallRoot = ""',
    '$InstallRoot = Join-Path (Get-ClinicProgramFilesRoot) "SaadatClinic"'
)) {
    if (-not $installScriptContent.Contains($installPathContract)) {
        throw "Host installation must resolve its default root from native 64-bit Program Files: $installPathContract"
    }
}
$pythonInstallerContracts = @(
    '$pythonInstallerArguments = @(',
    '(''TargetDir="{0}"'' -f $pythonRoot)',
    '$pythonInstallerLog = Join-Path $logsRoot "python-installer.log"',
    '"/log"',
    '$pythonProcess = Start-Process -FilePath $pythonInstaller -ArgumentList $pythonInstallerArguments -Wait -PassThru',
    '$pythonExitCode = [int]$pythonProcess.ExitCode'
)
foreach ($pythonInstallerContract in $pythonInstallerContracts) {
    if (-not $installScriptContent.Contains($pythonInstallerContract)) {
        throw "Private Python installation must quote its target path and capture process diagnostics: $pythonInstallerContract"
    }
}

$windowsServicePath = Join-Path $repoRoot "dr_saadat\config\windows_service.py"
$windowsServiceContent = Get-Content -LiteralPath $windowsServicePath -Raw
$healthEndpointPath = Join-Path $repoRoot "dr_saadat\apps\core\api\health.py"
$healthEndpointContent = Get-Content -LiteralPath $healthEndpointPath -Raw
if (-not $windowsServiceContent.Contains('raise SystemExit(run(waitress_arguments))') -or
    -not $windowsServiceContent.Contains('waitress_arguments = @(') -and
    -not $windowsServiceContent.Contains('waitress_arguments = [') -or
    $windowsServiceContent.Contains('sys.argv = [')) {
    throw "Windows API service must pass its explicit Waitress argument vector; waitress.runner.run captures sys.argv at import time."
}
if (-not $commonModuleContent.Contains("[Parameter(Mandatory)][AllowEmptyString()][string[]]`$ArgumentList")) {
    throw "Native process invocation must preserve intentionally empty optional command-line arguments."
}
$restrictedAclContracts = @(
    '$systemGrant = "*S-1-5-18:$inheritance(F)"',
    '$administratorsGrant = "*S-1-5-32-544:$inheritance(F)"',
    '$serviceGrant = "*S-1-5-19:$inheritance(F)"',
    '/grant:r $systemGrant $administratorsGrant $serviceGrant /C'
)
foreach ($contract in $restrictedAclContracts) {
    if (-not $commonModuleContent.Contains($contract)) {
        throw "Restricted directory ACLs must be inherited by child files for SYSTEM, Administrators, and LocalService."
    }
}
if (-not $installScriptContent.Contains('("--address=" + $ClinicAddress)') -or
    -not $installScriptContent.Contains('("--responsible-doctor-name=" + $ResponsibleDoctorName)') -or
    -not $installScriptContent.Contains('("--phone-number=" + $ClinicPhoneNumber)')) {
    throw "Django provisioning must pass empty optional values as explicit --option=value arguments."
}
if (-not $installScriptContent.Contains('[string]$BundleRoot = ""') -or
    -not $installScriptContent.Contains('if ([string]::IsNullOrWhiteSpace($BundleRoot)) {') -or
    -not $installScriptContent.Contains('$BundleRoot = Join-Path $PSScriptRoot "..\..\artifacts\offline"')) {
    throw "Installer default bundle path must be resolved after parameter binding for Windows PowerShell 5.1."
}

$runnerContent = Get-Content -LiteralPath (Join-Path $installerRoot "Invoke-ClinicRuntimeInstaller.ps1") -Raw
$customInstallStart = $nsisContent.IndexOf("!macro customInstall")
$customInstallEnd = $nsisContent.IndexOf("!macroend", $customInstallStart)
$customInstallContent = $nsisContent.Substring($customInstallStart, $customInstallEnd - $customInstallStart)
if ($customInstallContent.Contains("nsExec::ExecToLog") -or -not $customInstallContent.Contains('Exec $ClinicProvisioningCommand') -or -not $customInstallContent.Contains('ExecWait $ClinicProvisioningCommand $0') -or
    -not $nsisContent.Contains("ClinicProvisioningPoll") -or -not $nsisContent.Contains("Page custom ClinicProvisioningPageCreate ClinicProvisioningPageLeave") -or
    -not $nsisContent.Contains("!insertmacro MUI_PAGE_FINISH")) {
    throw "Interactive Host/Client provisioning must run asynchronously and be monitored by a responsive NSIS progress page."
}
foreach ($runnerContract in @(
    "Start-Transcript",
    "Stop-Transcript",
    'Move-Item -LiteralPath $temporaryResult',
    'exit $exitCode',
    '[string]$InstallRoot = ""',
    '$installerArguments.InstallRoot = $InstallRoot'
)) {
    if (-not $runnerContent.Contains($runnerContract)) {
        throw "Background installer runner is missing its logging/result contract: $runnerContract"
    }
}
if (-not $commonModuleContent.Contains('$payload.runtime_instance_id -eq $ExpectedRuntimeInstanceId') -or
    -not $installScriptContent.Contains('-ExpectedRuntimeInstanceId $runtimeInstanceId') -or
    -not $windowsServiceContent.Contains('environment.get("DR_SAADAT_API_PORT", "8000")') -or
    -not $healthEndpointContent.Contains('os.environ.get("DR_SAADAT_RUNTIME_INSTANCE_ID", "")')) {
    throw "Host readiness must identify the configured API instance and use its protected listen port."
}

$removeScriptContent = Get-Content -LiteralPath (Join-Path $installerRoot "Remove-ClinicRuntime.ps1") -Raw
foreach ($removalContract in @(
    '$installationConfig.mode -eq "client"',
    'Shared Host services, runtimes, and clinic data were not touched.',
    '$installationConfig.mode -ne "host"'
)) {
    if (-not $removeScriptContent.Contains($removalContract)) {
        throw "Uninstaller is missing its role-isolation contract: $removalContract"
    }
}
if (-not (Get-Content -LiteralPath $modulePath -Raw).Contains("function Read-ClinicRuntimeConfig") -or
    -not (Get-Content -LiteralPath $modulePath -Raw).Contains('[IO.File]::ReadAllText($Path, [Text.Encoding]::UTF8)') -or
    -not $installScriptContent.Contains('Read-ClinicRuntimeConfig -Path $clientConfigPath')) {
    throw "Host role recovery must read the UTF-8 client.json configuration without corrupting Persian clinic profile values."
}
$removeScriptContent = Get-Content -LiteralPath (Join-Path $installerRoot "Remove-ClinicRuntime.ps1") -Raw
foreach ($removePathContract in @(
    '[string]$InstallRoot = ""',
    '$InstallRoot = Join-Path (Get-ClinicProgramFilesRoot) "SaadatClinic"'
)) {
    if (-not $removeScriptContent.Contains($removePathContract)) {
        throw "Runtime removal must resolve the same native 64-bit Program Files directory: $removePathContract"
    }
}
$pythonRemovalContracts = @(
    '$registeredPythonIsClinicPrivate =',
    'if ($registeredPythonIsClinicPrivate) {',
    'Only invoke the official Python uninstaller when its machine-wide',
    'Preserving pre-existing system Python at'
)
foreach ($pythonRemovalContract in $pythonRemovalContracts) {
    if (-not $removeScriptContent.Contains($pythonRemovalContract)) {
        throw "Uninstall must distinguish the clinic-private Python runtime from a pre-existing system Python installation: $pythonRemovalContract"
    }
}
if ($removeScriptContent.Contains('The registered Python 3.14 installation does not match the private Saadat Clinic runtime. Refusing to uninstall another Python installation.')) {
    throw "Uninstall still blocks when the clinic-private runtime is only a copy of an existing system Python installation."
}
if (-not $installScriptContent.Contains('A non-Client installation already owns this machine configuration.')) {
    throw "Client installation must not overwrite an existing Host role configuration."
}
if (-not $installScriptContent.Contains('Host runtime or persistent data already exists on this machine.')) {
    throw "Client installation must refuse orphaned Host services, database data, and protected secrets."
}
if (-not $installScriptContent.Contains('$postgresPort = Get-ClinicAvailableLoopbackPort') -or
    -not $installScriptContent.Contains('$existingApiPort = [int]$previousApiUri.Port') -or
    -not $installScriptContent.Contains('$postgresPort = [int]$existingDatabaseUrlMatch.Groups["port"].Value') -or
    -not $commonModuleContent.Contains("function Get-ClinicAvailableLoopbackPort")) {
    throw "Host runtime must select collision-free loopback ports instead of assuming fixed ports."
}

if (-not $installScriptContent.Contains('$databaseUrlForPort = [regex]::Match(') -or
    -not $installScriptContent.Contains('$databaseUrlForPort.Groups["prefix"].Value') -or
    $installScriptContent.Contains('(''$1'' + $postgresPort + ''$2'')')) {
    throw "Host database port updates must rebuild the validated URL from captured components, not regex replacement tokens."
}
$databaseUrlFixture = "postgresql://dr_saadat:AbCdEf0123456789_-@127.0.0.1:5432/dr_saadat"
$databaseUrlFixtureMatch = [regex]::Match(
    $databaseUrlFixture,
    '^(?<prefix>postgresql://dr_saadat:[A-Za-z0-9_-]+@127\.0\.0\.1:)(?<port>[0-9]{1,5})(?<suffix>/dr_saadat)\z'
)
if (-not $databaseUrlFixtureMatch.Success) {
    throw "A valid URL-safe PostgreSQL connection string was rejected by the port rewrite contract."
}
$databaseUrlRewritten = $databaseUrlFixtureMatch.Groups["prefix"].Value + "15432" + $databaseUrlFixtureMatch.Groups["suffix"].Value
if ($databaseUrlRewritten -ne "postgresql://dr_saadat:AbCdEf0123456789_-@127.0.0.1:15432/dr_saadat") {
    throw "PostgreSQL port rewrite changed credentials or produced a malformed database URL."
}

if (-not $installScriptContent.Contains('A non-Host installation already owns this machine configuration.')) {
    throw "Host installation must not overwrite an existing Client role configuration."
}
foreach ($upgradeContract in @(
    '$isUpgrade = $Role -eq "Auto"',
    'foreach ($serviceName in @("SaadatClinicApi", "SaadatClinicPostgreSQL"))',
    'Clinic data and protected recovery credentials are intentionally retained'
)) {
    if (-not $installScriptContent.Contains($upgradeContract)) {
        throw "Installer is missing its in-place upgrade/data-preservation contract: $upgradeContract"
    }
}
$hostRepairContracts = @(
    'Re-running setup in Host mode on a machine that already belongs to this',
    'if ($Role -eq "Host" -and (Test-Path -LiteralPath $clientConfigPath -PathType Leaf))',
    '$existingHostConfig.mode -eq "host"',
    '$ClinicName = [string]$existingHostConfig.clinicName',
    '$ResponsibleDoctorName = [string]$existingHostConfig.responsibleDoctorName',
    '$Timezone = [string]$existingHostConfig.timezone',
    '$Role = "Auto"'
)
foreach ($hostRepairContract in $hostRepairContracts) {
    if (-not $installScriptContent.Contains($hostRepairContract)) {
        throw "Repeated Host setup must enter the guarded repair path while preserving the previous clinic configuration: $hostRepairContract"
    }
}
$hostRepairDetectionPosition = $installScriptContent.IndexOf('if ($Role -eq "Host" -and (Test-Path -LiteralPath $clientConfigPath -PathType Leaf))')
$upgradeModePosition = $installScriptContent.IndexOf('$isUpgrade = $Role -eq "Auto"')
if ($hostRepairDetectionPosition -lt 0 -or $upgradeModePosition -le $hostRepairDetectionPosition) {
    throw "Existing Host detection must run before upgrade mode is calculated."
}
# The script has separate Client and Host branches; inspect the final
# Host-specific occurrences rather than matching the earlier Client path.
$validateOnlyPosition = $installScriptContent.LastIndexOf('if ($ValidateOnly) {')
$shouldProcessPosition = $installScriptContent.LastIndexOf('if (-not $PSCmdlet.ShouldProcess($installRootFull')
$runtimePrerequisitePosition = $installScriptContent.LastIndexOf('Ensure-ClinicVisualCppRuntime -InstallerPath $vcRuntimeInstaller')
$upgradeStopPosition = $installScriptContent.IndexOf('if ($isUpgrade) {', $runtimePrerequisitePosition)
if ($validateOnlyPosition -lt 0 -or $shouldProcessPosition -lt $validateOnlyPosition -or
    $runtimePrerequisitePosition -lt $shouldProcessPosition -or $upgradeStopPosition -lt $runtimePrerequisitePosition) {
    throw "Upgrade service teardown must occur only after validation, ShouldProcess approval, and prerequisite checks."
}

$pythonInstallContracts = @(
    "function Get-ClinicRegisteredPythonInstall",
    '.GetValue("DisplayName", "")',
    "HKLM:\SOFTWARE\Python\PythonCore\3.14\InstallPath",
    "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
    'BundleRegistered = $true',
    "A registered CPython 3.14 runtime was found",
    'Test-ClinicPythonRuntimeVersion -Version $registeredPython.Version',
    "copying it into the clinic-private runtime directory without changing the existing system installation",
    'Set-ClinicRuntimeReadAcl -Path $targetRoot',
    "supported CPython 3.14 ABI"
)
foreach ($contract in $pythonInstallContracts) {
    if (-not $installScriptContent.Contains($contract)) {
        throw "Private Python provisioning is missing its safe existing-runtime handling contract: $contract"
    }
}

if (-not $commonModuleContent.Contains("function Test-ClinicPythonRuntimeVersion") -or
    -not $installScriptContent.Contains('Test-ClinicPythonRuntimeVersion -Version $registeredPython.Version')) {
    throw "Private Python provisioning must validate the supported CPython 3.14 ABI before copying an existing system runtime."
}
foreach ($pythonSmokeContract in @(
    'import ensurepip, ssl, sqlite3, venv',
    '& $pythonExe -m pip --version',
    'standard modules and pip are ready'
)) {
    if (-not $installScriptContent.Contains($pythonSmokeContract)) {
        throw "Private Python runtime must validate required standard modules and pip before creating the application venv: $pythonSmokeContract"
    }
}

$postgresPasswordAclContracts = @(
    "function Set-ClinicPostgresDataBootstrapAcl",
    '[Security.Principal.WindowsIdentity]::GetCurrent().User.Value',
    'Set-ClinicPostgresDataBootstrapAcl -Path $postgresData',
    "function Set-ClinicPostgresPasswordDirectoryBootstrapAcl",
    '$stalePasswordFiles = @(Get-ChildItem -LiteralPath $DirectoryPath -Filter "postgresql-superuser-*.tmp" -File -ErrorAction Stop)',
    '/setowner "*$installingUserSid" /C',
    '/grant:r "*$($installingUserSid):(F)" /C',
    'Remove-Item -LiteralPath $stalePasswordFile.FullName -Force -ErrorAction Stop',
    '$postgresPasswordFile = Join-Path $secretsRoot ("postgresql-superuser-" + [Guid]::NewGuid().ToString("N") + ".tmp")',
    'Set-ClinicPostgresPasswordDirectoryBootstrapAcl -DirectoryPath $secretsRoot',
    "function Set-ClinicPostgresPasswordFileAcl",
    '[Security.Principal.WindowsIdentity]::GetCurrent().User.Value',
    '$FilePath /grant:r "*S-1-5-19:(R)" "*$($installingUserSid):(F)" /C',
    'Set-ClinicPostgresPasswordFileAcl -DirectoryPath $secretsRoot -FilePath $postgresPasswordFile'
)
foreach ($contract in $postgresPasswordAclContracts) {
    if (-not $installScriptContent.Contains($contract)) {        throw "PostgreSQL bootstrap password-file access is missing its restricted installing-account ACL contract: $contract"
    }
}
$postgresPasswordDirectoryAclPosition = $installScriptContent.IndexOf('Set-ClinicPostgresPasswordDirectoryBootstrapAcl -DirectoryPath $secretsRoot')
$existingHostDataBranchPosition = $installScriptContent.IndexOf('if (-not $existingHostData)')
if ($postgresPasswordDirectoryAclPosition -le 0 -or $existingHostDataBranchPosition -le $postgresPasswordDirectoryAclPosition) {
    throw "Stale PostgreSQL bootstrap secrets must be cleaned before fresh-install versus existing-database branching."
}
$postgresPasswordAclPosition = $installScriptContent.IndexOf('Set-ClinicPostgresPasswordFileAcl -DirectoryPath $secretsRoot -FilePath $postgresPasswordFile')
$postgresPasswordWritePosition = $installScriptContent.IndexOf('[IO.File]::WriteAllText($postgresPasswordFile')
$initdbPasswordPosition = $installScriptContent.IndexOf('Invoke-ClinicPostgresInitDb -Executable (Join-Path $postgresBin "initdb.exe")')
if ($postgresPasswordDirectoryAclPosition -le 0 -or $postgresPasswordWritePosition -le $postgresPasswordDirectoryAclPosition -or $postgresPasswordAclPosition -le $postgresPasswordWritePosition -or $initdbPasswordPosition -le $postgresPasswordAclPosition) {
    throw "PostgreSQL bootstrap password-file ACL must be applied after writing the temporary secret and before initdb."
}

foreach ($cleanupContract in @(
    'Remove-Item -LiteralPath $postgresPasswordFile -Force',
    'Set-ClinicSecretReadAcl -Path $secretsRoot -Directory'
)) {
    if (-not $installScriptContent.Contains($cleanupContract)) {
        throw "PostgreSQL bootstrap must remove its plaintext password and restore the restricted secrets ACL."
    }
}

$dataCreatePosition = $installScriptContent.IndexOf('New-Item -ItemType Directory -Path $postgresData -Force')
$dataRestrictedPosition = $installScriptContent.IndexOf('Set-ClinicRestrictedAcl -Path $postgresData -Directory')
$dataBootstrapAclPosition = $installScriptContent.IndexOf('Set-ClinicPostgresDataBootstrapAcl -Path $postgresData')
if ($dataCreatePosition -lt 0 -or $dataRestrictedPosition -le $dataCreatePosition -or $dataBootstrapAclPosition -le $dataRestrictedPosition -or $initdbPasswordPosition -le $dataBootstrapAclPosition) {
    throw "PostgreSQL data-directory bootstrap ACL must grant the installing account access after the restricted ACL and before initdb."
}

$initdbAclRestorePosition = $installScriptContent.IndexOf('Set-ClinicRestrictedAcl -Path $postgresData -Directory', $initdbPasswordPosition)
if ($initdbAclRestorePosition -le $initdbPasswordPosition) {
    throw "PostgreSQL data-directory ACL must be restored immediately after initdb, including on failure."
}

$postgresConfigQueryContracts = @(
    "function Get-ClinicPostgresConfigValue",
    'New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\LOCAL SERVICE" -LogonType ServiceAccount -RunLevel Limited',
    'Get-ClinicPostgresConfigValue -Executable $postgresExecutable -DataDirectory $postgresData -Setting "listen_addresses"',
    'Get-ClinicPostgresConfigValue -Executable $postgresExecutable -DataDirectory $postgresData -Setting "port"',
    '[Text.Encoding]::Unicode.GetBytes($command)',
    'postgres-config-" + $diagnosticId + ".out"',
    'postgres-config-" + $diagnosticId + ".err"',
    'postgres-config-" + $diagnosticId + ".exit"',
    "1> ''{3}'' 2> ''{4}''",
    '[string]$exitCode); [IO.File]::Move(',
    'exit $exitCode',
    'Test-Path -LiteralPath $exitFile -PathType Leaf',
    'foreach ($temporaryFile in @($outputFile, $errorFile, $exitFile, $temporaryExitFile))'
)
foreach ($contract in $postgresConfigQueryContracts) {
    if (-not $installScriptContent.Contains($contract)) {
        throw "PostgreSQL configuration inspection is missing source contract: $contract"
    }
}
$postgresNetworkConfigContracts = @(
    "function Set-ClinicPostgresNetworkConfig",
    "listen_addresses = '127.0.0.1'",
    'port = $Port',
    "password_encryption = 'scram-sha-256'",
    '$backupPath = $Path + ".pre-saadat-network-"',
    'Set-ClinicPostgresNetworkConfig -Path $postgresConfig -Port $postgresPort'
)
foreach ($contract in $postgresNetworkConfigContracts) {
    if (-not $installScriptContent.Contains($contract)) {
        throw "PostgreSQL loopback-only network settings must be enforced idempotently for both fresh and recovered data directories."
    }
}
$postgresNetworkConfigCallPosition = $installScriptContent.IndexOf('Set-ClinicPostgresNetworkConfig -Path $postgresConfig')
$postgresListenValidationPosition = $installScriptContent.IndexOf('$effectiveListenAddresses = Get-ClinicPostgresConfigValue')
if ($postgresNetworkConfigCallPosition -le $existingHostDataBranchPosition -or $postgresListenValidationPosition -le $postgresNetworkConfigCallPosition) {
    throw "PostgreSQL loopback-only settings must be applied after fresh/existing data branching and before effective configuration validation."
}

$postgresConfigFunctionStart = $installScriptContent.IndexOf('function Get-ClinicPostgresConfigValue {')
$postgresConfigFunctionEnd = $installScriptContent.IndexOf('function Set-ClinicAdminSecretAcl {', $postgresConfigFunctionStart)
if ($postgresConfigFunctionStart -lt 0 -or $postgresConfigFunctionEnd -le $postgresConfigFunctionStart) {
    throw "PostgreSQL configuration inspection function boundaries could not be identified."
}
$postgresConfigFunctionContent = $installScriptContent.Substring($postgresConfigFunctionStart, $postgresConfigFunctionEnd - $postgresConfigFunctionStart)
if ($postgresConfigFunctionContent.Contains('2>&1') -or $postgresConfigFunctionContent.Contains('(& $postgresExecutable -D $postgresData -C')) {
    throw "PostgreSQL configuration inspection must not merge native streams or execute postgres.exe -C from the elevated installer."
}

$postgresInitDbContracts = @(
    "function Invoke-ClinicPostgresInitDb",
    'New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\LOCAL SERVICE" -LogonType ServiceAccount -RunLevel Limited',
    'Register-ScheduledTask -TaskName $taskName',
    'Start-ScheduledTask -TaskName $taskName',
    'Unregister-ScheduledTask -TaskName $taskName -Confirm:$false',
    'Invoke-ClinicPostgresInitDb -Executable (Join-Path $postgresBin "initdb.exe")'
)
foreach ($contract in $postgresInitDbContracts) {
    if (-not $installScriptContent.Contains($contract)) {
        throw "PostgreSQL initdb must execute as the unprivileged LocalService account with bounded task cleanup."
    }
}

$postgresRuntimeAclContracts = @(
    "function Set-ClinicPostgresRuntimeReadAcl",
    "'*S-1-5-32-545:(OI)(CI)(RX)'",
    'Set-ClinicPostgresRuntimeReadAcl -Path (Split-Path -Parent $postgresBin)'
)
foreach ($contract in $postgresRuntimeAclContracts) {
    if (-not $installScriptContent.Contains($contract)) {
        throw "PostgreSQL restricted-token runtime access is missing its ACL contract: $contract"
    }
}
$postgresBinPosition = $installScriptContent.IndexOf('$postgresBin = $pgCtl.Directory.FullName')
$postgresAclPosition = $installScriptContent.IndexOf('Set-ClinicPostgresRuntimeReadAcl -Path (Split-Path -Parent $postgresBin)')
$initdbPosition = $installScriptContent.IndexOf('Invoke-ClinicPostgresInitDb -Executable (Join-Path $postgresBin "initdb.exe")')
if ($postgresBinPosition -lt 0 -or $postgresAclPosition -le $postgresBinPosition -or $initdbPosition -le $postgresAclPosition) {
    throw "PostgreSQL restricted-token runtime ACL must be applied after binary discovery and before initdb."
}

if ($nsisContent.Contains('\${')) { throw "NSIS macro references contain an invalid escaped prefix." }
$desktopPackage = Get-Content -LiteralPath $desktopPackagePath -Raw | ConvertFrom-Json
if ($desktopPackage.build.files -notcontains "request-origin.cjs") {
    throw "Electron packaging must include the request-origin security helper."
}
$installerResources = $desktopPackage.build.extraResources | Where-Object { $_.to -eq "installer" }
if (-not $installerResources -or $installerResources.filter -notcontains "Invoke-ClinicRuntimeInstaller.ps1") {
    throw "Electron packaging must include the background runtime installer runner."
}

foreach ($path in $scriptPaths) {
    $tokens = $null
    $parseErrors = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$parseErrors)
    if ($parseErrors.Count -gt 0) {
        $messages = ($parseErrors | ForEach-Object { $_.Message }) -join "; "
        throw "PowerShell syntax validation failed for '$path': $messages"
    }
}

Import-Module $modulePath -Force

foreach ($pythonVersionFixture in @("3.14.0", "3.14.10", "3.14.18")) {
    if (-not (Test-ClinicPythonRuntimeVersion -Version $pythonVersionFixture)) {
        throw "Supported CPython 3.14 version was rejected: $pythonVersionFixture"
    }
}
foreach ($pythonVersionFixture in @("3.13.12", "3.15.0", "3.invalid", "")) {
    if (Test-ClinicPythonRuntimeVersion -Version $pythonVersionFixture) {
        throw "Unsupported Python runtime version was accepted: '$pythonVersionFixture'"
    }
}

$previousProgramW6432 = [Environment]::GetEnvironmentVariable("ProgramW6432", "Process")
$previousProgramFiles = [Environment]::GetEnvironmentVariable("ProgramFiles", "Process")
try {
    [Environment]::SetEnvironmentVariable("ProgramW6432", "C:\Program Files", "Process")
    [Environment]::SetEnvironmentVariable("ProgramFiles", "C:\Program Files (x86)", "Process")
    if ((Get-ClinicProgramFilesRoot) -ne "C:\Program Files") {
        throw "Runtime install root did not prefer native 64-bit Program Files over the WOW64 ProgramFiles value."
    }
} finally {
    [Environment]::SetEnvironmentVariable("ProgramW6432", $previousProgramW6432, "Process")
    [Environment]::SetEnvironmentVariable("ProgramFiles", $previousProgramFiles, "Process")
}

$allocatedApiPort = Get-ClinicAvailableLoopbackPort
$allocatedDatabasePort = Get-ClinicAvailableLoopbackPort
while ($allocatedDatabasePort -eq $allocatedApiPort) {
    $allocatedDatabasePort = Get-ClinicAvailableLoopbackPort
}
if ($allocatedApiPort -lt 1 -or $allocatedApiPort -gt 65535 -or
    $allocatedDatabasePort -lt 1 -or $allocatedDatabasePort -gt 65535 -or
    $allocatedApiPort -eq $allocatedDatabasePort -or
    -not (Test-ClinicLoopbackPortAvailable -Port $allocatedApiPort) -or
    -not (Test-ClinicLoopbackPortAvailable -Port $allocatedDatabasePort)) {
    throw "Dynamic loopback port allocation did not return two distinct bindable ports."
}

Assert-ClinicWindowsHost -SkipAdministratorCheck

$validOrigin = ConvertTo-ClinicApiOrigin -Value "https://clinic.example:8443/"
if ($validOrigin -ne "https://clinic.example:8443") {
    throw "HTTPS origin normalization returned an unexpected value."
}

$invalidOrigins = @(
    "http://clinic.example",
    "https://clinic.example/api",
    "https://clinic.example?",
    "https://clinic.example#",
    "https://clinic.example/path/..",
    "https://clinic.example\\path",
    "https://user:password@clinic.example",
    "https://clinic.example?token=secret",
    "https://clinic.example#fragment"
)
foreach ($origin in $invalidOrigins) {
    $rejected = $false
    try { [void](ConvertTo-ClinicApiOrigin -Value $origin) } catch { $rejected = $true }
    if (-not $rejected) { throw "Unsafe Client API origin was accepted: $origin" }
}


$configFixtureRoot = Join-Path ([IO.Path]::GetTempPath()) ("saadat-installer-config-test-" + [guid]::NewGuid().ToString("N"))
$null = New-Item -ItemType Directory -Path $configFixtureRoot -Force
try {
    $configFixturePath = Join-Path $configFixtureRoot "client.json"
    $expectedClinicName = [string]::Concat([char]0x06A9, [char]0x0644, [char]0x06CC, [char]0x0646, [char]0x06CC, [char]0x06A9, [char]0x0020, [char]0x062F, [char]0x06A9, [char]0x062A, [char]0x0631, [char]0x0020, [char]0x0633, [char]0x0639, [char]0x0627, [char]0x062F, [char]0x062A)
    $expectedDoctorName = [string]::Concat([char]0x062F, [char]0x06A9, [char]0x062A, [char]0x0631, [char]0x0020, [char]0x0633, [char]0x0639, [char]0x0627, [char]0x062F, [char]0x062A)
    $configFixture = [ordered]@{
        mode = "host"
        clinicName = $expectedClinicName
        responsibleDoctorName = $expectedDoctorName
    }
    [IO.File]::WriteAllText($configFixturePath, ($configFixture | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    $loadedConfig = Read-ClinicRuntimeConfig -Path $configFixturePath
    if ($loadedConfig.clinicName -cne $expectedClinicName -or $loadedConfig.responsibleDoctorName -cne $expectedDoctorName) {
        throw "UTF-8 clinic profile values were not preserved when reading client.json."
    }} finally {
    Remove-Item -LiteralPath $configFixtureRoot -Recurse -Force -ErrorAction SilentlyContinue
}

$tempRoot = Join-Path ([IO.Path]::GetTempPath()) ("saadat-installer-path-test-" + [guid]::NewGuid().ToString("N"))
$installPath = Join-Path $tempRoot "application"
$dataPath = Join-Path $tempRoot "persistent-data"
Assert-ClinicInstallPaths -InstallRoot $installPath -DataRoot $dataPath

$nestedRejected = $false
try {
    Assert-ClinicInstallPaths -InstallRoot $installPath -DataRoot (Join-Path $installPath "data")
} catch {
    $nestedRejected = $true
}
if (-not $nestedRejected) { throw "Nested application/data directories were accepted." }

$secretA = New-ClinicRandomSecret -ByteCount 48
$secretB = New-ClinicRandomSecret -ByteCount 48
if ($secretA.Length -lt 60 -or $secretA -eq $secretB) {
    throw "Cryptographic runtime secret generation did not produce distinct high-entropy values."
}

if ($env:OS -eq "Windows_NT") {
    $plaintext = [Text.Encoding]::UTF8.GetBytes("installer-dpapi-roundtrip")
    $protected = Protect-ClinicMachineSecret -Plaintext $plaintext
    $unprotected = Unprotect-ClinicMachineSecret -Ciphertext $protected
    if ([Text.Encoding]::UTF8.GetString($unprotected) -ne "installer-dpapi-roundtrip") {
        throw "DPAPI LocalMachine protect/unprotect round-trip failed."
    }
    [Array]::Clear($plaintext, 0, $plaintext.Length)
    [Array]::Clear($unprotected, 0, $unprotected.Length)
}


$tempServiceRoot = Join-Path ([IO.Path]::GetTempPath()) ("saadat-winsw-test-" + [guid]::NewGuid().ToString("N"))
$null = New-Item -ItemType Directory -Path $tempServiceRoot -Force
try {
    $serviceXmlPath = Join-Path $tempServiceRoot "SaadatClinicApi.xml"
    New-ClinicWinSwConfig -Path $serviceXmlPath -ServiceId "SaadatClinicApi" -ServiceName "Saadat Clinic API & Runtime" -Executable "C:\Clinic\python.exe" -Arguments "-m dr_saadat.config.windows_service" -WorkingDirectory "C:\Clinic\backend" -LogPath "C:\ProgramData\SaadatClinic\logs" -EnvironmentXml '<env name="DR_SAADAT_SECRETS_FILE" value="C:\ProgramData\SaadatClinic\secrets\api.dpapi" />'
    [xml]$serviceXml = Get-Content -LiteralPath $serviceXmlPath -Raw
    if ($serviceXml.service.id -ne "SaadatClinicApi" -or $serviceXml.service.name -ne "Saadat Clinic API & Runtime" -or $serviceXml.service.executable -ne "C:\Clinic\python.exe") {
        throw "WinSW service XML did not preserve and safely encode its configuration values."
    }
    if ($serviceXml.service.serviceaccount.user -ne "LocalService") {
        throw "WinSW API service must run as LocalService."
    }

    $postgresXmlPath = Join-Path $tempServiceRoot "SaadatClinicPostgreSQL.xml"
    New-ClinicWinSwConfig -Path $postgresXmlPath -ServiceId "SaadatClinicPostgreSQL" -ServiceName "Saadat Clinic PostgreSQL" -Executable "C:\Clinic\postgres.exe" -WorkingDirectory "C:\Clinic" -LogPath "C:\Clinic\logs" -StartArguments '-D "C:\Clinic Data\postgresql"' -StopExecutable "C:\Clinic\pg_ctl.exe" -StopArguments '-D "C:\Clinic Data\postgresql" -m fast stop'
    [xml]$postgresXml = Get-Content -LiteralPath $postgresXmlPath -Raw
    if ($postgresXml.service.startarguments -notlike '*Clinic Data*' -or $postgresXml.service.stopexecutable -ne "C:\Clinic\pg_ctl.exe") {
        throw "WinSW PostgreSQL graceful start/stop XML is invalid."
    }
} finally {
    Remove-Item -LiteralPath $tempServiceRoot -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host "PASS: installer PowerShell syntax, HTTPS Client origin validation, path separation, random secrets, DPAPI round-trip, and WinSW XML generation."
if (-not $installScriptContent.Contains('A non-Host installation already owns this machine configuration.')) {
    throw "Host installation must not overwrite an existing Client role configuration."
}
foreach ($upgradeContract in @(
    '$isUpgrade = $Role -eq "Auto"',
    'foreach ($serviceName in @("SaadatClinicApi", "SaadatClinicPostgreSQL"))',
    'Clinic data and protected recovery credentials are intentionally retained'
)) {
    if (-not $installScriptContent.Contains($upgradeContract)) {
        throw "Installer is missing its in-place upgrade/data-preservation contract: $upgradeContract"
    }
}
# The script has separate Client and Host branches; inspect the final
# Host-specific occurrences rather than matching the earlier Client path.
$validateOnlyPosition = $installScriptContent.LastIndexOf('if ($ValidateOnly) {')
$shouldProcessPosition = $installScriptContent.LastIndexOf('if (-not $PSCmdlet.ShouldProcess($installRootFull')
$runtimePrerequisitePosition = $installScriptContent.LastIndexOf('Ensure-ClinicVisualCppRuntime -InstallerPath $vcRuntimeInstaller')
$upgradeStopPosition = $installScriptContent.IndexOf('if ($isUpgrade) {', $runtimePrerequisitePosition)
if ($validateOnlyPosition -lt 0 -or $shouldProcessPosition -lt $validateOnlyPosition -or
    $runtimePrerequisitePosition -lt $shouldProcessPosition -or $upgradeStopPosition -lt $runtimePrerequisitePosition) {
    throw "Upgrade service teardown must occur only after validation, ShouldProcess approval, and prerequisite checks."
}


$postgresPasswordAclContracts = @(
    "function Set-ClinicPostgresDataBootstrapAcl",
    '[Security.Principal.WindowsIdentity]::GetCurrent().User.Value',
    'Set-ClinicPostgresDataBootstrapAcl -Path $postgresData',
    "function Set-ClinicPostgresPasswordDirectoryBootstrapAcl",
    '$stalePasswordFiles = @(Get-ChildItem -LiteralPath $DirectoryPath -Filter "postgresql-superuser-*.tmp" -File -ErrorAction Stop)',
    '/setowner "*$installingUserSid" /C',
    '/grant:r "*$($installingUserSid):(F)" /C',
    'Remove-Item -LiteralPath $stalePasswordFile.FullName -Force -ErrorAction Stop',
    '$postgresPasswordFile = Join-Path $secretsRoot ("postgresql-superuser-" + [Guid]::NewGuid().ToString("N") + ".tmp")',
    'Set-ClinicPostgresPasswordDirectoryBootstrapAcl -DirectoryPath $secretsRoot',
    "function Set-ClinicPostgresPasswordFileAcl",
    '[Security.Principal.WindowsIdentity]::GetCurrent().User.Value',
    '$FilePath /grant:r "*S-1-5-19:(R)" "*$($installingUserSid):(F)" /C',
    'Set-ClinicPostgresPasswordFileAcl -DirectoryPath $secretsRoot -FilePath $postgresPasswordFile'
)
foreach ($contract in $postgresPasswordAclContracts) {
    if (-not $installScriptContent.Contains($contract)) {        throw "PostgreSQL bootstrap password-file access is missing its restricted installing-account ACL contract: $contract"
    }
}
$postgresPasswordDirectoryAclPosition = $installScriptContent.IndexOf('Set-ClinicPostgresPasswordDirectoryBootstrapAcl -DirectoryPath $secretsRoot')
$existingHostDataBranchPosition = $installScriptContent.IndexOf('if (-not $existingHostData)')
if ($postgresPasswordDirectoryAclPosition -le 0 -or $existingHostDataBranchPosition -le $postgresPasswordDirectoryAclPosition) {
    throw "Stale PostgreSQL bootstrap secrets must be cleaned before fresh-install versus existing-database branching."
}
$postgresPasswordAclPosition = $installScriptContent.IndexOf('Set-ClinicPostgresPasswordFileAcl -DirectoryPath $secretsRoot -FilePath $postgresPasswordFile')
$postgresPasswordWritePosition = $installScriptContent.IndexOf('[IO.File]::WriteAllText($postgresPasswordFile')
$initdbPasswordPosition = $installScriptContent.IndexOf('Invoke-ClinicPostgresInitDb -Executable (Join-Path $postgresBin "initdb.exe")')
if ($postgresPasswordDirectoryAclPosition -le 0 -or $postgresPasswordWritePosition -le $postgresPasswordDirectoryAclPosition -or $postgresPasswordAclPosition -le $postgresPasswordWritePosition -or $initdbPasswordPosition -le $postgresPasswordAclPosition) {
    throw "PostgreSQL bootstrap password-file ACL must be applied after writing the temporary secret and before initdb."
}

foreach ($cleanupContract in @(
    'Remove-Item -LiteralPath $postgresPasswordFile -Force',
    'Set-ClinicSecretReadAcl -Path $secretsRoot -Directory'
)) {
    if (-not $installScriptContent.Contains($cleanupContract)) {
        throw "PostgreSQL bootstrap must remove its plaintext password and restore the restricted secrets ACL."
    }
}

$dataCreatePosition = $installScriptContent.IndexOf('New-Item -ItemType Directory -Path $postgresData -Force')
$dataRestrictedPosition = $installScriptContent.IndexOf('Set-ClinicRestrictedAcl -Path $postgresData -Directory')
$dataBootstrapAclPosition = $installScriptContent.IndexOf('Set-ClinicPostgresDataBootstrapAcl -Path $postgresData')
if ($dataCreatePosition -lt 0 -or $dataRestrictedPosition -le $dataCreatePosition -or $dataBootstrapAclPosition -le $dataRestrictedPosition -or $initdbPasswordPosition -le $dataBootstrapAclPosition) {
    throw "PostgreSQL data-directory bootstrap ACL must grant the installing account access after the restricted ACL and before initdb."
}

$initdbAclRestorePosition = $installScriptContent.IndexOf('Set-ClinicRestrictedAcl -Path $postgresData -Directory', $initdbPasswordPosition)
if ($initdbAclRestorePosition -le $initdbPasswordPosition) {
    throw "PostgreSQL data-directory ACL must be restored immediately after initdb, including on failure."
}

$postgresConfigQueryContracts = @(
    "function Get-ClinicPostgresConfigValue",
    'New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\LOCAL SERVICE" -LogonType ServiceAccount -RunLevel Limited',
    'Get-ClinicPostgresConfigValue -Executable $postgresExecutable -DataDirectory $postgresData -Setting "listen_addresses"',
    'Get-ClinicPostgresConfigValue -Executable $postgresExecutable -DataDirectory $postgresData -Setting "port"',
    '[Text.Encoding]::Unicode.GetBytes($command)',
    'postgres-config-" + $diagnosticId + ".out"',
    'postgres-config-" + $diagnosticId + ".err"',
    'postgres-config-" + $diagnosticId + ".exit"',
    "1> ''{3}'' 2> ''{4}''",
    '[string]$exitCode); [IO.File]::Move(',
    'exit $exitCode',
    'Test-Path -LiteralPath $exitFile -PathType Leaf',
    'foreach ($temporaryFile in @($outputFile, $errorFile, $exitFile, $temporaryExitFile))'
)
foreach ($contract in $postgresConfigQueryContracts) {
    if (-not $installScriptContent.Contains($contract)) {
        throw "PostgreSQL configuration inspection is missing source contract: $contract"
    }
}
$postgresNetworkConfigContracts = @(
    "function Set-ClinicPostgresNetworkConfig",
    "listen_addresses = '127.0.0.1'",
    'port = $Port',
    "password_encryption = 'scram-sha-256'",
    '$backupPath = $Path + ".pre-saadat-network-"',
    'Set-ClinicPostgresNetworkConfig -Path $postgresConfig -Port $postgresPort'
)
foreach ($contract in $postgresNetworkConfigContracts) {
    if (-not $installScriptContent.Contains($contract)) {
        throw "PostgreSQL loopback-only network settings must be enforced idempotently for both fresh and recovered data directories."
    }
}
$postgresNetworkConfigCallPosition = $installScriptContent.IndexOf('Set-ClinicPostgresNetworkConfig -Path $postgresConfig')
$postgresListenValidationPosition = $installScriptContent.IndexOf('$effectiveListenAddresses = Get-ClinicPostgresConfigValue')
if ($postgresNetworkConfigCallPosition -le $existingHostDataBranchPosition -or $postgresListenValidationPosition -le $postgresNetworkConfigCallPosition) {
    throw "PostgreSQL loopback-only settings must be applied after fresh/existing data branching and before effective configuration validation."
}

$postgresConfigFunctionStart = $installScriptContent.IndexOf('function Get-ClinicPostgresConfigValue {')
$postgresConfigFunctionEnd = $installScriptContent.IndexOf('function Set-ClinicAdminSecretAcl {', $postgresConfigFunctionStart)
if ($postgresConfigFunctionStart -lt 0 -or $postgresConfigFunctionEnd -le $postgresConfigFunctionStart) {
    throw "PostgreSQL configuration inspection function boundaries could not be identified."
}
$postgresConfigFunctionContent = $installScriptContent.Substring($postgresConfigFunctionStart, $postgresConfigFunctionEnd - $postgresConfigFunctionStart)
if ($postgresConfigFunctionContent.Contains('2>&1') -or $postgresConfigFunctionContent.Contains('(& $postgresExecutable -D $postgresData -C')) {
    throw "PostgreSQL configuration inspection must not merge native streams or execute postgres.exe -C from the elevated installer."
}

$postgresInitDbContracts = @(
    "function Invoke-ClinicPostgresInitDb",
    'New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\LOCAL SERVICE" -LogonType ServiceAccount -RunLevel Limited',
    'Register-ScheduledTask -TaskName $taskName',
    'Start-ScheduledTask -TaskName $taskName',
    'Unregister-ScheduledTask -TaskName $taskName -Confirm:$false',
    'Invoke-ClinicPostgresInitDb -Executable (Join-Path $postgresBin "initdb.exe")'
)
foreach ($contract in $postgresInitDbContracts) {
    if (-not $installScriptContent.Contains($contract)) {
        throw "PostgreSQL initdb must execute as the unprivileged LocalService account with bounded task cleanup."
    }
}

$postgresRuntimeAclContracts = @(
    "function Set-ClinicPostgresRuntimeReadAcl",
    "'*S-1-5-32-545:(OI)(CI)(RX)'",
    'Set-ClinicPostgresRuntimeReadAcl -Path (Split-Path -Parent $postgresBin)'
)
foreach ($contract in $postgresRuntimeAclContracts) {
    if (-not $installScriptContent.Contains($contract)) {
        throw "PostgreSQL restricted-token runtime access is missing its ACL contract: $contract"
    }
}
$postgresBinPosition = $installScriptContent.IndexOf('$postgresBin = $pgCtl.Directory.FullName')
$postgresAclPosition = $installScriptContent.IndexOf('Set-ClinicPostgresRuntimeReadAcl -Path (Split-Path -Parent $postgresBin)')
$initdbPosition = $installScriptContent.IndexOf('Invoke-ClinicPostgresInitDb -Executable (Join-Path $postgresBin "initdb.exe")')
if ($postgresBinPosition -lt 0 -or $postgresAclPosition -le $postgresBinPosition -or $initdbPosition -le $postgresAclPosition) {
    throw "PostgreSQL restricted-token runtime ACL must be applied after binary discovery and before initdb."
}

if ($nsisContent.Contains('\${')) { throw "NSIS macro references contain an invalid escaped prefix." }
$desktopPackage = Get-Content -LiteralPath $desktopPackagePath -Raw | ConvertFrom-Json
if ($desktopPackage.build.files -notcontains "request-origin.cjs") {
    throw "Electron packaging must include the request-origin security helper."
}
$installerResources = $desktopPackage.build.extraResources | Where-Object { $_.to -eq "installer" }
if (-not $installerResources -or $installerResources.filter -notcontains "Invoke-ClinicRuntimeInstaller.ps1") {
    throw "Electron packaging must include the background runtime installer runner."
}

foreach ($path in $scriptPaths) {
    $tokens = $null
    $parseErrors = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$parseErrors)
    if ($parseErrors.Count -gt 0) {
        $messages = ($parseErrors | ForEach-Object { $_.Message }) -join "; "
        throw "PowerShell syntax validation failed for '$path': $messages"
    }
}

Import-Module $modulePath -Force

$previousProgramW6432 = [Environment]::GetEnvironmentVariable("ProgramW6432", "Process")
$previousProgramFiles = [Environment]::GetEnvironmentVariable("ProgramFiles", "Process")
try {
    [Environment]::SetEnvironmentVariable("ProgramW6432", "C:\Program Files", "Process")
    [Environment]::SetEnvironmentVariable("ProgramFiles", "C:\Program Files (x86)", "Process")
    if ((Get-ClinicProgramFilesRoot) -ne "C:\Program Files") {
        throw "Runtime install root did not prefer native 64-bit Program Files over the WOW64 ProgramFiles value."
    }
} finally {
    [Environment]::SetEnvironmentVariable("ProgramW6432", $previousProgramW6432, "Process")
    [Environment]::SetEnvironmentVariable("ProgramFiles", $previousProgramFiles, "Process")
}

$allocatedApiPort = Get-ClinicAvailableLoopbackPort
$allocatedDatabasePort = Get-ClinicAvailableLoopbackPort
while ($allocatedDatabasePort -eq $allocatedApiPort) {
    $allocatedDatabasePort = Get-ClinicAvailableLoopbackPort
}
if ($allocatedApiPort -lt 1 -or $allocatedApiPort -gt 65535 -or
    $allocatedDatabasePort -lt 1 -or $allocatedDatabasePort -gt 65535 -or
    $allocatedApiPort -eq $allocatedDatabasePort -or
    -not (Test-ClinicLoopbackPortAvailable -Port $allocatedApiPort) -or
    -not (Test-ClinicLoopbackPortAvailable -Port $allocatedDatabasePort)) {
    throw "Dynamic loopback port allocation did not return two distinct bindable ports."
}

Assert-ClinicWindowsHost -SkipAdministratorCheck

$validOrigin = ConvertTo-ClinicApiOrigin -Value "https://clinic.example:8443/"
if ($validOrigin -ne "https://clinic.example:8443") {
    throw "HTTPS origin normalization returned an unexpected value."
}

$invalidOrigins = @(
    "http://clinic.example",
    "https://clinic.example/api",
    "https://clinic.example?",
    "https://clinic.example#",
    "https://clinic.example/path/..",
    "https://clinic.example\\path",
    "https://user:password@clinic.example",
    "https://clinic.example?token=secret",
    "https://clinic.example#fragment"
)
foreach ($origin in $invalidOrigins) {
    $rejected = $false
    try { [void](ConvertTo-ClinicApiOrigin -Value $origin) } catch { $rejected = $true }
    if (-not $rejected) { throw "Unsafe Client API origin was accepted: $origin" }
}


$configFixtureRoot = Join-Path ([IO.Path]::GetTempPath()) ("saadat-installer-config-test-" + [guid]::NewGuid().ToString("N"))
$null = New-Item -ItemType Directory -Path $configFixtureRoot -Force
try {
    $configFixturePath = Join-Path $configFixtureRoot "client.json"
    $expectedClinicName = [string]::Concat([char]0x06A9, [char]0x0644, [char]0x06CC, [char]0x0646, [char]0x06CC, [char]0x06A9, [char]0x0020, [char]0x062F, [char]0x06A9, [char]0x062A, [char]0x0631, [char]0x0020, [char]0x0633, [char]0x0639, [char]0x0627, [char]0x062F, [char]0x062A)
    $expectedDoctorName = [string]::Concat([char]0x062F, [char]0x06A9, [char]0x062A, [char]0x0631, [char]0x0020, [char]0x0633, [char]0x0639, [char]0x0627, [char]0x062F, [char]0x062A)
    $configFixture = [ordered]@{
        mode = "host"
        clinicName = $expectedClinicName
        responsibleDoctorName = $expectedDoctorName
    }
    [IO.File]::WriteAllText($configFixturePath, ($configFixture | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    $loadedConfig = Read-ClinicRuntimeConfig -Path $configFixturePath
    if ($loadedConfig.clinicName -cne $expectedClinicName -or $loadedConfig.responsibleDoctorName -cne $expectedDoctorName) {
        throw "UTF-8 clinic profile values were not preserved when reading client.json."
    }} finally {
    Remove-Item -LiteralPath $configFixtureRoot -Recurse -Force -ErrorAction SilentlyContinue
}

$tempRoot = Join-Path ([IO.Path]::GetTempPath()) ("saadat-installer-path-test-" + [guid]::NewGuid().ToString("N"))
$installPath = Join-Path $tempRoot "application"
$dataPath = Join-Path $tempRoot "persistent-data"
Assert-ClinicInstallPaths -InstallRoot $installPath -DataRoot $dataPath

$nestedRejected = $false
try {
    Assert-ClinicInstallPaths -InstallRoot $installPath -DataRoot (Join-Path $installPath "data")
} catch {
    $nestedRejected = $true
}
if (-not $nestedRejected) { throw "Nested application/data directories were accepted." }

$secretA = New-ClinicRandomSecret -ByteCount 48
$secretB = New-ClinicRandomSecret -ByteCount 48
if ($secretA.Length -lt 60 -or $secretA -eq $secretB) {
    throw "Cryptographic runtime secret generation did not produce distinct high-entropy values."
}

if ($env:OS -eq "Windows_NT") {
    $plaintext = [Text.Encoding]::UTF8.GetBytes("installer-dpapi-roundtrip")
    $protected = Protect-ClinicMachineSecret -Plaintext $plaintext
    $unprotected = Unprotect-ClinicMachineSecret -Ciphertext $protected
    if ([Text.Encoding]::UTF8.GetString($unprotected) -ne "installer-dpapi-roundtrip") {
        throw "DPAPI LocalMachine protect/unprotect round-trip failed."
    }
    [Array]::Clear($plaintext, 0, $plaintext.Length)
    [Array]::Clear($unprotected, 0, $unprotected.Length)
}


$tempServiceRoot = Join-Path ([IO.Path]::GetTempPath()) ("saadat-winsw-test-" + [guid]::NewGuid().ToString("N"))
$null = New-Item -ItemType Directory -Path $tempServiceRoot -Force
try {
    $serviceXmlPath = Join-Path $tempServiceRoot "SaadatClinicApi.xml"
    New-ClinicWinSwConfig -Path $serviceXmlPath -ServiceId "SaadatClinicApi" -ServiceName "Saadat Clinic API & Runtime" -Executable "C:\Clinic\python.exe" -Arguments "-m dr_saadat.config.windows_service" -WorkingDirectory "C:\Clinic\backend" -LogPath "C:\ProgramData\SaadatClinic\logs" -EnvironmentXml '<env name="DR_SAADAT_SECRETS_FILE" value="C:\ProgramData\SaadatClinic\secrets\api.dpapi" />'
    [xml]$serviceXml = Get-Content -LiteralPath $serviceXmlPath -Raw
    if ($serviceXml.service.id -ne "SaadatClinicApi" -or $serviceXml.service.name -ne "Saadat Clinic API & Runtime" -or $serviceXml.service.executable -ne "C:\Clinic\python.exe") {
        throw "WinSW service XML did not preserve and safely encode its configuration values."
    }
    if ($serviceXml.service.serviceaccount.user -ne "LocalService") {
        throw "WinSW API service must run as LocalService."
    }

    $postgresXmlPath = Join-Path $tempServiceRoot "SaadatClinicPostgreSQL.xml"
    New-ClinicWinSwConfig -Path $postgresXmlPath -ServiceId "SaadatClinicPostgreSQL" -ServiceName "Saadat Clinic PostgreSQL" -Executable "C:\Clinic\postgres.exe" -WorkingDirectory "C:\Clinic" -LogPath "C:\Clinic\logs" -StartArguments '-D "C:\Clinic Data\postgresql"' -StopExecutable "C:\Clinic\pg_ctl.exe" -StopArguments '-D "C:\Clinic Data\postgresql" -m fast stop'
    [xml]$postgresXml = Get-Content -LiteralPath $postgresXmlPath -Raw
    if ($postgresXml.service.startarguments -notlike '*Clinic Data*' -or $postgresXml.service.stopexecutable -ne "C:\Clinic\pg_ctl.exe") {
        throw "WinSW PostgreSQL graceful start/stop XML is invalid."
    }
} finally {
    Remove-Item -LiteralPath $tempServiceRoot -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host "PASS: installer PowerShell syntax, HTTPS Client origin validation, path separation, random secrets, DPAPI round-trip, and WinSW XML generation."

# Regression: initdb can finish normally while Task Scheduler metadata remains
# stale. Both bootstrap and configuration probes must wait for an atomic native
# exit marker, never rely on LastRunTime or cached task state.
$installerTokens = $null
$installerErrors = $null
$installerAst = [System.Management.Automation.Language.Parser]::ParseFile(
    (Join-Path $installerRoot "Install-ClinicRuntime.ps1"),
    [ref]$installerTokens, [ref]$installerErrors
)
if ($installerErrors.Count -gt 0) { throw "Installer syntax is invalid." }
foreach ($functionName in @("Invoke-ClinicPostgresInitDb", "Get-ClinicPostgresConfigValue")) {
    $functionAst = $installerAst.Find({
        param($node)
        $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
            $node.Name -eq $functionName
    }, $true)
    if (-not $functionAst) { throw "Missing $functionName." }
    $source = $functionAst.Extent.Text
    foreach ($required in @(
        '[IO.File]::Move(', '[IO.File]::WriteAllText(', '$LASTEXITCODE',
        '[int]::TryParse(', '[Diagnostics.Stopwatch]::StartNew()',
        'Stop-ScheduledTask', 'Unregister-ScheduledTask'
    )) {
        if (-not $source.Contains($required)) {
            throw "$functionName lacks native completion contract: $required"
        }
    }
    if ($source.Contains('Get-ScheduledTaskInfo') -or $source.Contains('$taskState.State')) {
        throw "$functionName must not depend on scheduler metadata for success."
    }
    if ($source.IndexOf('[IO.File]::WriteAllText(') -ge $source.IndexOf('[IO.File]::Move(')) {
        throw "$functionName must publish the result atomically after writing the native exit code."
    }
}
$initAst = $installerAst.Find({
    param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
        $node.Name -eq "Invoke-ClinicPostgresInitDb"
}, $true)
if (-not $initAst.Extent.Text.Contains('Join-Path (Split-Path -Parent $DataDirectory)') -or
    -not $initAst.Extent.Text.Contains('Set-ClinicRestrictedAcl -Path $resultRoot -Directory') -or
    -not $initAst.Extent.Text.Contains('"global\pg_control"')) {
    throw "initdb markers must be protected, outside PGDATA, and validated against cluster files."
}
Write-Host "PASS: PostgreSQL bootstrap and configuration probes use atomic native exit markers."
