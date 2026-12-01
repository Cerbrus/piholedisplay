import json
from dataclasses import dataclass
from pathlib import Path

DEFAULTS = 'config.json'
OVERRIDES = 'config.local.json'


@dataclass(frozen=True)
class PiholeConfig:
    api_url: str
    password_file: str | None = None
    password: str | None = None


@dataclass(frozen=True)
class Config:
    interval_minutes: float
    retry_seconds: float
    draw_inverted: bool
    corner_padding: int
    log_level: str
    piholes: tuple[PiholeConfig, ...]
    http_port: int
    http_max_age_seconds: float
    phrases: tuple[str, ...]


def merge(base, overrides):
    merged = dict(base)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(directory):
    directory = Path(directory)
    values = json.loads((directory / DEFAULTS).read_text(encoding='utf-8'))
    overrides = directory / OVERRIDES
    if overrides.exists():
        values = merge(values, json.loads(overrides.read_text(encoding='utf-8')))
    return Config(
        interval_minutes=values['interval_minutes'],
        retry_seconds=values['retry_seconds'],
        draw_inverted=values['draw_inverted'],
        corner_padding=values['corner_padding'],
        log_level=values['log_level'],
        piholes=tuple(PiholeConfig(**instance) for instance in values['piholes']),
        http_port=values['http']['port'],
        http_max_age_seconds=values['http']['max_age_seconds'],
        phrases=tuple(values['phrases']),
    )
