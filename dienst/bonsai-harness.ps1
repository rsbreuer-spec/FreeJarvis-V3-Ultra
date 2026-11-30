# Bonsai-Harness: Claude Code (the CLI) against the local model Bonsai instead of Anthropic.
# Server settings come from jarvis-config.ps1. The environment variables below exist only in the harness window, and
# Claude Code gets its own configuration folder (%USERPROFILE%\.claude-bonsai): the normal Claude Code with its
# login, settings, MCP servers and memory is not touched.
#
# One click:   double-click dienst\bonsai-harness.vbs
# Usage:       powershell -ExecutionPolicy Bypass -File dienst\bonsai-harness.ps1 [-Ordner C:\path] [-Chat]
#              -Ordner   working folder (default: %USERPROFILE%\Bonsai-Werkstatt)
#              -Chat     open the llama-server web chat in the browser instead of Claude Code
param(
    [string]$Ordner = "",
    [switch]$Chat,
    [switch]$ImFenster,                # internal: this process is the new terminal window
    [string]$Konfig = ""
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$dienst = $PSScriptRoot
if (-not $Konfig) { $Konfig = Join-Path $dienst "jarvis-config.ps1" }
. $Konfig
$bonsaiUrl = "http://127.0.0.1:{0}" -f [int]$JarvisKonfig.BonsaiPort

function Test-BonsaiBereit {
    try {
        $r = Invoke-WebRequest -Uri "$bonsaiUrl/health" -UseBasicParsing -TimeoutSec 3
        return ($r.StatusCode -eq 200)
    } catch { return $false }
}

# Starts the model server through jarvis-start.ps1 (same options, same lock) and waits for /health.
function Start-BonsaiBereit {
    if (Test-BonsaiBereit) { return $true }
    Write-Host "Bonsai wird gestartet, das Laden des Modells dauert etwas ..."
    & (Join-Path $dienst "jarvis-start.ps1") -NurBonsai -Konfig $Konfig
    $jetzt = Get-Date
    $ende = $jetzt.AddSeconds([int]$JarvisKonfig.BonsaiWarten)
    while (-not (Test-BonsaiBereit)) {
        $lauscht = Get-NetTCPConnection -LocalPort ([int]$JarvisKonfig.BonsaiPort) -State Listen -ErrorAction SilentlyContinue
        # another start may still be on its way; without an open port give up after a short grace time
        if ((Get-Date) -ge $ende -or (-not $lauscht -and (Get-Date) -ge $jetzt.AddSeconds(15))) { return $false }
        Start-Sleep -Seconds 1
    }
    return $true
}

# Same search order as claude_programm() in plugins/claudecode/modul.py: PATH, native install, newest desktop copy.
function Find-ClaudeProgramm {
    $befehl = Get-Command claude -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($befehl) { return $befehl.Source }
    $muster = @(
        (Join-Path $env:USERPROFILE ".local\bin\claude.exe"),
        (Join-Path $env:LOCALAPPDATA "Claude-Data\*\claude-code\*\*\claude.exe")
    )
    foreach ($m in $muster) {
        $treffer = Get-ChildItem -Path $m -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
        if ($treffer) { return $treffer.FullName }
    }
    return ""
}

# Changes the environment of THIS process only (inherited by claude.exe, gone when the window closes).
function Set-BonsaiUmgebung {
    # nothing inherited may point to Anthropic or to another Claude session (API keys, OAuth token, provider switches)
    Get-ChildItem env: | Where-Object { $_.Name -match '^(ANTHROPIC_|CLAUDE)' -and $_.Name -ne 'CLAUDE_CODE_GIT_BASH_PATH' } |
        ForEach-Object { Remove-Item -LiteralPath ("env:" + $_.Name) }

    $modell = $JarvisKonfig.BonsaiName
    $env:ANTHROPIC_BASE_URL = $bonsaiUrl                   # without /v1, Claude Code appends /v1/messages
    $env:ANTHROPIC_AUTH_TOKEN = "lokal-bonsai"             # dummy, llama-server does not check it
    $env:ANTHROPIC_MODEL = $modell
    $env:ANTHROPIC_DEFAULT_OPUS_MODEL = $modell
    $env:ANTHROPIC_DEFAULT_SONNET_MODEL = $modell
    $env:ANTHROPIC_DEFAULT_HAIKU_MODEL = $modell
    $env:ANTHROPIC_DEFAULT_FABLE_MODEL = $modell
    $env:ANTHROPIC_SMALL_FAST_MODEL = $modell              # deprecated name, still read by older versions
    $env:CLAUDE_CODE_SUBAGENT_MODEL = $modell
    # Without "-mid_conv_system" Claude Code adds system messages in the middle of the conversation, which the chat
    # template of the model rejects (HTTP 500 "System message must be at the beginning"). This variable is not in the
    # Claude Code documentation (checked with 2.1.330): if that error comes back after an update, look here first.
    # The documented *_SUPPORTED_CAPABILITIES variables have no effect with a custom ANTHROPIC_BASE_URL.
    $env:CLAUDE_CODE_MODEL_CAPABILITIES = "$modell=-mid_conv_system,-mid_conv_tool_change,-adaptive_thinking,-effort"
    $env:CLAUDE_CONFIG_DIR = Join-Path $env:USERPROFILE ".claude-bonsai"

    # no traffic to Anthropic besides the (redirected) model requests
    $env:CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC = "1"
    $env:DISABLE_TELEMETRY = "1"
    $env:DISABLE_ERROR_REPORTING = "1"
    $env:DISABLE_AUTOUPDATER = "1"
    $env:DISABLE_FEEDBACK_COMMAND = "1"
    $env:CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY = "1"
    $env:NO_PROXY = "127.0.0.1,localhost"

    # fit Claude Code to a local model
    if ($JarvisKonfig.BonsaiArgumente -match '(^|\s)-c\s+(\d+)') { $env:CLAUDE_CODE_MAX_CONTEXT_TOKENS = $Matches[2] }
    $env:CLAUDE_CODE_MAX_OUTPUT_TOKENS = "8192"
    $env:CLAUDE_CODE_ATTRIBUTION_HEADER = "0"              # a changing header would defeat the prompt cache
    $env:CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS = "1"
    $env:ENABLE_TOOL_SEARCH = "false"
    $env:API_TIMEOUT_MS = "1800000"
}

# Command line options. Fewer tools keep the instructions short, which matters for a local model: the default set is
# several times as large, and web search, schedules and sub-agents do not work well (or at all) with one local slot.
# --strict-mcp-config: no MCP servers (mail, hosting, databases ...) for the local model.
function Get-ClaudeArgumente {
    return @("--strict-mcp-config", "--tools", "Bash,Read,Edit,Write,Glob,Grep,Skill,WebFetch")
}

# Writes the harness' own settings file once; an existing one is left alone.
function Initialize-BonsaiEinstellungen {
    $ordnerName = $env:CLAUDE_CONFIG_DIR
    $datei = Join-Path $ordnerName "settings.json"
    if (Test-Path -LiteralPath $datei) { return }
    if (-not (Test-Path -LiteralPath $ordnerName)) { New-Item -ItemType Directory -Path $ordnerName | Out-Null }
    # skipWebFetchPreflight: WebFetch would otherwise send every host name to api.anthropic.com
    # claudeMdExcludes: the global CLAUDE.md of the normal Claude Code would be found by walking up the folders
    $global = (Join-Path $env:USERPROFILE ".claude").Replace("\", "/")
    $inhalt = @{ skipWebFetchPreflight = $true; claudeMdExcludes = @("$global/**") } | ConvertTo-Json
    [System.IO.File]::WriteAllText($datei, $inhalt, (New-Object System.Text.UTF8Encoding($false)))
}

# Opens a new terminal window (Windows Terminal if present) that runs this script again with -ImFenster.
function Open-HarnessFenster([string]$Arbeitsordner) {
    $powershell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
    # a trailing backslash would escape the closing quote
    $pfad = $Arbeitsordner
    if ($pfad.EndsWith("\")) { $pfad = $pfad + "." }
    $argumente = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -ImFenster -Konfig "{1}" -Ordner "{2}"' -f `
        (Join-Path $dienst "bonsai-harness.ps1"), $Konfig, $pfad
    if ($Chat) { $argumente += " -Chat" }
    $wt = Get-Command wt.exe -ErrorAction SilentlyContinue
    if ($wt) {
        # Windows Terminal reads ";" as "next tab", so it has to be escaped
        $zeile = '-w new new-tab --title Bonsai-Harness -d "{0}" "{1}" {2}' -f $pfad, $powershell, $argumente
        try {
            Start-Process -FilePath $wt.Source -ArgumentList ($zeile -replace ';', '\;')
            return
        } catch { Write-Host "Windows Terminal ging nicht auf, nehme ein PowerShell-Fenster." }
    }
    Start-Process -FilePath $powershell -ArgumentList $argumente -WorkingDirectory $Arbeitsordner
}

function Stop-MitMeldung([string]$Text) {
    Write-Host $Text
    [void](Read-Host "Eingabetaste schliesst das Fenster")
    exit 1
}

# dot-sourced (". .\bonsai-harness.ps1"): only define the functions, used for checks
if ($MyInvocation.InvocationName -eq '.') { return }

if (-not $Ordner) { $Ordner = Join-Path $env:USERPROFILE "Bonsai-Werkstatt" }
$Ordner = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Ordner)

if (-not $ImFenster) {
    # the chat needs no window while the server is already up
    if ($Chat -and (Test-BonsaiBereit)) { Start-Process "$bonsaiUrl/"; return }
    if (-not (Test-Path -LiteralPath $Ordner)) { New-Item -ItemType Directory -Path $Ordner | Out-Null }
    Open-HarnessFenster $Ordner
    return
}

try {
    if (-not (Start-BonsaiBereit)) { Stop-MitMeldung "Bonsai ist nicht bereit. Siehe daten\jarvis-start.log und daten\bonsai.log." }
    if ($Chat) { Start-Process "$bonsaiUrl/"; return }
    $claude = Find-ClaudeProgramm
    if (-not $claude) { Stop-MitMeldung "Claude Code (claude.exe) wurde nicht gefunden." }
    Set-BonsaiUmgebung
    Initialize-BonsaiEinstellungen
    Set-Location -LiteralPath $Ordner
    Write-Host "Bonsai-Harness: Claude Code mit dem lokalen Modell $($JarvisKonfig.BonsaiName)"
    Write-Host "Arbeitsordner: $Ordner"
    Write-Host "Die erste Antwort dauert laenger, weil Bonsai erst alle Anweisungen lesen muss."
    Write-Host ""
    $argumente = Get-ClaudeArgumente
    & $claude @argumente
    if ($LASTEXITCODE -ne 0) { Stop-MitMeldung "Claude Code wurde mit Fehlercode $LASTEXITCODE beendet." }
} catch {
    Stop-MitMeldung "Fehler: $($_.Exception.Message)"
}
