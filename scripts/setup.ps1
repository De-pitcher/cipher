# One-time setup. Needs internet; the assistant itself does not.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

function Invoke-Checked([scriptblock]$Command) {
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "Failed: $Command" }
}

function Get-Model([string]$Url, [string]$Path) {
    if (Test-Path $Path) { return }
    New-Item -ItemType Directory -Force (Split-Path $Path) | Out-Null
    Invoke-Checked { curl.exe -L --fail -o "$Path.part" $Url }
    Move-Item "$Path.part" $Path
}

Invoke-Checked { uv sync --python 3.11 }

New-Item -ItemType Directory -Force models/piper | Out-Null
Invoke-Checked { uv run python -m piper.download_voices --download-dir models/piper en_US-lessac-medium }

$kokoro = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
Get-Model "$kokoro/kokoro-v1.0.onnx" "models/kokoro/kokoro-v1.0.onnx"
Get-Model "$kokoro/voices-v1.0.bin" "models/kokoro/voices-v1.0.bin"

# Pinned to one version, and checked, because it comes from a third party.
$nano = "models/cohere/cohere-transcribe-2.0-nano-Q8_0.gguf"
Get-Model "https://huggingface.co/handy-computer/cohere-transcribe-2.0-nano-gguf/resolve/e964315c3683c5c767418452ccce0819f455ac11/cohere-transcribe-2.0-nano-Q8_0.gguf" $nano
if ((Get-FileHash $nano).Hash -ne "2afb16bce03e75f2c25aefc3dbc0eaba8734a98a6ddb3bba50147d6b6fcbcd89") {
    throw "$nano is damaged or has changed. Delete it and run this again."
}

# Whisper is the fallback, and its speech detector is always used.
Invoke-Checked { uv run python -c "from faster_whisper import download_model; from cipher.config import CONFIG, MODELS; s = CONFIG['stt']; download_model(s['fallback'] if s['model'] == 'cohere-nano' else s['model'], cache_dir=str(MODELS / 'whisper'))" }

$model = uv run python -c "from cipher.config import CONFIG; print(CONFIG['llm']['model'])"
Invoke-Checked { ollama pull $model }
$search = uv run python -c "from cipher.config import CONFIG; r = CONFIG['retrieval']; print(r['model'] if r['enabled'] else '')"
if ($search) {
    ollama pull $search
    if ($LASTEXITCODE) { Write-Warning "Optional semantic search unavailable. Keyword search will still work." }
}

Write-Host "Done. Start with: uv run python main.py"
