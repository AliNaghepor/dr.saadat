[CmdletBinding()]
param(
    [string]$LogoPath = "",
    [string]$OutputDirectory = ""
)

$ErrorActionPreference = "Stop"

# Resolve defaults in the script body: automatic variables such as
# $PSScriptRoot are not reliable while parameter default expressions bind.
if ([string]::IsNullOrWhiteSpace($LogoPath)) {
    $LogoPath = Join-Path -Path $PSScriptRoot -ChildPath "..\assets\branding\saadat-logo.png"
}
if ([string]::IsNullOrWhiteSpace($OutputDirectory)) {
    $OutputDirectory = Join-Path -Path $PSScriptRoot -ChildPath "..\assets\branding\generated"
}
Add-Type -AssemblyName System.Drawing

$logoFullPath = [System.IO.Path]::GetFullPath($LogoPath)
$outputFullPath = [System.IO.Path]::GetFullPath($OutputDirectory)

if (-not (Test-Path -LiteralPath $logoFullPath -PathType Leaf)) {
    throw "Branding source logo was not found: $logoFullPath"
}

New-Item -ItemType Directory -Force -Path $outputFullPath | Out-Null
$sourceLogo = [System.Drawing.Image]::FromFile($logoFullPath)

function New-RoundedRectanglePath {
    param([float]$X, [float]$Y, [float]$Width, [float]$Height, [float]$Radius)
    $path = [System.Drawing.Drawing2D.GraphicsPath]::new()
    $diameter = $Radius * 2
    $path.AddArc($X, $Y, $diameter, $diameter, 180, 90)
    $path.AddArc(($X + $Width - $diameter), $Y, $diameter, $diameter, 270, 90)
    $path.AddArc(($X + $Width - $diameter), ($Y + $Height - $diameter), $diameter, $diameter, 0, 90)
    $path.AddArc($X, ($Y + $Height - $diameter), $diameter, $diameter, 90, 90)
    $path.CloseFigure()
    return $path
}

function Draw-ContainedLogo {
    param(
        [System.Drawing.Graphics]$Graphics,
        [System.Drawing.Image]$Logo,
        [float]$X,
        [float]$Y,
        [float]$Width,
        [float]$Height
    )
    $scale = [Math]::Min(($Width / $Logo.Width), ($Height / $Logo.Height))
    $drawWidth = $Logo.Width * $scale
    $drawHeight = $Logo.Height * $scale
    $drawX = $X + (($Width - $drawWidth) / 2)
    $drawY = $Y + (($Height - $drawHeight) / 2)
    $Graphics.DrawImage($Logo, [System.Drawing.RectangleF]::new($drawX, $drawY, $drawWidth, $drawHeight))
}

function New-BrandBitmap {
    param(
        [int]$Width,
        [int]$Height,
        [System.Drawing.Image]$Logo,
        [ValidateSet("Icon", "Header", "Sidebar")][string]$Kind
    )

    $pixelFormat = if ($Kind -eq "Icon") { [System.Drawing.Imaging.PixelFormat]::Format32bppArgb } else { [System.Drawing.Imaging.PixelFormat]::Format24bppRgb }
    $bitmap = [System.Drawing.Bitmap]::new($Width, $Height, $pixelFormat)
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $graphics.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality

    $navy = [System.Drawing.Color]::FromArgb(255, 10, 29, 48)
    $blue = [System.Drawing.Color]::FromArgb(255, 22, 65, 91)
    $teal = [System.Drawing.Color]::FromArgb(255, 35, 183, 166)
    $brush = [System.Drawing.Drawing2D.LinearGradientBrush]::new(
        [System.Drawing.Rectangle]::new(0, 0, $Width, $Height),
        $navy,
        $blue,
        35
    )
    $graphics.FillRectangle($brush, 0, 0, $Width, $Height)
    $brush.Dispose()

    if ($Kind -eq "Icon") {
        $outer = New-RoundedRectanglePath 5 5 ($Width - 10) ($Height - 10) ([Math]::Max(12, $Width * 0.16))
        $graphics.SetClip($outer)
        $graphics.Clear($navy)
        $fill = [System.Drawing.Drawing2D.LinearGradientBrush]::new(
            [System.Drawing.Rectangle]::new(0, 0, $Width, $Height), $navy, $blue, 45
        )
        $graphics.FillRectangle($fill, 0, 0, $Width, $Height)
        $fill.Dispose()
        $panelWidth = $Width * 0.84
        $panelHeight = $Height * 0.62
        $panelX = ($Width - $panelWidth) / 2
        $panelY = ($Height - $panelHeight) / 2
        $panel = New-RoundedRectanglePath $panelX $panelY $panelWidth $panelHeight ([Math]::Max(4, $Width * 0.055))
        $graphics.FillPath([System.Drawing.Brushes]::White, $panel)
        Draw-ContainedLogo $graphics $Logo ($panelX + 7) ($panelY + 7) ($panelWidth - 14) ($panelHeight - 14)
        $accent = [System.Drawing.SolidBrush]::new($teal)
        $graphics.FillRectangle($accent, ($Width * 0.34), ($Height * 0.83), ($Width * 0.32), ([Math]::Max(2, $Height * 0.025)))
        $accent.Dispose()
        $outer.Dispose()
        $panel.Dispose()
    }
    elseif ($Kind -eq "Header") {
        $panelWidth = $Height * 1.65
        $panelHeight = $Height * 0.76
        $panelX = 8
        $panelY = ($Height - $panelHeight) / 2
        $panel = New-RoundedRectanglePath $panelX $panelY $panelWidth $panelHeight 6
        $graphics.FillPath([System.Drawing.Brushes]::White, $panel)
        Draw-ContainedLogo $graphics $Logo ($panelX + 5) ($panelY + 4) ($panelWidth - 10) ($panelHeight - 8)
        $accent = [System.Drawing.SolidBrush]::new($teal)
        $graphics.FillRectangle($accent, 0, ($Height - 3), $Width, 3)
        $accent.Dispose()
        $panel.Dispose()
    }
    else {
        $accent = [System.Drawing.SolidBrush]::new($teal)
        $graphics.FillRectangle($accent, 0, 0, 6, $Height)
        $accent.Dispose()
        $panelWidth = $Width - 28
        $panelHeight = $panelWidth / 1.5
        $panelX = ($Width - $panelWidth) / 2
        $panelY = 62
        $panel = New-RoundedRectanglePath $panelX $panelY $panelWidth $panelHeight 9
        $graphics.FillPath([System.Drawing.Brushes]::White, $panel)
        Draw-ContainedLogo $graphics $Logo ($panelX + 8) ($panelY + 8) ($panelWidth - 16) ($panelHeight - 16)
        $panel.Dispose()
        $line = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(70, 255, 255, 255))
        $graphics.FillRectangle($line, 25, ($Height - 34), ($Width - 50), 1)
        $line.Dispose()
    }

    $graphics.Dispose()
    return $bitmap
}

