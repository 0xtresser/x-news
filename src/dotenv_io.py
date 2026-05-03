"""Atomic dotenv reader/writer.

`.env` is the single source of truth for runtime config. The settings UI mutates
this file directly via `update_env_file()` while keeping comments and overall
ordering intact. Behaviour:

- Replacing an existing key updates the *last* line that defines it (pydantic
  reads last-wins) and removes earlier duplicates so the file stays canonical.
- Adding a new key appends a `KEY=value` line at the end.
- Inline comments on a replaced line are dropped to keep the writer simple.
- The whole file is written via a `.env.tmp` + atomic rename so a crash mid-write
  cannot leave a half-baked file.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Iterable

_KEY_LINE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=")


def _split_value_and_suffix(rest: str) -> tuple[str, str]:
    """Split the portion after `KEY=` into (value_text, suffix).

    Suffix preserves any whitespace + inline `# comment` so the writer can
    re-attach it after replacing the value.
    """
    rest = rest.rstrip("\n")
    if not rest:
        return "", ""
    # Quoted value — value runs up to the matching closing quote.
    if rest[0] in ('"', "'"):
        quote = rest[0]
        i = 1
        while i < len(rest):
            if rest[i] == "\\" and i + 1 < len(rest):
                i += 2
                continue
            if rest[i] == quote:
                i += 1
                break
            i += 1
        return rest[:i], rest[i:]
    # Unquoted: scan until whitespace followed by `#`.
    for i, ch in enumerate(rest):
        if ch in (" ", "\t"):
            j = i
            while j < len(rest) and rest[j] in (" ", "\t"):
                j += 1
            if j < len(rest) and rest[j] == "#":
                return rest[:i], rest[i:]
    return rest, ""


def _format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if value is None:
        return ""
    text = str(value)
    # Quote when the value contains characters that would otherwise need
    # escaping (whitespace, '#', or starts/ends with a quote already).
    if any(c in text for c in (" ", "\t", "#")) and not (
        text.startswith('"') and text.endswith('"')
    ):
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return text


def read_env_dict(path: Path) -> dict[str, str]:
    """Return the effective key/value map (last duplicate wins)."""
    if not path.exists():
        return {}
    result: dict[str, str] = {}
    with path.open("r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.rstrip("\n")
            stripped = line.lstrip()
            if not stripped or stripped.startswith("#"):
                continue
            match = _KEY_LINE.match(line)
            if not match:
                continue
            key = match.group(1)
            value = line[match.end():]
            # Strip inline comment if present and value is unquoted
            if value and not value.startswith(('"', "'")):
                comment_idx = value.find(" #")
                if comment_idx >= 0:
                    value = value[:comment_idx]
            value = value.strip()
            # Strip surrounding quotes
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]
            result[key] = value
    return result


def update_env_file(path: Path, updates: dict[str, Any]) -> None:
    """Persist `updates` into the dotenv file at `path`.

    `path` need not exist; missing files will be created. Parent directory is
    created on demand.
    """
    if not updates:
        return

    formatted: dict[str, str] = {k: _format_value(v) for k, v in updates.items()}
    pending: dict[str, str] = dict(formatted)

    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists():
        with path.open("r", encoding="utf-8") as fh:
            lines = fh.readlines()
    else:
        lines = []

    # First pass — record the LAST occurrence of each key.
    last_index: dict[str, int] = {}
    for idx, raw in enumerate(lines):
        match = _KEY_LINE.match(raw)
        if match:
            last_index[match.group(1)] = idx

    new_lines: list[str] = []
    for idx, raw in enumerate(lines):
        match = _KEY_LINE.match(raw)
        if match:
            key = match.group(1)
            if key in pending:
                if last_index.get(key) == idx:
                    rest = raw[match.end():]
                    _, suffix = _split_value_and_suffix(rest)
                    new_lines.append(f"{key}={pending[key]}{suffix}\n")
                    pending.pop(key)
                # Earlier duplicates of an updated key are dropped.
                continue
        new_lines.append(raw)

    # Append keys that didn't exist yet.
    if pending:
        if new_lines and not new_lines[-1].endswith("\n"):
            new_lines.append("\n")
        for key, value in pending.items():
            new_lines.append(f"{key}={value}\n")

    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as fh:
        fh.writelines(new_lines)
    os.replace(tmp_path, path)


def keys_present(path: Path, keys: Iterable[str]) -> set[str]:
    """Return the subset of `keys` that already exist in the dotenv file."""
    env = read_env_dict(path)
    return {k for k in keys if k in env}
