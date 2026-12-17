"""Project-local configuration: data directory, config.json, environment overrides."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .models import AppConfig, _default_polish_styles

CONFIG_FILENAME = "config.json"
DB_FILENAME = "atelier.db"

_ENV_KEYS = {
    "TERM_ATELIER_BACKEND": ("backend", "backend"),
    "TERM_ATELIER_BASE_URL": ("backend", "base_url"),
    "TERM_ATELIER_API_KEY": ("backend", "api_key"),
    "TERM_ATELIER_MODEL": ("backend", "model"),
    "TERM_ATELIER_CLOUD_BASE_URL": ("backend", "cloud_base_url"),
    "TERM_ATELIER_CLOUD_API_KEY": ("backend", "cloud_api_key"),
    "TERM_ATELIER_CLOUD_MODEL": ("backend", "cloud_model"),
    "TERM_ATELIER_ROUTING_MODE": ("routing", "mode"),
    "TERM_ATELIER_TEMPERATURE": ("backend", "temperature"),
    "TERM_ATELIER_TIMEOUT": ("backend", "timeout"),
    "TERM_ATELIER_DEFAULT_BRAND": ("default_brand", None),
    "TERM_ATELIER_DEFAULT_VERSION": ("default_version", None),
}


def default_data_dir() -> Path:
    """Where SQLite and config.json live.

    ``TERM_ATELIER_DATA`` wins; otherwise ``<repo>/data`` for a checkout, and
    ``<cwd>/data`` for an installed wheel.
    """
    env = os.environ.get("TERM_ATELIER_DATA")
    if env:
        return Path(env).expanduser().resolve()
    repo_root = Path(__file__).resolve().parent.parent
    if (repo_root / "pyproject.toml").exists():
        return repo_root / "data"
    return Path.cwd() / "data"


def config_path(data_dir: Path | None = None) -> Path:
    return (data_dir or default_data_dir()) / CONFIG_FILENAME


def load_config(data_dir: Path | None = None) -> AppConfig:
    path = config_path(data_dir)
    raw: dict = {}
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = {}
    config = AppConfig.model_validate(raw) if raw else AppConfig()
    # Built-in polish styles added in later versions appear in existing
    # configs too; user edits and custom styles are never overwritten.
    known_styles = {style.key for style in config.polish.styles}
    missing = [s for s in _default_polish_styles() if s.key not in known_styles]
    if missing:
        config.polish.styles.extend(missing)
    for env_key, (section, field) in _ENV_KEYS.items():
        value = os.environ.get(env_key)
        if value is None or value == "":
            continue
        target = getattr(config, section)
        if field is None:
            setattr(config, section, value)
        else:
            current = getattr(target, field)
            if isinstance(current, float):
                try:
                    value = float(value)  # type: ignore[assignment]
                except ValueError:
                    continue
            setattr(target, field, value)
    return config


def save_config(config: AppConfig, data_dir: Path | None = None) -> Path:
    path = config_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(config.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def db_path(data_dir: Path | None = None) -> Path:
    return (data_dir or default_data_dir()) / DB_FILENAME
