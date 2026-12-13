from __future__ import annotations

from typing import Any

from .archive import write_email, write_json
from .client import KortoClient
from .layout import ArchiveLayout
from .models import ArchivedMessage, ArchivedReply, MessageRef


class MessageArchiver:
    def __init__(self, client: KortoClient, layout: ArchiveLayout) -> None:
        self._client = client
        self._layout = layout

    def archive(self, ref: MessageRef, list_item: dict[str, Any]) -> ArchivedMessage:
        detail = self._client.get_message(ref.message_type, ref.id)
        write_json(self._layout.detail_path(ref), detail)
        attachments = write_email(
            message=detail,
            email_path=self._layout.email_path(ref),
            attachment_dir=self._layout.attachments_dir,
            download=self._client.download,
            message_type=ref.message_type,
            message_id=ref.id,
        )
        replies = self._archive_replies(ref, detail)
        return ArchivedMessage(
            ref=ref,
            key=self._layout.key(ref),
            detail=detail,
            list_item=list_item,
            detail_path=self._layout.detail_path(ref),
            email_path=self._layout.email_path(ref),
            attachments=attachments,
            replies=replies,
        )

    def _archive_replies(self, ref: MessageRef, detail: dict[str, Any]) -> list[ArchivedReply]:
        parent_mid = f"<korto-{ref.message_type.lower()}-{ref.id}@korto-archive.local>"
        replies: list[ArchivedReply] = []
        for index, reply in enumerate(detail.get("replies") or [], start=1):
            reply_id = str(reply.get("id") or f"{ref.id}-reply-{index}")
            reply_attachments = write_email(
                message=self._reply_for_email(detail, reply),
                email_path=self._layout.reply_email_path(ref, index, reply_id),
                attachment_dir=self._layout.attachments_dir,
                download=self._client.download,
                message_type=f"{ref.message_type}-reply",
                message_id=reply_id,
                parent_message_id=parent_mid,
                reply_index=index,
            )
            replies.append(
                ArchivedReply(
                    id=reply_id,
                    datetime=reply.get("datetime"),
                    sender=reply.get("from"),
                    attachments=reply_attachments,
                )
            )
        return replies

    @staticmethod
    def _reply_for_email(detail: dict[str, Any], reply: dict[str, Any]) -> dict[str, Any]:
        reply_for_email = dict(reply)
        reply_for_email["subject"] = detail.get("subject") or "(No subject)"
        reply_for_email["to"] = reply.get("new_to") or detail.get("to") or "Korto residents"
        return reply_for_email
