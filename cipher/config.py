"""Settings from config.toml, with the user's private ones from config.local.toml on top."""
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"


def merge(base: dict, extra: dict) -> dict:
    """Tables are merged; any other value in extra replaces the one in base."""
    merged = dict(base)
    for key, value in extra.items():
        both = isinstance(value, dict) and isinstance(merged.get(key), dict)
        merged[key] = merge(merged[key], value) if both else value
    return merged


def load(root: Path) -> dict:
    config = {}
    for name in ("config.toml", "config.local.toml"):
        path = root / name
        if name == "config.toml" or path.exists():
            try:
                config = merge(config, tomllib.loads(path.read_text(encoding="utf-8-sig")))
            except tomllib.TOMLDecodeError as e:
                raise SystemExit(f"{name}: {e}. Put Windows paths in 'single quotes'.")
    return config


CONFIG = load(ROOT)
