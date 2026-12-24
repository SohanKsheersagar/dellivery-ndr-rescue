"""Operator views and approved manual replies."""
import secrets
from dataclasses import asdict
from datetime import datetime
from statistics import median
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

from .agent.gemini import provider_name
from .agent.policy import opening, reply
from .brands import policy_for
from .service import TERMINAL
from .store import event, message
from .timeline import history
from .types import Conversation, OutcomeAction


class Command(BaseModel):
    action: Literal["takeover", "resume", "clarify", "opening", "handoff", "retry", "reply"] = "takeover"
    text: str | None = Field(default=None, max_length=1000)


_SAFE_PARCEL_KEYS = (
    "brand", "awb_last4", "items", "cod_amount", "payment_mode", "attempt_no",
    "attempted_date", "reason_code", "courier_remark", "city", "status", "next_attempt",
)


def safe_parcel(c: Conversation) -> dict:
    raw = c.slots.get("parcel")
    return {k: raw[k] for k in _SAFE_PARCEL_KEYS if k in raw} if isinstance(raw, dict) else {}


def parcel_summary(c: Conversation) -> dict:
    parcel = safe_parcel(c)
    items = [str(item) for item in (parcel.get("items") or []) if item]
    items_summary = ", ".join(items[:2]) + (f" +{len(items) - 2}" if len(items) > 2 else "") if items else None
    return dict(items_summary=items_summary, cod_amount=parcel.get("cod_amount"), payment_mode=parcel.get("payment_mode"))


def summary(c: Conversation):
    return dict(id=c.id, awb=c.awb, brand=c.brand, reason=c.reason, language=c.language,
                phase=c.phase, takeover=c.takeover, created_at=c.created_at,
                outcome=c.outcome.action if c.outcome else None,
                updated_at=c.messages[-1].at if c.messages else c.created_at,
                parcel=parcel_summary(c))


def metrics(chats, cost: float):
    reached = [c for c in chats if c.messages]
    resolved = [c for c in reached if c.resolved_at]
    rescued = sum(c.outcome is not None and c.outcome.action in (
        OutcomeAction.ADDRESS_UPDATE, OutcomeAction.REATTEMPT, OutcomeAction.PREPAID
    ) for c in reached)
    durations = [(datetime.fromisoformat(c.resolved_at) - datetime.fromisoformat(c.created_at))
                 .total_seconds() / 60 for c in resolved]
    return dict(contacted=len(reached), resolved=len(resolved), rescued=rescued,
                rescued_pct=round(100 * rescued / len(reached), 1) if reached else 0,
                median_minutes=round(median(durations), 1) if durations else None,
                cost_per_rescue=round(cost * len(reached) / rescued, 2) if rescued and cost else None)


def routes(get_desk, password: str, cost: float, usd_inr: float, simulate=False, eval_hooks=False):
    def auth(credentials: HTTPBasicCredentials = Depends(HTTPBasic())):
        valid = password and secrets.compare_digest(credentials.password.encode(), password.encode())
        if credentials.username != "desk" or not valid:
            raise HTTPException(401, "Ops credentials required", headers={"WWW-Authenticate": "Basic"})

    router = APIRouter(prefix="/api", dependencies=[Depends(auth)])

    def find(chat_id: str):
        chats = get_desk().store.chats
        if chat_id not in chats:
            raise HTTPException(404)
        return chats[chat_id]

    @router.get("/metrics")
    async def numbers():
        desk = get_desk()
        result = metrics(desk.store.chats.values(), cost)
        result["provider"] = provider_name(desk.agent) if desk.agent else "Offline"
        if hasattr(desk.agent, "usage"):
            result["usage"] = desk.agent.usage()
        if hasattr(desk.agent, "estimated_usd"):
            usd = desk.agent.estimated_usd()
            if not cost and usd is not None and result["rescued"]:
                result["cost_per_rescue"] = round(usd * usd_inr / result["rescued"], 6)
                result["inference_only"] = True
        return result

    @router.get("/conversations")
    async def conversations():
        store = get_desk().store
        return [dict(**summary(c), blocked=c.contact in store.blocked) for c in store.chats.values()]

    @router.get("/conversations/{chat_id}")
    async def detail(chat_id: str):
        desk = get_desk()
        c = find(chat_id)
        return {**summary(c), "parcel": safe_parcel(c), "messages": [asdict(m) for m in c.messages],
                "manual_only": policy_for(c.brand).manual_only, "simulate": simulate,
                "reset_available": bool(eval_hooks),
                "timeline": history(desk.store.chats.values(), c),
                "blocked": c.contact in desk.store.blocked}

    @router.post("/conversations/{chat_id}/reset")
    async def reset_chat(chat_id: str):
        if not eval_hooks:
            raise HTTPException(403, "Reset is enabled only in sandbox mode")
        desk = get_desk()
        c = find(chat_id)
        async with desk.locks[c.contact]:
            desk.store.blocked.discard(c.contact)
            c.phase = "collecting"
            c.takeover = False
            c.pending = None
            c.outcome = None
            c.performed = False
            c.reminders = 0
            c.resolved_at = None
            c.slots = {
                **{k: c.slots[k] for k in ("city", "parcel", "parcel_synced_at") if k in c.slots},
                "needs_address": False,
            }
            c.messages = []
            c.timeline = []
            event(c, f"NDR received · {c.reason}")
            event(c, "Conversation reset (sandbox)")
            message(c, "agent", opening(c))
            desk.store.save(c)
            return summary(c)

    @router.post("/conversations/{chat_id}/takeover")
    async def control(chat_id: str, command: Command = Command()):
        desk = get_desk()
        c = find(chat_id)
        async with desk.locks[c.contact]:
            if c.contact in desk.store.blocked or c.phase in TERMINAL:
                raise HTTPException(409, "Conversation closed")
            action = command.action
            if action in ("resume", "retry") and policy_for(c.brand).manual_only:
                raise HTTPException(409, "Brand requires ops handling")
            if action == "takeover":
                c.takeover = True
            elif not c.takeover:
                raise HTTPException(409, "Take over first")
            elif c.phase == "ready":
                if action != "retry":
                    raise HTTPException(409, "Reconcile pending write first")
                message(c, "agent", await desk.commit(c))
            elif action == "retry":
                raise HTTPException(409, "No pending write")
            elif action == "resume":
                c.takeover = False
            elif action == "reply":
                clean = (command.text or "").strip()
                if not clean:
                    raise HTTPException(422, "Reply text required")
                c.pending = None
                c.phase = "collecting"
                message(c, "ops", clean)
            else:
                c.pending = None
                c.phase = "collecting"
                message(c, "ops", opening(c) if action == "opening" else reply(c, action))
            event(c, f"Ops · {action}")
            desk.store.save(c)
            return summary(c)

    return router
