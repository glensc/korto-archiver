from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MessageRef:
    message_type: str
    id: str
