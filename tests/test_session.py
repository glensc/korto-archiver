import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from korto_archiver.layout import ArchiveLayout
from korto_archiver.listed import ListedMessages
from korto_archiver.manifest import Manifest
from korto_archiver.models import ArchivedMessage, MessageRef
from korto_archiver.session import ArchiveSession


class StubArchiver:
    def __init__(
        self,
        layout: ArchiveLayout,
        failures: dict[MessageRef, BaseException] | None = None,
        hook: Callable[[MessageRef], None] | None = None,
    ) -> None:
        self._layout = layout
        self._failures = failures or {}
        self._hook = hook
        self.calls: list[MessageRef] = []

    def archive(self, ref: MessageRef, list_item: dict[str, Any]) -> ArchivedMessage:
        self.calls.append(ref)
        if self._hook is not None:
            self._hook(ref)
        if ref in self._failures:
            raise self._failures[ref]
        return ArchivedMessage(
            ref=ref,
            key=self._layout.key(ref),
            detail={"subject": f"Subject {ref.id}", "datetime": list_item.get("datetime")},
            list_item=list_item,
            detail_path=self._layout.detail_path(ref),
            email_path=self._layout.email_path(ref),
            attachments=[],
            replies=[],
        )


def _listed(specs: list[tuple[str, str, str]]) -> ListedMessages:
    """Build ListedMessages from (type, id, datetime) specs via add_many."""
    listed = ListedMessages()
    items = [
        {
            "__typename": "Message",
            "type": message_type,
            "id": message_id,
            "datetime": datetime,
            "is_archived": False,
            "subject": f"Subject {message_id}",
        }
        for message_type, message_id, datetime in specs
    ]
    invalid = listed.add_many(items, archived=False)
    assert invalid == []
    return listed


def _assemble(
    tmp_path: Path,
    *,
    failures: dict[MessageRef, BaseException] | None = None,
    hook: Callable[[MessageRef], None] | None = None,
    refresh: bool = False,
) -> tuple[ArchiveLayout, Manifest, StubArchiver, ArchiveSession]:
    layout = ArchiveLayout(tmp_path)
    manifest = Manifest.load(tmp_path)
    manifest.bind_apartment("123456")
    archiver = StubArchiver(layout, failures=failures, hook=hook)
    session = ArchiveSession(
        archiver=archiver,  # type: ignore[arg-type]
        manifest=manifest,
        layout=layout,
        refresh=refresh,
    )
    return layout, manifest, archiver, session


def _seed_entry(manifest: Manifest, layout: ArchiveLayout, ref: MessageRef) -> None:
    manifest.upsert(
        ArchivedMessage(
            ref=ref,
            key=layout.key(ref),
            detail={"subject": f"Old subject {ref.id}", "datetime": "2026-01-01T09:00:00"},
            list_item={"id": ref.id, "type": ref.message_type, "subject": f"Old subject {ref.id}"},
            detail_path=layout.detail_path(ref),
            email_path=layout.email_path(ref),
            attachments=[],
            replies=[],
        )
    )
    manifest.save()


def _create_detail_file(layout: ArchiveLayout, ref: MessageRef) -> None:
    path = layout.detail_path(ref)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}", encoding="utf-8")


def _disk_keys(tmp_path: Path) -> list[str]:
    data = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    return sorted(data["messages"].keys())


def test_skips_known_message_with_existing_detail_file(tmp_path, capsys):
    layout, manifest, archiver, session = _assemble(tmp_path)
    known = MessageRef("DISCUSSION", "1")
    fresh = MessageRef("DISCUSSION", "2")
    _seed_entry(manifest, layout, known)
    _create_detail_file(layout, known)

    stats = session.run(
        _listed(
            [
                ("DISCUSSION", "2", "2026-01-01T11:00:00"),
                ("DISCUSSION", "1", "2026-01-01T10:00:00"),
            ]
        )
    )

    assert stats.skipped == 1
    assert stats.new == 1
    assert stats.updated == 0
    assert archiver.calls == [fresh]
    out = capsys.readouterr().out
    assert "Archived DISCUSSION/2: Subject 2" in out
    assert "Archived DISCUSSION/1" not in out
    assert _disk_keys(tmp_path) == [layout.key(known), layout.key(fresh)]


