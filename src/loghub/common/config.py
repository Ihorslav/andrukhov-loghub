"""Конфігурація як код (NFR-09): YAML-файли + змінні оточення."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
from pathlib import Path
from typing import Any

import yaml

ENV_RE = re.compile(r"\$\{([A-Z0-9_]+)(?::-([^}]*))?\}")


def expand_env(text: str) -> str:
    return ENV_RE.sub(lambda m: os.environ.get(m.group(1), m.group(2) or ""), text)


def load_yaml(path: str | Path) -> Any:
    return yaml.safe_load(expand_env(Path(path).read_text(encoding="utf-8"))) or {}


def sha256(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def secret_matches(secret: str | None, expected_hash: str) -> bool:
    """Порівняння з постійним часом виконання (захист від атак за часом)."""
    return bool(secret) and hmac.compare_digest(sha256(secret), expected_hash)


def env(name: str, default: str) -> str:
    return os.environ.get(name, default)
