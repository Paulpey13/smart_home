"""Load .env and YAML configuration files (with ${ENV_VAR} interpolation)."""

import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
MODELS_DIR = ROOT / "models"

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z0-9_]+)\}")


def _interpolate(value):
    """Replace ${VAR} by the environment variable, recursively."""
    if isinstance(value, str):
        return _ENV_PATTERN.sub(lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, dict):
        return {k: _interpolate(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_interpolate(v) for v in value]
    return value


def _load_yaml(name):
    path = CONFIG_DIR / name
    if not path.is_file():
        return {}
    with open(path, encoding="utf-8") as f:
        return _interpolate(yaml.safe_load(f) or {})


class Settings:
    def __init__(self):
        load_dotenv(ROOT / ".env")

        cfg = _load_yaml("assistant.yaml")
        self.name = cfg.get("name", "Jarvis")
        self.language = cfg.get("language", "fr")
        self.wake = cfg.get("wake", {})
        self.audio = cfg.get("audio", {})
        self.models = cfg.get("models", {})
        self.tts = cfg.get("tts", {})
        self.memory = cfg.get("memory", {})
        self.claps = cfg.get("claps", {})

        self.devices = _load_yaml("devices.yaml").get("devices", {})
        self.scenes = _load_yaml("scenes.yaml").get("scenes", {})

        self.mistral_api_key = os.environ.get("MISTRAL_API_KEY", "")
        self.tuya_access_id = os.environ.get("ACCESS_ID", "")
        self.tuya_access_secret = os.environ.get("ACCESS_SECRET", "")
        self.tuya_base_url = os.environ.get("BASE_URL", "https://openapi.tuyaeu.com")

        DATA_DIR.mkdir(exist_ok=True)

    def reload_home(self):
        """Re-read devices/scenes so config edits apply without restarting."""
        self.devices = _load_yaml("devices.yaml").get("devices", {})
        self.scenes = _load_yaml("scenes.yaml").get("scenes", {})

    @property
    def db_path(self):
        return ROOT / self.memory.get("db_file", "data/memory.db")

    def validate(self):
        errors = []
        if not self.mistral_api_key:
            errors.append("MISTRAL_API_KEY manquant dans .env")
        if not (self.tuya_access_id and self.tuya_access_secret):
            errors.append("ACCESS_ID / ACCESS_SECRET (Tuya) manquants dans .env")
        return errors
