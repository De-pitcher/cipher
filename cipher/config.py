import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"

with open(ROOT / "config.toml", "rb") as f:
    CONFIG = tomllib.load(f)
