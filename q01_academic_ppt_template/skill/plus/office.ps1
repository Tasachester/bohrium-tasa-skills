param([Parameter(Mandatory=$true)][string]$Folder,[Parameter(Mandatory=$true)][string]$Deck,[string]$Starter)
$ErrorActionPreference="Stop"
$Folder=(Resolve-Path -LiteralPath $Folder).Path
$request=Get-Content -LiteralPath (Join-Path $Folder "request.json") -Encoding utf8 -Raw | ConvertFrom-Json
$reply=[ordered]@{}
try {
 $paths=[ordered]@{after=$Deck}
 if($request.before){if(!$Starter){throw 'Provide the actual original deck for a revision'};$paths.before=$Starter}
 foreach($k in $paths.Keys){
  $file=(Resolve-Path -LiteralPath $paths[$k]).Path
  if(![IO.Path]::IsPathFullyQualified($file) -or $file.StartsWith('\\') -or [IO.Path]::GetExtension($file) -ne '.pptx'){throw 'Expected local PPTX'}
  $hash=(Get-FileHash -LiteralPath $file).Hash
  if($file -ne $request.$k.path -or $hash -ne $request.$k.sha256){throw 'Unexpected deck'}
  $pdf=Join-Path $Folder "$k.pdf"
  if(Test-Path -LiteralPath $pdf){throw 'Use a new export folder'}
  $wps=New-Object -ComObject kwpp.Application
  try {
   $p=$wps.Presentations.Open($file,-1,0,0)
   try {
    $p.SaveAs($pdf,32)
    $reply[$k]=[ordered]@{source=$hash;pdf=(Get-FileHash -LiteralPath $pdf).Hash;pages=$p.Slides.Count;engine='WPS';version=$wps.Version}
   }finally{$p.Close();[void][Runtime.InteropServices.Marshal]::ReleaseComObject($p)}
  }finally{[void][Runtime.InteropServices.Marshal]::ReleaseComObject($wps)}
 }
 [IO.File]::WriteAllText((Join-Path $Folder 'receipt.tmp'),($reply|ConvertTo-Json -Depth 5),[Text.UTF8Encoding]::new($false))
 [IO.File]::Move((Join-Path $Folder 'receipt.tmp'),(Join-Path $Folder 'receipt.json'))
}catch{[IO.File]::WriteAllText((Join-Path $Folder 'failed.txt'),$_.Exception.Message);throw}
