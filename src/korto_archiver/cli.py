from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .archive import message_key, write_email, write_json
from .client import KortoAPIError, KortoClient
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
    messages_dir = output / "messages"
    attachments_dir = output / "attachments"
    manifest = Manifest.load(output)
    manifest.bind_apartment(args.apartment_id)

    with KortoClient(args.cookie, apartment_id=args.apartment_id, api_url=args.api_url) as client:
        # The archived and non-archived views can return the same message, so
        # keep one entry per (type, id) and save a single deduplicated list.
        listed: dict[tuple[str, str], dict[str, Any]] = {}
        for archived in (False, True):
            items = client.list_messages(archived=archived)
            print(f"Listed {len(items)} {'archived' if archived else 'non-archived'} messages")
            for item in items:
                if item.get("id") is None or not item.get("type"):
                    print(f"warning: skipping list item without id/type: {item!r}", file=sys.stderr)
                    continue
                item.setdefault("is_archived", archived)
                listed[(str(item["type"]), str(item["id"]))] = item

        write_json(output / "lists" / "messages.json", list(listed.values()))
        print(f"Found {len(listed)} unique message IDs")
        new_count = updated_count = skipped_count = 0
        for (message_type, message_id), list_item in sorted(
            listed.items(), key=lambda pair: (str(pair[1].get("datetime") or ""), pair[0][0], pair[0][1])
        ):
            key = message_key(message_type, message_id)
            folder = messages_dir / key
            detail_path = folder / "message.json"
            if manifest.contains(key) and detail_path.exists() and not args.refresh:
                skipped_count += 1
                continue

            try:
                detail = client.get_message(message_type, message_id)
                write_json(detail_path, detail)
                attachment_records = write_email(
                    message=detail,
                    email_path=folder / "message.eml",
                    attachment_dir=attachments_dir,
                    download=client.download,
                    message_type=message_type,
                    message_id=message_id,
                )
                parent_mid = f"<korto-{message_type.lower()}-{message_id}@korto-archive.local>"
                reply_records: list[dict[str, Any]] = []
                for index, reply in enumerate(detail.get("replies") or [], start=1):
                    reply_id = str(reply.get("id") or f"{message_id}-reply-{index}")
                    reply_folder = folder / "replies"
                    reply_for_email = dict(reply)
                    reply_for_email["subject"] = detail.get("subject") or "(No subject)"
                    reply_for_email["to"] = reply.get("new_to") or detail.get("to") or "Korto residents"
                    reply_attachments = write_email(
                        message=reply_for_email,
                        email_path=reply_folder / f"{index:03d}-{message_key('reply', reply_id)}.eml",
                        attachment_dir=attachments_dir,
                        download=client.download,
                        message_type=f"{message_type}-reply",
                        message_id=reply_id,
                        parent_message_id=parent_mid,
                        reply_index=index,
                    )
                    reply_records.append(manifest.reply_entry(reply_id, reply, reply_attachments))

                existed = manifest.contains(key)
                manifest.upsert(
                    key=key,
                    message_id=message_id,
                    message_type=message_type,
                    detail=detail,
                    list_item=list_item,
                    detail_path=detail_path,
                    email_path=folder / "message.eml",
                    attachments=attachment_records,
                    replies=reply_records,
                )
                if existed:
                    updated_count += 1
                else:
                    new_count += 1
                manifest.save()
                print(f"Archived {message_type}/{message_id}: {detail.get('subject') or '(no subject)'}")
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
