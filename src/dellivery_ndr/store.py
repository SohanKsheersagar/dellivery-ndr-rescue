"""Single-process pilot store. API keys stay in memory."""
import hashlib
import hmac
import os
import re
import sqlite3
from datetime import datetime, timezone

from pydantic import TypeAdapter

from .types import Conversation, Message

codec = TypeAdapter(Conversation)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def event(c: Conversation, label: str) -> None:
    c.timeline.append({"at": now(), "event": label})


def message(c: Conversation, role: str, text: str) -> None:
    if text:
        c.messages.append(Message(role, text, now()))


def tenant(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def contact_id(key: str, phone: str | None, awb: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    identity = digits[-10:] if len(digits) >= 10 else "awb/" + awb
    return hmac.digest(key.encode(), identity.encode(), "sha256").hex()


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY, data BLOB)")
        self.chats = {}
        self.index = {}
        self.blocked = set()
        for (row,) in self.db.execute("SELECT data FROM chats"):
            self.track(codec.validate_json(row))

    def track(self, c: Conversation) -> None:
        self.chats[c.id] = c
        self.index[c.tenant, c.ndr_id] = c
        if c.phase == "opted_out":
            self.blocked.add(c.contact)

    def save(self, c: Conversation) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO chats VALUES (?,?)", (c.id, codec.dump_json(c)))
        self.track(c)
