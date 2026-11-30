# Jarvis monitor: opens the Zentrale (main page, with the Live button) as its own full-screen app window on a chosen
# monitor.
# - starts the Jarvis server first if it is not running yet (port 5050)
# - own browser profile, so camera/microphone permission is asked once and remembered
# - background throttling off, so the room watcher keeps checking even when another window has focus
#
# Usage:  powershell -ExecutionPolicy Bypass -File dienst\jarvis-monitor.ps1 -Monitor 3
#         -Monitor  number of the screen (1 = primary). Without it, the last screen is used.
#         -Seite    path inside Jarvis, default the Zentrale "/". Only the Live page:
#                   -Seite /plugins/geminilive/web/index.html
param(
    [int]$Monitor = 0,
    [string]$Seite = "/",
    [int]$Port = 5050
)

$wurzel = Split-Path -Parent $PSScriptRoot

# 1) Jarvis server
$laeuft = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if (-not $laeuft) {
    Start-Process -FilePath "python" -ArgumentList "-m", "jarvis", "--kein-browser", "--port", "$Port" `
        -WorkingDirectory $wurzel -WindowStyle Hidden
    for ($i = 0; $i -lt 30 -and -not (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue); $i++) {
        Start-Sleep -Milliseconds 500
    }
}

# 2) target screen
Add-Type -AssemblyName System.Windows.Forms
$bildschirme = [System.Windows.Forms.Screen]::AllScreens
if ($Monitor -lt 1 -or $Monitor -gt $bildschirme.Count) { $Monitor = $bildschirme.Count }
$b = $bildschirme[$Monitor - 1].Bounds

# 3) browser: Edge, otherwise Chrome
$browser = @(
    "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $browser) { Write-Error "Weder Edge noch Chrome gefunden."; exit 1 }

$profil = Join-Path $env:LOCALAPPDATA "FreeJarvisMonitor"
$argumente = @(
    "--app=http://localhost:$Port$Seite",
    "--user-data-dir=`"$profil`"",
    "--window-position=$($b.X),$($b.Y)",
    "--window-size=$($b.Width),$($b.Height)",
    "--start-fullscreen",
    "--disable-background-timer-throttling",
    "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows",
    "--autoplay-policy=no-user-gesture-required",
    "--no-first-run"
)
Start-Process -FilePath $browser -ArgumentList $argumente
"Jarvis-Monitor geoeffnet auf Bildschirm $Monitor ($($b.Width)x$($b.Height)) mit $([IO.Path]::GetFileName($browser))."
