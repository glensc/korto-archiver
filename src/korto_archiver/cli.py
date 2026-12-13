from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .archive import write_json
from .archiver import MessageArchiver
from .client import KortoAPIError, KortoClient
from .layout import ArchiveLayout
from .listed import ListedMessages
from .manifest import Manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Archive messages from Korto to JSON, EML, and attachment files.")
    parser.add_argument("--output", type=Path, default=Path("archive"), help="Archive directory (default: %(default)s)")
    parser.add_argument("--apartment-id", default=os.environ.get("KORTO_APARTMENT_ID", "123456"))
    parser.add_argument("--api-url", default=os.environ.get("KORTO_API_URL", "https://pro.korto.ee/api/"))
    parser.add_argument("--cookie", default=os.environ.get("KORTO_COOKIE"), help="Cookie header value; prefer KORTO_COOKIE environment variable")
    parser.add_argument("--refresh", action="store_true", help="Refetch and rewrite all known messages")
    parser.add_argument("--version", action="version", version=f"korto-archiver {__version__}")
    return parser


def run(args: argparse.Namespace) -> int:
    if not args.cookie:
        print("error: set KORTO_COOKIE to the Cookie header value copied from Chrome DevTools", file=sys.stderr)
        return 2

    output: Path = args.output
    layout = ArchiveLayout(output)
    manifest = Manifest.load(output)
    manifest.bind_apartment(args.apartment_id)

    with KortoClient(args.cookie, apartment_id=args.apartment_id, api_url=args.api_url) as client:
        archiver = MessageArchiver(client, layout)
        # The archived and non-archived views can return the same message, so
        # keep one entry per (type, id) and save a single deduplicated list.
        listed = ListedMessages()
        for archived in (False, True):
            items = client.list_messages(archived=archived)
            print(f"Listed {len(items)} {'archived' if archived else 'non-archived'} messages")
            for item in listed.add_many(items, archived=archived):
                print(f"warning: skipping list item without id/type: {item!r}", file=sys.stderr)

        write_json(layout.listed_messages_path, listed.values())
        print(f"Found {len(listed)} unique message IDs")
        new_count = updated_count = skipped_count = 0
        for ref, list_item in listed.in_archive_order():
            message_type, message_id = ref.message_type, ref.id
            key = layout.key(ref)
            if manifest.contains(key) and layout.detail_path(ref).exists() and not args.refresh:
                skipped_count += 1
                continue

            try:
                result = archiver.archive(ref, list_item)
                existed = manifest.upsert(result)
                if existed:
                    updated_count += 1
                else:
                    new_count += 1
                manifest.save()
                print(f"Archived {message_type}/{message_id}: {result.detail.get('subject') or '(no subject)'}")
            except (KortoAPIError, OSError, RuntimeError, ValueError) as exc:
                manifest.discard(key)
                print(f"error: failed to archive {message_type}/{message_id}: {exc}", file=sys.stderr)
                # Continue so one inaccessible message does not prevent the rest of the archive.

    manifest.save()
    print(f"Done. New: {new_count}; refreshed: {updated_count}; already archived locally: {skipped_count}")
    print(f"Archive directory: {output.resolve()}")
    if skipped_count:
        print("Note: known messages are skipped unless --refresh is supplied; edits to existing messages are not detected automatically.")
    return 0


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        code = run(args)
    except (KortoAPIError, RuntimeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        code = 1
    raise SystemExit(code)
