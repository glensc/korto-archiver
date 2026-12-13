from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class MessageRef:
    message_type: str
    id: str


@dataclass(frozen=True)
class ArchivedReply:
    id: str
    datetime: Any
    sender: Any                     # manifest schema key is "from"
    attachments: list[dict[str, Any]]   # raw paths; Manifest relativises


@dataclass(frozen=True)
class ArchivedMessage:
    ref: MessageRef
    key: str
    detail: dict[str, Any]
    list_item: dict[str, Any]
    detail_path: Path
    email_path: Path
    attachments: list[dict[str, Any]]
    replies: list[ArchivedReply]
