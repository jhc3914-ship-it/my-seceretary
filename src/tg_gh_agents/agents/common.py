"""Shared formatting, parsing, and state helpers for the AI agents."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any


def esc(value: Any) -> str:
    """Escape text for Telegram HTML parse mode."""
    return html.escape(str(value), quote=False)


def parse_repo_prefix(args_text: str, default_repo: str) -> tuple[str, str]:
    """Extract an optional 'owner/repo' first token from command arguments."""
    stripped = args_text.strip()
    if not stripped:
        return default_repo, ""
    first, _, rest = stripped.partition(" ")
    if "/" in first and not first.startswith("http") and " " not in first:
        return first, rest.strip()
    return default_repo, stripped


class JsonStateStore:
    """Simple JSON file store for deduplicating notifications and pending actions."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    def load(self) -> dict[str, Any]:
        if not self._path.is_file():
            return {}
        try:
            return json.loads(self._path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}

    def save(self, data: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
