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
from .session import ArchiveSession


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
        stats = ArchiveSession(
            archiver=MessageArchiver(client, layout),
            manifest=manifest,
            layout=layout,
            refresh=args.refresh,
        ).run(listed)

    manifest.save()
    print(f"Done. New: {stats.new}; refreshed: {stats.updated}; already archived locally: {stats.skipped}")
    print(f"Archive directory: {output.resolve()}")
    if stats.skipped:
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
