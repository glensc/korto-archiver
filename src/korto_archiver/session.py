from __future__ import annotations

import sys
from dataclasses import dataclass

from .archiver import MessageArchiver
from .client import KortoAPIError
from .layout import ArchiveLayout
from .listed import ListedMessages
from .manifest import Manifest
from .models import MessageRef


@dataclass
class ArchiveStats:
    new: int = 0
    updated: int = 0
    skipped: int = 0


class ArchiveSession:
    def __init__(
        self,
        *,
        archiver: MessageArchiver,
        manifest: Manifest,
        layout: ArchiveLayout,
        refresh: bool = False,
    ) -> None:
        self._archiver = archiver
        self._manifest = manifest
        self._layout = layout
        self._refresh = refresh

    def _should_skip(self, key: str, ref: MessageRef) -> bool:
        return self._manifest.contains(key) and self._layout.detail_path(ref).exists() and not self._refresh

    def run(self, listed: ListedMessages) -> ArchiveStats:
        stats = ArchiveStats()
        for ref, list_item in listed.in_archive_order():
            message_type, message_id = ref.message_type, ref.id
            key = self._layout.key(ref)
            if self._should_skip(key, ref):
                stats.skipped += 1
                continue
            try:
                result = self._archiver.archive(ref, list_item)
                existed = self._manifest.upsert(result)
                if existed:
                    stats.updated += 1
                else:
                    stats.new += 1
                self._manifest.save()
                print(f"Archived {message_type}/{message_id}: {result.detail.get('subject') or '(no subject)'}")
            except (KortoAPIError, OSError, RuntimeError, ValueError) as exc:
                self._manifest.discard(key)
                print(f"error: failed to archive {message_type}/{message_id}: {exc}", file=sys.stderr)
                # Continue so one inaccessible message does not prevent the rest of the archive.
        return stats
