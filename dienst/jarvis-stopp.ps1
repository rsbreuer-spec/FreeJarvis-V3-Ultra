# Ends Jarvis and Bonsai that run from the configured paths. Nothing else is touched:
#   Jarvis: the process started with dienst\jarvis_dienst.py of THIS folder, plus its child processes.
#   Bonsai: llama-server.exe at exactly the configured program path (also if the KI-Schalter plugin started it).
#
# Usage:  powershell -ExecutionPolicy Bypass -File dienst\jarvis-stopp.ps1 [-NurAnzeigen]
param(
    [switch]$NurAnzeigen,              # only list what would be ended
    [string]$Konfig = ""
)

$dienst = $PSScriptRoot
if (-not $Konfig) { $Konfig = Join-Path $dienst "jarvis-config.ps1" }
. $Konfig

$alle = @(Get-CimInstance Win32_Process)
$starter = Join-Path $dienst "jarvis_dienst.py"

$jarvis = @($alle | Where-Object {
    $_.Name -like "python*" -and $_.CommandLine -and
    $_.CommandLine.IndexOf($starter, [StringComparison]::OrdinalIgnoreCase) -ge 0
})
# add all child processes (the creation date check protects against reused process ids)
for ($i = 0; $i -lt $jarvis.Count; $i++) {
    $eltern = $jarvis[$i]
    $jarvis += @($alle | Where-Object {
        $_.ParentProcessId -eq $eltern.ProcessId -and $_.CreationDate -ge $eltern.CreationDate
    })
}
$bonsai = @($alle | Where-Object {
    $_.Name -eq "llama-server.exe" -and $_.ExecutablePath -eq $JarvisKonfig.BonsaiProgramm
})

foreach ($gruppe in @(@{ Name = "Jarvis"; Liste = $jarvis }, @{ Name = "Bonsai"; Liste = $bonsai })) {
    if ($gruppe.Liste.Count -eq 0) {
        Write-Host "$($gruppe.Name): kein passender Prozess gefunden."
        continue
    }
    foreach ($p in $gruppe.Liste) {
        if ($NurAnzeigen) {
            Write-Host "$($gruppe.Name): wuerde PID $($p.ProcessId) beenden."
        } else {
            Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
            Write-Host "$($gruppe.Name): PID $($p.ProcessId) beendet."
        }
    }
}

# a Jarvis started in another way (preview tool, start.bat) stays; say so
$eigene = @($jarvis | ForEach-Object { $_.ProcessId })
$fremd = @(Get-NetTCPConnection -LocalPort ([int]$JarvisKonfig.JarvisPort) -State Listen -ErrorAction SilentlyContinue |
    Where-Object { $eigene -notcontains $_.OwningProcess })
foreach ($f in $fremd) {
    Write-Host "Hinweis: PID $($f.OwningProcess) auf Port $($JarvisKonfig.JarvisPort) wurde nicht mit jarvis-start.ps1 gestartet und bleibt laufen."
}
