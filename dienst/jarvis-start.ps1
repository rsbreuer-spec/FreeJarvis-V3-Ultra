# Starts the local model server (Bonsai) and Jarvis hidden in the background, independent of any other program.
# Anything already listening on its port is left alone. Log: daten\jarvis-start.log
#
# One click:   double-click dienst\jarvis-start.vbs
# Usage:       powershell -ExecutionPolicy Bypass -File dienst\jarvis-start.ps1 [-Monitor 3] [-Browser]
# Autostart:   ... jarvis-start.ps1 -AutostartEinrichten [-Monitor 3]
#              ... jarvis-start.ps1 -AutostartEntfernen
param(
    [int]$Monitor = 0,                 # open the Jarvis monitor window on this screen, 0 = no window
    [switch]$Browser,                  # open the Jarvis page in the default browser
    [switch]$NurBonsai,                # start and wait for the model server only (used by bonsai-harness.ps1)
    [switch]$AutostartEinrichten,
    [switch]$AutostartEntfernen,
    [string]$Konfig = ""
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$dienst = $PSScriptRoot
$wurzel = Split-Path -Parent $dienst

# Autostart: exactly one shortcut in the user's Startup folder, nothing else
$verknuepfung = Join-Path ([Environment]::GetFolderPath("Startup")) "Jarvis-Autostart.lnk"
if ($AutostartEntfernen) {
    if (Test-Path -LiteralPath $verknuepfung) {
        Remove-Item -LiteralPath $verknuepfung
        Write-Host "Autostart entfernt: $verknuepfung"
    } else {
        Write-Host "Kein Autostart eingerichtet."
    }
    return
}
if ($AutostartEinrichten) {
    $shell = New-Object -ComObject WScript.Shell
    $v = $shell.CreateShortcut($verknuepfung)
    $v.TargetPath = Join-Path $env:SystemRoot "System32\wscript.exe"
    $v.Arguments = "`"$(Join-Path $dienst 'jarvis-start.vbs')`" -Monitor $Monitor"
    $v.WorkingDirectory = $wurzel
    $v.Description = "Startet Jarvis und Bonsai unsichtbar bei der Anmeldung"
    $v.Save()
    Write-Host "Autostart eingerichtet: $verknuepfung"
    Write-Host "Ziel: $($v.TargetPath) $($v.Arguments)"
    Write-Host "Entfernen: powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`" -AutostartEntfernen"
    return
}

if (-not $Konfig) { $Konfig = Join-Path $dienst "jarvis-config.ps1" }
. $Konfig

$daten = Join-Path $wurzel "daten"
if (-not (Test-Path -LiteralPath $daten)) { New-Item -ItemType Directory -Path $daten | Out-Null }
$protokoll = Join-Path $daten "jarvis-start.log"
if ((Test-Path -LiteralPath $protokoll) -and (Get-Item -LiteralPath $protokoll).Length -gt 1MB) {
    Remove-Item -LiteralPath $protokoll
}

function Write-Protokoll([string]$Text) {
    $zeile = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Text
    Add-Content -LiteralPath $protokoll -Value $zeile -Encoding UTF8
    Write-Host $zeile
}

function Test-Lauscht([int]$Port) {
    [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

function Test-Bereit([int]$Port) {
    try {
        $r = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/health" -UseBasicParsing -TimeoutSec 3
        return ($r.StatusCode -eq 200)
    } catch { return $false }
}

# a second double-click while the first start is still loading must not start anything twice
$sperre = New-Object System.Threading.Mutex($false, "Local\FreeJarvisStart")
try { $frei = $sperre.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $frei = $true }
if (-not $frei) { Write-Protokoll "Ein Start laeuft bereits, nichts zu tun."; return }

try {
    # 1) model server
    $bp = [int]$JarvisKonfig.BonsaiPort
    $prozess = $null
    if (Test-Lauscht $bp) {
        Write-Protokoll "Bonsai: Port $bp ist belegt, kein zweiter Start."
    } elseif (-not (Test-Path -LiteralPath $JarvisKonfig.BonsaiProgramm) -or -not (Test-Path -LiteralPath $JarvisKonfig.BonsaiModell)) {
        Write-Protokoll "Bonsai: Programm oder Modell nicht gefunden (siehe $Konfig). Jarvis startet ohne lokale KI."
    } else {
        $bild = ""
        if ($JarvisKonfig.BonsaiBildModul) {
            if (Test-Path -LiteralPath $JarvisKonfig.BonsaiBildModul) {
                $bild = '--mmproj "{0}" {1}' -f $JarvisKonfig.BonsaiBildModul, $JarvisKonfig.BonsaiBildArgumente
            } else {
                Write-Protokoll "Bonsai: Bild-Modul nicht gefunden (siehe $Konfig). Bonsai startet ohne Bilder."
            }
        }
        # the vision options come first: llama.cpp takes the last word, so BonsaiArgumente can overrule them
        $argumente = '-m "{0}" --alias {1} --host 127.0.0.1 --port {2} {5} {3} --log-file "{4}"' -f `
            $JarvisKonfig.BonsaiModell, $JarvisKonfig.BonsaiName, $bp, $JarvisKonfig.BonsaiArgumente,
            (Join-Path $daten "bonsai.log"), $bild
        $prozess = Start-Process -FilePath $JarvisKonfig.BonsaiProgramm -ArgumentList $argumente `
            -WorkingDirectory (Split-Path -Parent $JarvisKonfig.BonsaiProgramm) -WindowStyle Hidden -PassThru
        Write-Protokoll "Bonsai: gestartet (PID $($prozess.Id)), warte auf /health ..."
    }
    if ($prozess -or (Test-Lauscht $bp)) {
        $ende = (Get-Date).AddSeconds([int]$JarvisKonfig.BonsaiWarten)
        $bereit = Test-Bereit $bp
        while (-not $bereit -and (Get-Date) -lt $ende -and -not ($prozess -and $prozess.HasExited)) {
            Start-Sleep -Seconds 1
            $bereit = Test-Bereit $bp
        }
        if ($bereit) { Write-Protokoll "Bonsai: bereit." }
        else { Write-Protokoll "Bonsai: nicht bereit (siehe daten\bonsai.log). Jarvis startet trotzdem." }
    }
    if ($NurBonsai) { return }

    # 2) Jarvis
    $jp = [int]$JarvisKonfig.JarvisPort
    if (Test-Lauscht $jp) {
        Write-Protokoll "Jarvis: Port $jp ist belegt, kein zweiter Start."
    } else {
        $python = $JarvisKonfig.Python
        if (-not $python) {
            $python = Get-Command python.exe -All -ErrorAction SilentlyContinue |
                Where-Object { $_.Source -notlike "*\WindowsApps\*" } | Select-Object -First 1 -ExpandProperty Source
        }
        if (-not $python) { Write-Protokoll "Jarvis: Python nicht gefunden (Pfad in $Konfig eintragen)."; exit 1 }
        # the full script path in the command line is how jarvis-stopp.ps1 recognizes this installation
        Start-Process -FilePath $python -ArgumentList ('"{0}" --port {1}' -f (Join-Path $dienst "jarvis_dienst.py"), $jp) `
            -WorkingDirectory $wurzel -WindowStyle Hidden
        for ($i = 0; $i -lt 60 -and -not (Test-Lauscht $jp); $i++) { Start-Sleep -Milliseconds 500 }
        if (Test-Lauscht $jp) { Write-Protokoll "Jarvis: laeuft auf http://localhost:$jp" }
        else { Write-Protokoll "Jarvis: nicht gestartet (siehe daten\jarvis.log)."; exit 1 }
    }

    # 3) windows
    if ($Monitor -gt 0) {
        try {
            $meldung = & (Join-Path $dienst "jarvis-monitor.ps1") -Monitor $Monitor -Port $jp
            Write-Protokoll "$meldung"
        } catch { Write-Protokoll "Monitor-Fenster nicht geoeffnet: $($_.Exception.Message)" }
    }
    if ($Browser) { Start-Process "http://localhost:$jp/" }
} catch {
    Write-Protokoll "Fehler: $($_.Exception.Message)"
    exit 1
} finally {
    $sperre.ReleaseMutex()
}
