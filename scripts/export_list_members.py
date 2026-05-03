#!/usr/bin/env python3
"""Export X/Twitter list members and map them to local input seed files."""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import re
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.auth import create_client  # noqa: E402

HANDLE_RE = re.compile(r"(?<![A-Za-z0-9_])@?([A-Za-z0-9_]{1,15})(?![A-Za-z0-9_])")
DEFAULT_LIST_ID = "2030248176842903658"
SUPPORTED_SUFFIXES = {".txt", ".csv", ".tsv", ".md", ".xlsx"}
GENERATED_PREFIX = "twitter_list_"


@dataclass(frozen=True)
class ListMember:
    handle: str
    user_id: str
    name: str
    followers: int | None
    following: int | None
    verified: bool | None
    description: str


def clean_handle(value: str) -> str | None:
    value = value.strip().strip(",;，；")
    if value.startswith("https://x.com/") or value.startswith("https://twitter.com/"):
        value = value.rstrip("/").rsplit("/", 1)[-1]
    if value.startswith("@"):
        value = value[1:]
    if re.fullmatch(r"[A-Za-z0-9_]{1,15}", value):
        return value.lower()
    return None


def user_to_member(user: Any) -> ListMember:
    handle = (
        getattr(user, "screen_name", None)
        or getattr(user, "username", None)
        or getattr(user, "name", "")
    )
    return ListMember(
        handle=str(handle or "").lstrip("@"),
        user_id=str(getattr(user, "id", "") or ""),
        name=str(getattr(user, "name", "") or ""),
        followers=_optional_int(getattr(user, "followers_count", None)),
        following=_optional_int(getattr(user, "following_count", None)),
        verified=_optional_bool(getattr(user, "verified", None)),
        description=str(getattr(user, "description", "") or "").replace("\n", " "),
    )


def _optional_int(value: Any) -> int | None:
    try:
        if value is None or value == "":
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def _optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    return bool(value)


async def fetch_list_members(list_id: str, limit: int | None) -> list[ListMember]:
    client = await create_client()
    members: list[ListMember] = []
    seen: set[str] = set()
    cursor: str | None = None

    while True:
        result = await client.get_list_members(list_id, count=100, cursor=cursor)
        page_count = 0
        for user in result:
            member = user_to_member(user)
            key = clean_handle(member.handle)
            if not key or key in seen:
                continue
            seen.add(key)
            members.append(member)
            page_count += 1
            if limit is not None and len(members) >= limit:
                return members

        next_cursor = getattr(result, "next_cursor", None)
        if not next_cursor or page_count == 0:
            break
        cursor = str(next_cursor)

    return members


def iter_input_files(input_dir: Path) -> Iterable[Path]:
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.name == ".DS_Store" or path.name.startswith(GENERATED_PREFIX):
            continue
        if path.suffix.lower() in SUPPORTED_SUFFIXES:
            yield path


def handles_from_text(path: Path) -> set[str]:
    handles: set[str] = set()
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        first = clean_handle(line.split()[0])
        if first:
            handles.add(first)
        for match in HANDLE_RE.finditer(line):
            handle = clean_handle(match.group(1))
            if handle:
                handles.add(handle)
    return handles


def handles_from_xlsx(path: Path) -> set[str]:
    try:
        import openpyxl
    except ImportError:
        return set()

    handles: set[str] = set()
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in workbook.worksheets:
            for row in sheet.iter_rows(values_only=True):
                for cell in row:
                    if cell is None:
                        continue
                    text = str(cell).strip()
                    if not text:
                        continue
                    if clean_handle(text):
                        handles.add(clean_handle(text) or "")
                    for match in HANDLE_RE.finditer(text):
                        token = match.group(0)
                        if token.startswith("@"):
                            handle = clean_handle(token)
                            if handle:
                                handles.add(handle)
    finally:
        workbook.close()
    handles.discard("")
    return handles


def load_input_index(input_dir: Path) -> dict[str, set[str]]:
    index: dict[str, set[str]] = {}
    for path in iter_input_files(input_dir):
        if path.suffix.lower() == ".xlsx":
            handles = handles_from_xlsx(path)
        else:
            handles = handles_from_text(path)
        index[str(path.relative_to(input_dir))] = handles
    return index


def write_outputs(
    *,
    input_dir: Path,
    list_id: str,
    members: list[ListMember],
    input_index: dict[str, set[str]],
) -> tuple[Path, Path, Path, Path]:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"twitter_list_{list_id}_{stamp}"
    members_json = input_dir / f"{base}_members.json"
    members_csv = input_dir / f"{base}_members.csv"
    matches_csv = input_dir / f"{base}_file_matches.csv"
    summary_md = input_dir / f"{base}_summary.md"

    member_rows = [asdict(member) for member in members]
    members_json.write_text(
        json.dumps(member_rows, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    with members_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "handle",
                "user_id",
                "name",
                "followers",
                "following",
                "verified",
                "description",
            ],
        )
        writer.writeheader()
        writer.writerows(member_rows)

    file_to_members: dict[str, list[str]] = defaultdict(list)
    with matches_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "handle",
                "name",
                "user_id",
                "match_count",
                "matching_files",
            ],
        )
        writer.writeheader()
        for member in members:
            key = clean_handle(member.handle) or member.handle.lower()
            matches = [
                filename
                for filename, handles in input_index.items()
                if key in handles
            ]
            for filename in matches:
                file_to_members[filename].append(member.handle)
            writer.writerow(
                {
                    "handle": member.handle,
                    "name": member.name,
                    "user_id": member.user_id,
                    "match_count": len(matches),
                    "matching_files": "; ".join(matches),
                }
            )

    unmatched = [
        member.handle
        for member in members
        if not any((clean_handle(member.handle) or "").lower() in h for h in input_index.values())
    ]
    lines = [
        f"# Twitter List {list_id} Member File Match Summary",
        "",
        f"- Exported members: {len(members)}",
        f"- Input files scanned: {len(input_index)}",
        f"- Matched members: {len(members) - len(unmatched)}",
        f"- Unmatched members: {len(unmatched)}",
        "",
        "## Files",
        "",
        "| File | Matched list members |",
        "| --- | ---: |",
    ]
    for filename in sorted(input_index):
        lines.append(f"| `{filename}` | {len(file_to_members.get(filename, []))} |")

    lines.extend(["", "## Unmatched Members", ""])
    if unmatched:
        lines.extend(f"- @{handle}" for handle in unmatched)
    else:
        lines.append("- None")

    summary_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return members_json, members_csv, matches_csv, summary_md


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export X/Twitter list members and compare handles against input files."
    )
    parser.add_argument("--list-id", default=DEFAULT_LIST_ID)
    parser.add_argument("--input-dir", type=Path, default=ROOT / "input")
    parser.add_argument("--limit", type=int, default=None)
    return parser.parse_args()


async def async_main() -> None:
    args = parse_args()
    input_dir = args.input_dir.resolve()
    input_dir.mkdir(parents=True, exist_ok=True)

    members = await fetch_list_members(args.list_id, args.limit)
    input_index = load_input_index(input_dir)
    outputs = write_outputs(
        input_dir=input_dir,
        list_id=args.list_id,
        members=members,
        input_index=input_index,
    )

    print(f"Fetched {len(members)} members from list {args.list_id}")
    print(f"Scanned {len(input_index)} input files")
    for path in outputs:
        print(path)


def main() -> None:
    asyncio.run(async_main())


if __name__ == "__main__":
    main()
