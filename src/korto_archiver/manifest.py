from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .archive import write_json


def _archive_relative(path: Path, output: Path) -> str:
    """Return ``path`` relative to the archive directory.

    Manifest paths must not include the output directory name, so the archive
    stays valid if that directory is renamed or moved.
    """
    return Path(os.path.relpath(path, output)).as_posix()


def _with_archive_paths(records: list[dict[str, Any]], output: Path) -> list[dict[str, Any]]:
    updated: list[dict[str, Any]] = []
    for record in records:
        item = dict(record)
        raw = item.get("path")
        if raw:
            item["path"] = _archive_relative(Path(raw), output)
        updated.append(item)
    return updated


class Manifest:
    def __init__(self, path: Path, data: dict[str, Any]) -> None:
        self.path = path
        self._output = path.parent
        self._data = data

    @classmethod
    def load(cls, output: Path) -> Manifest:
        path = output / "manifest.json"
        if not path.exists():
            return cls(path, {"version": 1, "messages": {}})
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Cannot read manifest {path}: {exc}") from exc
        if not isinstance(data.get("messages"), dict):
            raise RuntimeError(f"Manifest {path} has an invalid messages field")
        data.setdefault("version", 1)
        data.setdefault("messages", {})
        return cls(path, data)

    def bind_apartment(self, apartment_id: str | int) -> None:
        current = self._data.get("apartment_id")
        if current is not None and str(current) != str(apartment_id):
            raise RuntimeError("This archive belongs to another apartment; use a different --output directory")
        self._data["apartment_id"] = str(apartment_id)

    def contains(self, key: str) -> bool:
        messages = self._data.get("messages")
        if not isinstance(messages, dict):
            return False
        return bool(messages.get(key))

    def reply_entry(self, reply_id: str, reply: dict[str, Any], attachments: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "id": reply_id,
            "datetime": reply.get("datetime"),
            "from": reply.get("from"),
            "attachments": _with_archive_paths(attachments, self._output),
        }

    def upsert(
        self,
        key: str,
        message_id: str,
        message_type: str,
        detail: dict[str, Any],
        list_item: dict[str, Any],
        detail_path: Path,
        email_path: Path,
        attachments: list[dict[str, Any]],
        replies: list[dict[str, Any]],
    ) -> None:
        messages = self._data.setdefault("messages", {})
        messages[key] = {
            "id": message_id,
            "type": message_type,
            "subject": detail.get("subject") or list_item.get("subject"),
            "datetime": detail.get("datetime") or list_item.get("datetime"),
            "is_archived": detail.get("is_archived", list_item.get("is_archived")),
            "edit_datetime": detail.get("edit_datetime"),
            "message_json": _archive_relative(detail_path, self._output),
            "email": _archive_relative(email_path, self._output),
            "attachments": _with_archive_paths(attachments, self._output),
            "replies": replies,
            "poll_count": len(detail.get("polls") or []),
        }

    def discard(self, key: str) -> None:
        messages = self._data.get("messages")
        if isinstance(messages, dict):
            messages.pop(key, None)

    def save(self) -> None:
        write_json(self.path, self._data)
