from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .archive import message_key
from .models import MessageRef


@dataclass(frozen=True)
class ArchiveLayout:
    output: Path

    @property
    def messages_dir(self) -> Path:
        return self.output / "messages"

    @property
    def attachments_dir(self) -> Path:
        return self.output / "attachments"

    @property
    def listed_messages_path(self) -> Path:
        return self.output / "lists" / "messages.json"

    def key(self, ref: MessageRef) -> str:
        return message_key(ref.message_type, ref.id)

    def message_dir(self, ref: MessageRef) -> Path:
        return self.messages_dir / self.key(ref)

    def detail_path(self, ref: MessageRef) -> Path:
        return self.message_dir(ref) / "message.json"

    def email_path(self, ref: MessageRef) -> Path:
        return self.message_dir(ref) / "message.eml"

    def reply_email_path(self, ref: MessageRef, index: int, reply_id: str) -> Path:
        return self.message_dir(ref) / "replies" / f"{index:03d}-{message_key('reply', reply_id)}.eml"
