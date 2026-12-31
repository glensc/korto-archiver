from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from .archive import parse_korto_datetime_or_none
from .models import MessageRef

_EPOCH_UTC = datetime.min.replace(tzinfo=timezone.utc)


class ListedMessages:
    def __init__(self) -> None:
        self._items: dict[MessageRef, dict[str, Any]] = {}

    def add_many(self, items: Iterable[dict[str, Any]], *, archived: bool) -> list[dict[str, Any]]:
        """Add one API view; return invalid items for the caller to report."""
        invalid: list[dict[str, Any]] = []
        for item in items:
            if item.get("id") is None or not item.get("type"):
                invalid.append(item)
                continue
            stored = dict(item)
            stored.setdefault("is_archived", archived)
            ref = MessageRef(str(item["type"]), str(item["id"]))
            self._items[ref] = stored
        return invalid

    def __len__(self) -> int:
        return len(self._items)

    def values(self) -> list[dict[str, Any]]:
        # Saved as lists/messages.json; use the deterministic archive order
        # rather than API insertion order so re-archiving does not reshuffle it.
        return [item for _, item in self.in_archive_order()]

    def in_archive_order(self) -> list[tuple[MessageRef, dict[str, Any]]]:
        return sorted(self._items.items(), key=self._order_key)

    @staticmethod
    def _order_key(pair: tuple[MessageRef, dict[str, Any]]) -> tuple[int, timedelta, str, str]:
        raw = pair[1].get("datetime")
        parsed = parse_korto_datetime_or_none(raw if isinstance(raw, str) else None)
        if parsed is None:
            # Missing or unparseable datetimes sort in their own bucket before real messages.
            return (0, timedelta(0), pair[0].message_type, pair[0].id)
        # A timedelta can represent instants outside the UTC datetime range.
        return (1, parsed - _EPOCH_UTC, pair[0].message_type, pair[0].id)
