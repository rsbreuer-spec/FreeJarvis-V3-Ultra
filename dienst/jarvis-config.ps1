# Central settings for jarvis-start.ps1 and jarvis-stopp.ps1. Edit paths and ports here only.
# The llama-server options must match plugins/lokalki/modul.py (STANDARD_ARGS) and .claude/launch.json
# (checked by tests/test_jarvis_dienst.py).
$JarvisKonfig = @{
    BonsaiProgramm  = 'E:\KI-Modelle\bonsai\runtime\llama-server.exe'
    BonsaiModell    = 'E:\KI-Modelle\bonsai\Ternary-Bonsai-2.5-27B-PTQ1_0-mtp.gguf'
    BonsaiName      = 'bonsai-2.5-27b'
    BonsaiPort      = 8080
    BonsaiArgumente = '-ngl 99 -fa on -c 98304 -np 1 -ctk q8_0 -ctv q8_0 --jinja -lm none --sleep-idle-seconds 600 --metrics --spec-type draft-mtp --spec-draft-n-min 0 --spec-draft-n-max 3 --spec-draft-p-min 0'
    BonsaiWarten    = 300   # seconds to wait for /health
    JarvisPort      = 5050
    Python          = ''    # empty = first python.exe on PATH (not the Microsoft Store stub)
}
