"""TSV checkpoint file for crash-resilient batch operations.

File format (tab-separated, backward-compatible with plain username lists):

    username            ← pending (no tab = pending)
    username\tdone      ← successfully processed
    username\tskipped   ← skipped (not found / already done)
    username\tfailed    ← failed (error)

Comment lines (starting with #) are preserved as-is.
"""

from __future__ import annotations

from pathlib import Path

from src.config import log


# Valid status values
_DONE = "done"
_SKIPPED = "skipped"
_FAILED = "failed"
_DEFERRED = "deferred"  # spam guard / session cap — retry after 24h
_PENDING = ""

COMPLETED_STATUSES = {_DONE, _SKIPPED}


class CheckpointFile:
    """Manages a TSV checkpoint file for batch operations.

    Each entry is a (username, status) pair.  After every update the
    file is flushed to disk so progress survives crashes.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        # Ordered list preserving file order
        self._entries: list[tuple[str, str]] = []
        # For fast lookup
        self._index: dict[str, int] = {}
        # Raw comment / blank lines for faithful round-trip
        self._raw_lines: list[str | tuple[str, str]] = []
        self._load()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def pending(self) -> list[str]:
        """Return usernames that still need processing."""
        return [
            name for name, status in self._entries if status not in COMPLETED_STATUSES
        ]

    @property
    def summary(self) -> dict[str, int]:
        """Count entries by status."""
        counts: dict[str, int] = {}
        for _, status in self._entries:
            key = status or "pending"
            counts[key] = counts.get(key, 0) + 1
        return counts

    def update(self, username: str, status: str) -> None:
        """Mark *username* with *status* and flush to disk immediately."""
        lower = username.lower()
        if lower in self._index:
            idx = self._index[lower]
            old_name, _ = self._entries[idx]
            self._entries[idx] = (old_name, status)
        else:
            # Username came from positional args, not the file — append
            idx = len(self._entries)
            self._entries.append((username, status))
            self._index[lower] = idx
            self._raw_lines.append((username, status))
        self._flush()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _load(self) -> None:
        """Parse the TSV checkpoint file (backward-compatible with plain text)."""
        if not self.path.exists():
            return

        for line in self.path.read_text(encoding="utf-8").splitlines():
            # Preserve comments and blank lines for round-trip fidelity
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                self._raw_lines.append(line)
                continue

            parts = stripped.split("\t", maxsplit=1)
            name = parts[0].lstrip("@")
            status = parts[1].strip() if len(parts) > 1 else _PENDING

            lower = name.lower()
            if lower in self._index:
                # Duplicate — keep last occurrence
                continue

            idx = len(self._entries)
            self._entries.append((name, status))
            self._index[lower] = idx
            self._raw_lines.append((name, status))

        done_count = sum(1 for _, s in self._entries if s in COMPLETED_STATUSES)
        total = len(self._entries)
        if done_count > 0:
            log.info(
                f"Checkpoint loaded: {done_count}/{total} already completed, "
                f"{total - done_count} remaining"
            )

    def _flush(self) -> None:
        """Write current state back to disk."""
        lines: list[str] = []
        entry_iter = iter(self._entries)
        written: set[str] = set()

        for item in self._raw_lines:
            if isinstance(item, str):
                # Comment or blank line
                lines.append(item)
            else:
                # Entry placeholder — find matching entry by scanning
                orig_name = item[0]
                lower = orig_name.lower()
                if lower in written:
                    continue
                idx = self._index.get(lower)
                if idx is not None:
                    name, status = self._entries[idx]
                    lines.append(f"{name}\t{status}" if status else name)
                    written.add(lower)

        # Append any entries not in original file (from positional args)
        for name, status in self._entries:
            if name.lower() not in written:
                lines.append(f"{name}\t{status}" if status else name)

        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
