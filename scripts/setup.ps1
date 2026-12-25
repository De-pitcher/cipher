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

Invoke-Checked { uv run python -c "from faster_whisper import download_model; from cipher.config import CONFIG, MODELS; download_model(CONFIG['stt']['model'], cache_dir=str(MODELS / 'whisper'))" }

$model = uv run python -c "from cipher.config import CONFIG; print(CONFIG['llm']['model'])"
Invoke-Checked { ollama pull $model }

Write-Host "Done. Start with: uv run python main.py"
