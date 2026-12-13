import json
import pytest
from pathlib import Path
from typing import Any

from korto_archiver.manifest import Manifest
from korto_archiver.models import ArchivedMessage, ArchivedReply, MessageRef


def _archived_message(
    tmp_path: Path,
    *,
    detail: dict[str, Any] | None = None,
    attachments: list[dict[str, Any]] | None = None,
    replies: list[ArchivedReply] | None = None,
) -> ArchivedMessage:
    att_path = tmp_path / "attachments" / "1-file.txt"
    return ArchivedMessage(
        ref=MessageRef("DISCUSSION", "1"),
        key="discussion-1",
        detail=detail if detail is not None else {"subject": "Test", "datetime": "01.12.2026 11:00"},
        list_item={},
        detail_path=tmp_path / "messages" / "discussion-1" / "message.json",
        email_path=tmp_path / "messages" / "discussion-1" / "message.eml",
        attachments=attachments if attachments is not None else [{"id": "1", "path": str(att_path)}],
        replies=replies
        if replies is not None
        else [
            ArchivedReply(
                id="reply-1",
                datetime="01.12.2026 12:00",
                sender="Jaan",
                attachments=[{"id": "2", "path": str(att_path)}],
            )
        ],
    )


def test_missing_file_loads_as_version_1_and_empty_messages(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    manifest = Manifest.load(tmp_path)
    manifest.bind_apartment("123456")
    manifest.save()

    assert manifest_path.is_file()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert data == {"version": 1, "messages": {}, "apartment_id": "123456"}


def test_existing_manifest_gains_version_1_and_keeps_messages(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"messages": {"discussion-1": {"id": "1"}}}), encoding="utf-8")

    manifest = Manifest.load(tmp_path)
    manifest.save()

    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert data["messages"]["discussion-1"]["id"] == "1"


def test_invalid_json_raises_runtime_error(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text("not json", encoding="utf-8")

    with pytest.raises(RuntimeError, match=r"Cannot read manifest"):
        Manifest.load(tmp_path)


def test_invalid_messages_field_raises_runtime_error(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"messages": "not-a-dict"}), encoding="utf-8")

    with pytest.raises(RuntimeError, match=r"has an invalid messages field"):
        Manifest.load(tmp_path)


def test_bind_apartment_accepts_equal_and_rejects_different(tmp_path: Path):
    manifest = Manifest.load(tmp_path)
    manifest.bind_apartment("123456")
    manifest.bind_apartment(123456)  # Equal under str()

    with pytest.raises(RuntimeError, match=r"belongs to another apartment"):
        manifest.bind_apartment("999999")

    # bind_apartment does not create the file
    assert not (tmp_path / "manifest.json").exists()


def test_upsert_stores_relative_posix_paths(tmp_path: Path):
    manifest = Manifest.load(tmp_path)
    archived = _archived_message(tmp_path)

    assert manifest.upsert(archived) is False
    # Second upsert of the same key reports that it already existed.
    assert manifest.upsert(archived) is True

    messages = manifest._data["messages"]
    record = messages["discussion-1"]
    assert record["id"] == "1"
    assert record["type"] == "DISCUSSION"
    assert record["subject"] == "Test"
    assert record["datetime"] == "01.12.2026 11:00"
    assert record["message_json"] == "messages/discussion-1/message.json"
    assert record["email"] == "messages/discussion-1/message.eml"
    assert record["attachments"][0]["path"] == "attachments/1-file.txt"
    assert record["replies"][0]["id"] == "reply-1"
    assert record["replies"][0]["datetime"] == "01.12.2026 12:00"
    assert record["replies"][0]["from"] == "Jaan"
    assert record["replies"][0]["attachments"][0]["path"] == "attachments/1-file.txt"


def test_discard_removes_key_in_memory_only(tmp_path: Path):
    manifest = Manifest.load(tmp_path)
    manifest.upsert(_archived_message(tmp_path, detail={}, attachments=[], replies=[]))
    assert manifest.contains("discussion-1")

    manifest.discard("discussion-1")
    assert not manifest.contains("discussion-1")
    manifest.discard("unknown-key")  # No-op

    assert not (tmp_path / "manifest.json").exists()


def test_contains_is_false_when_absent(tmp_path: Path):
    manifest = Manifest.load(tmp_path)
    assert not manifest.contains("discussion-1")
