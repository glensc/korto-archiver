import json
from pathlib import Path
from typing import Any

from korto_archiver.archive import message_key
from korto_archiver.archiver import MessageArchiver
from korto_archiver.layout import ArchiveLayout
from korto_archiver.models import MessageRef


class FakeClient:
    def __init__(self, detail: dict[str, Any]) -> None:
        self._detail = detail
        self.get_message_calls: list[tuple[str, str]] = []

    def get_message(self, message_type: str, message_id: str | int) -> dict[str, Any]:
        self.get_message_calls.append((message_type, str(message_id)))
        return self._detail

    def download(self, url: str) -> bytes:
        return b"file-bytes"


def test_archive_writes_detail_main_and_reply_emails(tmp_path: Path):
    detail: dict[str, Any] = {
        "id": "1",
        "type": "DISCUSSION",
        "subject": "Test subject",
        "datetime": "01.12.2026 11:00",
        "from": "Mari",
        "to": "All residents",
        "body": "<p>Hello</p>",
        "attachments": [
            {"id": "1", "filename": "main.txt", "download_url": "https://example.invalid/main"}
        ],
        "replies": [
            {
                "id": "42",
                "datetime": "01.12.2026 12:00",
                "from": "Jaan",
                "body": "Reply one",
                "new_to": "Specific recipient",
                "attachments": [
                    {"id": "2", "filename": "reply.txt", "download_url": "https://example.invalid/reply"}
                ],
            },
            {
                "datetime": "01.12.2026 12:30",
                "from": "Peeter",
                "body": "Reply two",
            },
        ],
    }
    list_item: dict[str, Any] = {"id": "1", "type": "DISCUSSION", "subject": "Test subject"}
    ref = MessageRef("DISCUSSION", "1")
    layout = ArchiveLayout(tmp_path)
    client = FakeClient(detail)
    archiver = MessageArchiver(client, layout)  # type: ignore[arg-type]

    result = archiver.archive(ref, list_item)

    assert client.get_message_calls == [("DISCUSSION", "1")]

    # message.json / message.eml
    assert layout.detail_path(ref).is_file()
    assert json.loads(layout.detail_path(ref).read_text(encoding="utf-8")) == detail
    assert layout.email_path(ref).is_file()

    # Reply emails at indexed paths, with inherited subject / recipient fallbacks.
    first_reply_path = layout.reply_email_path(ref, 1, "42")
    assert first_reply_path.is_file()
    assert first_reply_path.name == "001-reply-42.eml"
    first_reply_text = first_reply_path.read_text(encoding="utf-8")
    assert "Subject: Re: Test subject" in first_reply_text
    assert "To: Specific recipient" in first_reply_text

    second_reply_path = layout.reply_email_path(ref, 2, "1-reply-2")
    assert second_reply_path.is_file()
    assert second_reply_path.name == "002-reply-1-reply-2.eml"
    second_reply_text = second_reply_path.read_text(encoding="utf-8")
    assert "Subject: Re: Test subject" in second_reply_text
    # No new_to on the second reply, so recipient falls back to detail["to"].
    assert "To: All residents" in second_reply_text

    # Returned ArchivedMessage fields.
    assert result.ref == ref
    assert result.key == message_key(ref.message_type, ref.id) == layout.key(ref) == "discussion-1"
    assert result.detail is detail
    assert result.list_item is list_item
    assert result.detail_path == layout.detail_path(ref)
    assert result.email_path == layout.email_path(ref)
    assert result.attachments == [
        {
            "id": "1",
            "filename": "main.txt",
            "path": str(tmp_path / "attachments" / "1-main.txt"),
            "size": len(b"file-bytes"),
        }
    ]

    assert len(result.replies) == 2
    assert result.replies[0].id == "42"
    assert result.replies[0].datetime == "01.12.2026 12:00"
    assert result.replies[0].sender == "Jaan"
    assert result.replies[0].attachments == [
        {
            "id": "2",
            "filename": "reply.txt",
            "path": str(tmp_path / "attachments" / "2-reply.txt"),
            "size": len(b"file-bytes"),
        }
    ]
    # Fallback reply id and fields for the reply without id/new_to.
    assert result.replies[1].id == "1-reply-2"
    assert result.replies[1].datetime == "01.12.2026 12:30"
    assert result.replies[1].sender == "Peeter"
    assert result.replies[1].attachments == []

    # The archiver must not touch any manifest.
    assert not (tmp_path / "manifest.json").exists()
