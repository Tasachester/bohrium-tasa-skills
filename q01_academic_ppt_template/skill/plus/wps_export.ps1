param(
    [Parameter(Mandatory=$true)][string]$Deck,
    [Parameter(Mandatory=$true)][string]$Pdf
)
$ErrorActionPreference = "Stop"
function Get-Sha256Hex([string]$Path) {
    $sha = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead($Path)
    try {
        return ([BitConverter]::ToString($sha.ComputeHash($stream))).Replace("-", "").ToLowerInvariant()
    } finally {
        $stream.Dispose()
        $sha.Dispose()
    }
}
$Deck = (Resolve-Path -LiteralPath $Deck).Path
if ([IO.Path]::GetExtension($Deck) -ne ".pptx") { throw "Expected a local PPTX" }
$Pdf = [IO.Path]::GetFullPath($Pdf)
if (Test-Path -LiteralPath $Pdf) { throw "Use a fresh PDF path" }
$before = Get-Sha256Hex $Deck
$engine = "WPS"
try {
    $app = New-Object -ComObject kwpp.Application
} catch {
    $engine = "PowerPoint"
    $app = New-Object -ComObject PowerPoint.Application
}
try {
    $doc = $app.Presentations.Open($Deck, -1, 0, 0)
    try {
        $doc.SaveAs($Pdf, 32)
        $pages = $doc.Slides.Count
        $version = $app.Version
    } finally {
        $doc.Close()
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($doc)
    }
} finally {
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app)
}
$after = Get-Sha256Hex $Deck
if ($before -ne $after) { throw "WPS changed the source deck" }
if (-not (Test-Path -LiteralPath $Pdf)) { throw "WPS produced no PDF" }
$proof = [ordered]@{
    source = $before
    pdf = Get-Sha256Hex $Pdf
    pages = $pages
    engine = $engine
    version = $version
}
Write-Output ($proof | ConvertTo-Json -Compress)
