"""Serialize customer, operator and reminder actions for each contact."""
import asyncio
import re
import secrets
from collections import defaultdict
from datetime import datetime, timezone

from .agent.language import detect_language
from .agent.parcel import build_parcel_snapshot, parcel_stale, sync_parcel
from .agent.policy import assign_manual, handle_turn, is_stop, opening, reply
from .brands import policy_for
from .store import Store, contact_id, event, message, now, tenant
from .timeline import merge_events
from .tms.endpoints import Tms
from .tms.errors import TmsError
from .types import Conversation, NdrEvent, Outcome, OutcomeAction, Shipment
from .writeback import ExpiredDate, serviceable, write

TERMINAL = {"done", "closed", "opted_out"}
_REFRESH_RE = re.compile(r"\b(?:paid|payment|status|where(?:\s+is|\s*'s)?\s+(?:my\s+)?(?:order|parcel|shipment|delivery))\b|भुगतान|स्थिति|பணம்|நிலை", re.I)


def _suppress_opt_out(c: Conversation) -> None:
    c.phase, c.pending, c.takeover = "opted_out", None, False
    event(c, "TMS opt-out · contact suppressed")


class Desk:
    def __init__(self, store: Store, tms: Tms, key: str = "", agent=None):
        self.agent = agent
        self.store = store
        self.tms = tms
        self.keys = {tenant(key): key} if key else {}
        self.locks = defaultdict(asyncio.Lock)
        for c in store.chats.values():
            if c.phase not in TERMINAL and assign_manual(c):
                store.save(c)

    async def start(self, ndr: NdrEvent, key: str, opted_out=False, shipment=None) -> Conversation:
        opted_out = opted_out or bool(getattr(shipment, "opted_out", False))
        scope = tenant(key)
        self.keys[scope] = key
        contact = contact_id(key, ndr.customer.phone, ndr.awb)
        async with self.locks[contact]:
            existing = self.store.index.get((scope, ndr.ndr_id or ndr.awb))
            if existing:
                opt = opted_out and (existing.phase != "opted_out" or existing.contact not in self.store.blocked)
                if opt:
                    _suppress_opt_out(existing)
                if sync_parcel(existing, ndr, shipment, now()) or opt:
                    self.store.save(existing)
                return existing
            c = Conversation(
                id=secrets.token_urlsafe(24), tenant=scope, contact=contact, awb=ndr.awb,
                ndr_id=ndr.ndr_id or ndr.awb, brand=ndr.brand, reason=ndr.reason_code,
                language=detect_language("", ndr.customer.preferred_language), created_at=now(),
                slots={"city": ndr.address.city, "parcel": build_parcel_snapshot(ndr, shipment), "parcel_synced_at": now()},
            )
            merge_events(c, shipment)
            if ndr.attempted_at and not any(e["event"] == "TMS · Delivery failed" for e in c.timeline):
                c.timeline.append({"at": ndr.attempted_at, "event": f"Delivery failed · {c.reason}"})
            event(c, f"NDR received · {c.reason}")
            if opted_out or contact in self.store.blocked:
                c.phase = "opted_out"
                event(c, "Contact suppressed")
            else:
                message(c, "agent", opening(c))
            self.store.save(c)
            return c

    async def refresh_parcel(self, c: Conversation, force: bool = False) -> bool:
        if c.tenant not in self.keys or not parcel_stale(c, force):
            return False
        try:
            shipment = await self.tms.get_shipment(c.awb, self.keys[c.tenant])
        except (TmsError, ValueError, KeyError):
            return False
        if not isinstance(shipment, Shipment):
            return False
        sync_parcel(c, None, shipment, now())
        merge_events(c, shipment)
        if getattr(shipment, "opted_out", False) and (c.phase != "opted_out" or c.contact not in self.store.blocked):
            _suppress_opt_out(c)
        self.store.save(c)
        return True

    async def receive(self, c: Conversation, text: str) -> str:
        async with self.locks[c.contact]:
            if c.contact in self.store.blocked:
                return ""
            if is_stop(text):
                c.phase = "opted_out"
                c.pending = Outcome(OutcomeAction.OPT_OUT)
                c.takeover = False
                event(c, "STOP received · contact suppressed")
                message(c, "customer", text)
                self.store.save(c)
                await self.commit(c)
                return ""
            if c.phase in TERMINAL:
                return ""
            if c.takeover and c.phase == "confirming":
                c.pending = None
                c.phase = "collecting"
            if c.takeover or c.phase == "ready":
                message(c, "customer", text); self.store.save(c); return ""
            await self.refresh_parcel(c, force=bool(_REFRESH_RE.search(text)))
            if c.phase in TERMINAL or c.contact in self.store.blocked:
                return ""
            answer = await handle_turn(self.agent, c, text)
            message(c, "customer", text)
            if c.phase == "ready":
                event(c, f"Confirmed · {c.pending.action}")
                self.store.save(c)
                answer = await self.commit(c)
            elif c.phase == "confirming" and c.pending and c.pending.address:
                try:
                    if not await serviceable(self.tms, c.pending.address.pincode, self.keys[c.tenant]):
                        answer = self.reject_pin(c)
                except (TmsError, KeyError, ValueError):
                    c.takeover, c.phase = True, "collecting"
                    event(c, "Pincode lookup failed · ops needed")
                    answer = reply(c, "error")
            if c.phase == "closed":
                c.resolved_at = now()
            message(c, "agent", answer)
            self.store.save(c)
            return answer

    def reject_pin(self, c: Conversation) -> str:
        c.pending.address.pincode = ""
        c.phase = "collecting"
        event(c, "Pincode rejected")
        return reply(c, "invalid_pin")

    async def commit(self, c: Conversation) -> str:
        silent = c.phase == "opted_out"
        if not policy_for(c.brand).allows(c.pending.action):
            # A previous write may have succeeded. Preserve it for reconciliation.
            c.takeover = True
            event(c, f"Brand blocked {c.pending.action} retry · review required")
            self.store.save(c)
            return ""
        try:
            result = await write(self.tms, c, self.keys[c.tenant])
            if result is None:
                return self.reject_pin(c)
        except ExpiredDate:
            c.pending.date, c.phase, c.takeover = None, "collecting", False
            event(c, "Delivery date expired · new confirmation required")
            return reply(c, "day")
        except (TmsError, ValueError, KeyError):
            event(c, "TMS write unconfirmed · review required")
            c.takeover = not silent
            self.store.save(c)
            return "" if silent else reply(c, "error")
        shipment, replay = result
        merge_events(c, shipment)
        action = c.pending.action
        if not silent or not c.outcome:
            c.outcome = c.pending
        c.pending = None
        c.performed = True
        c.phase = "opted_out" if silent else "done"
        c.resolved_at = c.resolved_at or now()
        c.takeover = False
        event(c, f"TMS {'replayed' if replay else 'saved'} · {action}")
        self.store.save(c)
        return "" if silent else reply(c, action.value)

    async def tick(self, delay: int) -> None:
        for c in list(self.store.chats.values()):
            if c.tenant not in self.keys:
                continue
            async with self.locks[c.contact]:
                blocked = c.contact in self.store.blocked
                if c.pending and (c.phase == "opted_out" or (c.phase == "ready" and not blocked)):
                    if not c.takeover or blocked:
                        answer = await self.commit(c)
                        message(c, "agent", answer)
                        self.store.save(c)
                    continue
                if blocked or c.takeover or c.phase in TERMINAL or not c.messages:
                    continue
                # Resuming an idle chat gives the customer a fresh response window.
                since = c.messages[-1].at
                if c.timeline and c.timeline[-1]["event"] == "Ops · resume":
                    since = max(since, c.timeline[-1]["at"])
                elapsed = datetime.now(timezone.utc) - datetime.fromisoformat(since)
                if elapsed.total_seconds() < delay:
                    continue
                if c.reminders:
                    c.takeover = True
                    event(c, "No reply · assigned to ops")
                else:
                    c.reminders = 1
                    message(c, "agent", reply(c, "reminder"))
                    event(c, "Reminder sent")
                self.store.save(c)