function Convert-BitmapToPngBytes {
    param([System.Drawing.Bitmap]$Bitmap)
    $stream = [System.IO.MemoryStream]::new()
    $Bitmap.Save($stream, [System.Drawing.Imaging.ImageFormat]::Png)
    $bytes = $stream.ToArray()
    $stream.Dispose()
    return ,$bytes
}

function Write-MultiSizeIco {
    param([System.Drawing.Image]$Logo, [string]$Path)
    $sizes = @(16, 24, 32, 48, 64, 128, 256)
    $pngImages = @()
    foreach ($size in $sizes) {
        $bitmap = New-BrandBitmap -Width $size -Height $size -Logo $Logo -Kind Icon
        try { $pngImages += ,(Convert-BitmapToPngBytes $bitmap) }
        finally { $bitmap.Dispose() }
    }

    $stream = [System.IO.File]::Open($Path, [System.IO.FileMode]::Create, [System.IO.FileAccess]::Write)
    $writer = [System.IO.BinaryWriter]::new($stream)
    try {
        $writer.Write([UInt16]0)
        $writer.Write([UInt16]1)
        $writer.Write([UInt16]$sizes.Count)
        $offset = 6 + (16 * $sizes.Count)
        for ($i = 0; $i -lt $sizes.Count; $i++) {
            $dimension = if ($sizes[$i] -eq 256) { [byte]0 } else { [byte]$sizes[$i] }
            $writer.Write($dimension)
            $writer.Write($dimension)
            $writer.Write([byte]0)
            $writer.Write([byte]0)
            $writer.Write([UInt16]1)
            $writer.Write([UInt16]32)
            $writer.Write([UInt32]$pngImages[$i].Length)
            $writer.Write([UInt32]$offset)
            $offset += $pngImages[$i].Length
        }
        foreach ($png in $pngImages) { $writer.Write([byte[]]$png) }
    }
    finally {
        $writer.Dispose()
        $stream.Dispose()
    }
}

try {
    if ($sourceLogo.Width -lt 64 -or $sourceLogo.Height -lt 64) {
        throw "The source logo is too small for Windows installer branding."
    }

    $iconPath = Join-Path $outputFullPath "saadat.ico"
    $headerPath = Join-Path $outputFullPath "installer-header.bmp"
    $sidebarPath = Join-Path $outputFullPath "installer-sidebar.bmp"

    Write-MultiSizeIco -Logo $sourceLogo -Path $iconPath

    $header = New-BrandBitmap -Width 150 -Height 57 -Logo $sourceLogo -Kind Header
    try { $header.Save($headerPath, [System.Drawing.Imaging.ImageFormat]::Bmp) }
    finally { $header.Dispose() }

    $sidebar = New-BrandBitmap -Width 164 -Height 314 -Logo $sourceLogo -Kind Sidebar
    try { $sidebar.Save($sidebarPath, [System.Drawing.Imaging.ImageFormat]::Bmp) }
    finally { $sidebar.Dispose() }

    Write-Output "Branding assets generated successfully:"
    Get-Item $iconPath, $headerPath, $sidebarPath | Select-Object Name, Length, FullName
}
finally {
    $sourceLogo.Dispose()
}
