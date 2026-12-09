# Administrator-only interactive retrieval; never expose tokens to installer logs.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet("Activation", "InitialSetup")][string]$Purpose
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run this tool in an elevated administrator session."
}
if ([Console]::IsOutputRedirected -or [Console]::IsInputRedirected) {
    throw "This tool requires an interactive administrator console."
}
Import-Module (Join-Path $PSScriptRoot "ClinicRuntime.Common.psm1") -Force
$secretFile = Join-Path $env:ProgramData "SaadatClinic\secrets\api-service.dpapi"
$configuration = Join-Path $env:ProgramData "SaadatClinic\config\client.json"
$config = Read-ClinicRuntimeConfig -Path $configuration
if ($config.mode -ne "host") { throw "Setup authorization is available only on a Host." }
$plain = Unprotect-ClinicMachineSecret -Ciphertext ([IO.File]::ReadAllBytes($secretFile))
try {
    $value = [Text.Encoding]::UTF8.GetString($plain) | ConvertFrom-Json
    $name = if ($Purpose -eq "Activation") { "DR_LICENSE_ACTIVATION_TOKEN" } else { "DR_INITIAL_SETUP_TOKEN" }
    $property = $value.PSObject.Properties[$name]
    if ($null -eq $property -or $property.Value -isnot [string]) {
        throw "The requested protected authorization is unavailable."
    }
    $token = $property.Value
    $decoded = [Convert]::FromBase64String($token)
    try {
        if ($decoded.Length -ne 32 -or [Convert]::ToBase64String($decoded) -cne $token) {
            throw "Invalid protected authorization."
        }
        # A masked dialog is preferable to a clipboard, console or transcript.
        Add-Type -AssemblyName System.Windows.Forms
        Add-Type -AssemblyName System.Drawing
        $form = New-Object Windows.Forms.Form
        $form.Text = "Saadat Clinic - $Purpose"
        $form.Size = [Drawing.Size]::new(570, 190)
        $form.StartPosition = "CenterScreen"
        $form.TopMost = $true
        $label = New-Object Windows.Forms.Label
        $label.Text = "Enter this authorization only in the trusted local clinic application."
        $label.SetBounds(14, 15, 530, 36)
        $box = New-Object Windows.Forms.TextBox
        $box.SetBounds(14, 58, 530, 25)
        $box.ReadOnly = $true
        $box.UseSystemPasswordChar = $true
        $box.ShortcutsEnabled = $false
        $box.Text = $token
        $toggle = New-Object Windows.Forms.CheckBox
        $toggle.Text = "Show authorization"
        $toggle.SetBounds(14, 92, 250, 24)
        $toggle.Add_CheckedChanged({ $box.UseSystemPasswordChar = -not $toggle.Checked })
        $close = New-Object Windows.Forms.Button
        $close.Text = "Close"
        $close.SetBounds(448, 92, 95, 28)
        $close.Add_Click({ $form.Close() })
        $form.Controls.AddRange(@($label, $box, $toggle, $close))
        try { $null = $form.ShowDialog() }
        finally { $box.Clear(); $form.Dispose() }
    } finally { [Array]::Clear($decoded, 0, $decoded.Length) }
} finally {
    [Array]::Clear($plain, 0, $plain.Length)
    $value = $null
    $token = $null
}