def test_refresh_overrides_skip_and_counts_updated(tmp_path, capsys):
    layout, manifest, archiver, session = _assemble(tmp_path, refresh=True)
    known = MessageRef("DISCUSSION", "1")
    _seed_entry(manifest, layout, known)
    _create_detail_file(layout, known)

    stats = session.run(_listed([("DISCUSSION", "1", "2026-01-01T10:00:00")]))

    assert archiver.calls == [known]
    assert stats.updated == 1
    assert stats.new == 0
    assert stats.skipped == 0
    assert "Archived DISCUSSION/1: Subject 1" in capsys.readouterr().out


def test_new_vs_updated_counting(tmp_path):
    layout, manifest, archiver, session = _assemble(tmp_path)
    seeded_without_detail = MessageRef("DISCUSSION", "1")
    fresh_two = MessageRef("DISCUSSION", "2")
    fresh_three = MessageRef("DISCUSSION", "3")
    _seed_entry(manifest, layout, seeded_without_detail)
    # No detail file for the seeded ref, so it is not skipped and, because the
    # manifest already contains its key, it counts as updated.

    stats = session.run(
        _listed(
            [
                ("DISCUSSION", "3", "2026-01-01T12:00:00"),
                ("DISCUSSION", "1", "2026-01-01T10:00:00"),
                ("DISCUSSION", "2", "2026-01-01T11:00:00"),
            ]
        )
    )

    assert archiver.calls == [seeded_without_detail, fresh_two, fresh_three]
    assert stats.updated == 1
    assert stats.new == 2
    assert stats.skipped == 0
    assert _disk_keys(tmp_path) == sorted(layout.key(ref) for ref in archiver.calls)


def test_manifest_saved_after_each_success(tmp_path):
    keys_seen_at_third: dict[str, list[str]] = {}

    def hook(ref: MessageRef) -> None:
        if ref.id == "3":
            keys_seen_at_third["keys"] = _disk_keys(tmp_path)

    layout, manifest, archiver, session = _assemble(tmp_path, hook=hook)
    refs = [MessageRef("DISCUSSION", str(n)) for n in (1, 2, 3)]

    stats = session.run(
        _listed(
            [
                ("DISCUSSION", "3", "2026-01-01T12:00:00"),
                ("DISCUSSION", "2", "2026-01-01T11:00:00"),
                ("DISCUSSION", "1", "2026-01-01T10:00:00"),
            ]
        )
    )

    assert stats.new == 3
    assert archiver.calls == refs
    # When the third message was being archived, manifest.json on disk
    # already contained the first two successes (but not the third).
    assert keys_seen_at_third["keys"] == sorted(layout.key(ref) for ref in refs[:2])
    assert _disk_keys(tmp_path) == sorted(layout.key(ref) for ref in refs)


def test_failing_middle_message_is_discarded_and_later_messages_archive(tmp_path, capsys):
    first = MessageRef("DISCUSSION", "1")
    failing = MessageRef("DISCUSSION", "2")
    last = MessageRef("DISCUSSION", "3")
    layout, manifest, archiver, session = _assemble(
        tmp_path,
        failures={failing: ValueError("boom for 2")},
    )
    # Seeded without a detail file so the failing ref is attempted; its
    # pre-existing entry must then be discarded.
    _seed_entry(manifest, layout, failing)

    stats = session.run(
        _listed(
            [
                ("DISCUSSION", "1", "2026-01-01T10:00:00"),
                ("DISCUSSION", "2", "2026-01-01T11:00:00"),
                ("DISCUSSION", "3", "2026-01-01T12:00:00"),
            ]
        )
    )

    assert archiver.calls == [first, failing, last]
    assert stats.new == 2
    assert stats.updated == 0
    assert stats.skipped == 0

    assert manifest.contains(layout.key(first))
    assert not manifest.contains(layout.key(failing))
    assert manifest.contains(layout.key(last))
    assert _disk_keys(tmp_path) == sorted([layout.key(first), layout.key(last)])

    captured = capsys.readouterr()
    assert "error: failed to archive DISCUSSION/2: boom for 2" in captured.err
    assert "Archived DISCUSSION/1: Subject 1" in captured.out
    assert "Archived DISCUSSION/3: Subject 3" in captured.out
    assert "Archived DISCUSSION/2" not in captured.out
