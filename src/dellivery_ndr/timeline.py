"""Merge shipment history without importing TMS free-text details or message bodies."""
import re
from datetime import datetime, timezone

from .types import Shipment


def merge_events(c, shipment):
    if not isinstance(shipment, Shipment) or not isinstance(shipment.timeline, list):
        return
    for row in shipment.timeline:
        if not isinstance(row, dict):
            continue
        name = row.get("event")
        if not isinstance(name, str) or not re.fullmatch("[A-Z_]{2,64}", name):
            continue
        try:
            stamp = datetime.fromisoformat(row["at"])
            if stamp.tzinfo is None:
                continue
            at = stamp.astimezone(timezone.utc).isoformat()
        except (KeyError, ValueError, TypeError, OverflowError):
            continue
        item = dict(at=at, event="TMS · " + name.replace("_", " ").capitalize())
        if item not in c.timeline:
            c.timeline.append(item)


def history(chats, selected):
    roles = {"customer": "Customer replied", "agent": "Assistant message", "ops": "Desk message"}
    entries = {}
    for c in chats:
        if (c.tenant, c.awb) != (selected.tenant, selected.awb):
            continue
        for item in c.timeline:
            entries[item["at"], item["event"]] = item
        for msg in c.messages:
            label = roles[msg.role]
            entries[msg.at, label] = dict(at=msg.at, event=label)
    return sorted(entries.values(), key=lambda item: item["at"])
