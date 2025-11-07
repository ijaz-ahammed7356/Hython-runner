import json
import os
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_SETTINGS = _ROOT / "settings.json"


def load_settings(path: str = None) -> dict:
    """Load settings.json. If path is None, try the project settings.json next to the repo root."""
    cfg_path = Path(path) if path else _DEFAULT_SETTINGS
    if not cfg_path.exists():
        raise FileNotFoundError(f"settings.json not found at {cfg_path}")
    with cfg_path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def get_setting(key: str, default=None):
    s = load_settings()
    return s.get(key, default)
