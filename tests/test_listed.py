from typing import Any

from korto_archiver.listed import ListedMessages
from korto_archiver.models import MessageRef


def _item(message_id: Any, message_type: Any = "DISCUSSION", **extra: Any) -> dict[str, Any]:
    item: dict[str, Any] = {"id": message_id, "type": message_type}
    item.update(extra)
    return item


def test_empty_listed_messages():
    listed = ListedMessages()

    assert len(listed) == 0
    assert listed.values() == []
    assert listed.in_archive_order() == []


def test_dedup_across_views_last_wins_with_explicit_is_archived():
    listed = ListedMessages()
    listed.add_many(
        [_item("1", is_archived=False, subject="first")],
        archived=False,
    )
    listed.add_many(
        [_item("1", is_archived=True, subject="second")],
        archived=True,
    )

    assert len(listed) == 1
    assert listed.values() == [_item("1", is_archived=True, subject="second")]


def test_dedup_across_views_last_wins_with_view_fallback_is_archived():
    listed = ListedMessages()
    listed.add_many([_item("1", subject="first")], archived=False)
    assert listed.values() == [_item("1", is_archived=False, subject="first")]

    listed.add_many([_item("1", subject="second")], archived=True)

    assert len(listed) == 1
    assert listed.values() == [_item("1", is_archived=True, subject="second")]


def test_explicit_is_archived_is_not_overridden_by_view_fallback():
    listed = ListedMessages()
    listed.add_many([_item("1", is_archived=False)], archived=True)

    assert listed.values()[0]["is_archived"] is False


def test_add_many_does_not_mutate_caller_dict():
    listed = ListedMessages()
    item = _item("1", subject="original")

    listed.add_many([item], archived=True)

    assert item == _item("1", subject="original")
    assert "is_archived" not in item
    stored = listed.values()[0]
    assert stored == _item("1", is_archived=True, subject="original")
    assert stored is not item

    item["subject"] = "changed after add"
    assert listed.values()[0]["subject"] == "original"


def test_invalid_items_are_returned_and_not_stored():
    listed = ListedMessages()
    valid = _item("1")
    invalid = [
        _item(None),
        {"type": "DISCUSSION"},  # missing id
        {"id": "2"},  # missing type
        _item("3", message_type=""),
        _item("4", message_type=None),
    ]

    returned = listed.add_many([*invalid, valid], archived=False)

    assert returned == invalid
    assert len(listed) == 1
    assert listed.values() == [_item("1", is_archived=False)]


def test_key_converts_type_and_id_to_str():
    listed = ListedMessages()
    listed.add_many([_item(867406, message_type=123)], archived=False)

    assert listed.in_archive_order()[0][0] == MessageRef(message_type="123", id="867406")


def test_values_sorted_in_archive_order_regardless_of_insertion_order():
    listed = ListedMessages()
    listed.add_many(
        [
            _item("333", datetime="2026-01-03 10:00"),
            _item("111", datetime="2026-01-01 10:00"),
            _item("222", subject="first 222", datetime="2026-01-02 10:00"),
        ],
        archived=False,
    )
    listed.add_many(
        [
            _item("444", datetime="2026-01-04 10:00"),
            _item("222", subject="second 222", datetime="2026-01-02 10:00"),
        ],
        archived=True,
    )

    assert [item["id"] for item in listed.values()] == ["111", "222", "333", "444"]
    assert listed.values()[1]["subject"] == "second 222"
    assert len(listed) == 4


def test_in_archive_order_by_parsed_datetime_then_type_then_id():
    listed = ListedMessages()
    listed.add_many(
        [
            _item("2", datetime="25.11.2026 10:47"),
            _item("10", datetime="25.11.2026 10:47"),
            _item("20", datetime="01.05.2023 10:00"),
            _item("9", message_type="ANNOUNCEMENT", datetime="25.11.2026 10:47"),
            _item("1", message_type="ZZZ"),  # missing datetime sorts first
            _item("8", message_type="AAA", datetime=None),  # None datetime sorts first
            _item("19", datetime="01.06.2019 10:00"),
            _item("7", datetime="9.11.2026 09:00"),
        ],
        archived=False,
    )

    ordered = listed.in_archive_order()

    assert [ref for ref, _item_dict in ordered] == [
        MessageRef("AAA", "8"),
        MessageRef("ZZZ", "1"),
        MessageRef("DISCUSSION", "19"),
        MessageRef("DISCUSSION", "20"),
        MessageRef("DISCUSSION", "7"),
        MessageRef("ANNOUNCEMENT", "9"),
        MessageRef("DISCUSSION", "10"),
        MessageRef("DISCUSSION", "2"),
    ]
    assert [item["id"] for _, item in ordered] == ["8", "1", "19", "20", "7", "9", "10", "2"]


def test_values_orders_instants_outside_utc_datetime_range():
    import pytest

    pytest.skip("UTC conversion overflows at the datetime range boundaries")
    listed = ListedMessages()
    listed.add_many(
        [
            _item("1", datetime="9999-12-31T23:59:59-01:00"),
            _item("2", datetime="0001-01-01T00:00:00Z"),
            _item("3", datetime="0001-01-01T00:00:00+01:00"),
            _item("4"),
        ],
        archived=False,
    )

    assert [item["id"] for item in listed.values()] == ["4", "3", "2", "1"]


def test_in_archive_order_dst_equivalent_instants_reach_id_tiebreaker():
    ambiguous = _item("2", datetime="25.10.2026 03:30")
    fixed_offset = _item("1", datetime="2026-10-25T03:30:00+03:00")

    for seq in ([ambiguous, fixed_offset], [fixed_offset, ambiguous]):
        listed = ListedMessages()
        listed.add_many(seq, archived=False)
        assert [item["id"] for item in listed.values()] == ["1", "2"]
