$ErrorActionPreference='Stop'
Invoke-WebRequest https://github.com/skicarver522/VI-Emotes/releases/download/v1.2/VI-Emotes-v1.2.zip -OutFile base.zip
if ((Get-FileHash base.zip).Hash -ne 'F136B309967CB37B3B211F53B458A9F1582F092223CFFB7D103CCE17457E4661') {throw 'VI Emotes checksum'}
Expand-Archive base.zip unpacked
New-Item payload/plugins -ItemType Directory -Force
Copy-Item unpacked/scripts payload -Recurse
Copy-Item unpacked/plugins/vi-emotes-pose.asi payload/plugins
Expand-Archive SenchEmotes-3D.zip payload -Force
$r=Invoke-RestMethod https://api.github.com/repos/letilav0/VISE/releases/latest -Headers @{Authorization="Bearer $env:GH_TOKEN"}
$a=$r.assets | Where-Object name -like 'VISE-Runner-Bundle-*-windows-x64.zip' | Select-Object -First 1
if (!$a.digest -or [version]($r.tag_name.TrimStart('v').Split('-')[0]) -lt [version]'0.6.2') {throw "VISE incompatible $($r.tag_name)"}
Invoke-WebRequest $a.browser_download_url -OutFile vise.zip
if (('sha256:'+(Get-FileHash vise.zip).Hash) -ne $a.digest) {throw 'VISE checksum'}
Expand-Archive vise.zip bundle
$cmd=Get-ChildItem bundle -Recurse -Filter Install-VISE.cmd | Select-Object -First 1
Copy-Item $cmd.Directory.FullName vise -Recurse
$iscc='C:\Program Files (x86)\Inno Setup 6\ISCC.exe'
if (!(Test-Path $iscc)) {choco install innosetup -y --no-progress}
& $iscc setup.iss
if ($LASTEXITCODE -ne 0) {throw 'Inno Setup'}
Copy-Item Output/SenchEmotes-Setup.exe .
Get-FileHash SenchEmotes-Setup.exe,SenchEmotes-3D.zip | ForEach-Object {"$($_.Hash)  $(Split-Path $_.Path -Leaf)"} | Set-Content SHA256SUMS.txt