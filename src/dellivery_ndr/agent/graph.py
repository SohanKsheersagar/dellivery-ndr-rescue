"""pydantic_graph pipeline orchestrating a single customer turn."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re
from typing import Any, Callable

from pydantic_graph import BaseNode, End, GraphBuilder, GraphRunContext

from ..brands import policy_for
from ..pii import has_address_like_pii
from ..store import event
from ..types import Conversation, OutcomeAction, ReasonCode
from .address import split_turn
from .dialogue import conversational
from .gemini import Decision, interpret
from .intent import is_stop, safety_intent
from .language import detect_language
from .parcel import identify
from .privacy import public_message
from .replies import reply

_PIN_ONLY = re.compile(r"\d{6}")
_PLACEHOLDER_RE = re.compile(r"\[[a-z]+\]")


def _has_real_words(clean: str, minimum: int = 3) -> bool:
    words = [w for w in _PLACEHOLDER_RE.sub(" ", clean).split() if any(ch.isalnum() for ch in w)]
    return len(words) >= minimum


@dataclass
class TurnState:
    c: Conversation
    text: str
    clean: str = ""
    decision: Decision | None = None


@dataclass
class TurnDeps:
    agent: Any
    respond: Callable[[Conversation, str, Decision | None], str]
    today: Callable[[Conversation], date]
    is_yes: Callable[[str], bool]
    is_no: Callable[[str], bool]
    normalize: Callable[[str], str]
    reset: Callable[[Conversation, str], str]


@dataclass
class FastPathNode(BaseNode[TurnState, TurnDeps, str]):
    async def run(self, ctx: GraphRunContext[TurnState, TurnDeps]) -> AddressSplitNode | End[str]:
        c = ctx.state.c
        text = ctx.state.text
        normalized = ctx.deps.normalize(text)
        if is_stop(text) or ctx.deps.is_yes(normalized) or ctx.deps.is_no(normalized):
            return End(ctx.deps.respond(c, text, None))
        if c.pending and c.pending.address and _PIN_ONLY.fullmatch(normalized):
            local = Decision(language=c.language, intent="address_update")
            return End(ctx.deps.respond(c, text, local))
        if not ctx.deps.agent:
            return End(ctx.deps.respond(c, text, None))
        if guard := safety_intent(normalized):
            c.language = detect_language(text, c.language)
            return End(ctx.deps.reset(c, guard))
        return AddressSplitNode()


@dataclass
class AddressSplitNode(BaseNode[TurnState, TurnDeps, str]):
    async def run(self, ctx: GraphRunContext[TurnState, TurnDeps]) -> ScrubNode | End[str]:
        c = ctx.state.c
        address = c.pending.address if c.pending else None
        fields, question = split_turn(ctx.state.text, address, c.reason == ReasonCode.ADDRESS_ISSUE)
        if fields:
            local = Decision(language=detect_language(ctx.state.text, c.language), intent="address_update")
            next_step = ctx.deps.respond(c, fields, local)
            if not question or c.takeover:
                return End(next_step)
            # Customer has not seen the proposed address yet; a yes must not commit it.
            c.phase = "collecting"
            ctx.state.text = question
        return ScrubNode()


@dataclass
class ScrubNode(BaseNode[TurnState, TurnDeps, str]):
    async def run(self, ctx: GraphRunContext[TurnState, TurnDeps]) -> AgentNode | End[str]:
        ctx.state.clean = public_message(ctx.state.text)
        c = ctx.state.c
        if has_address_like_pii(ctx.state.text) or "[addr]" in ctx.state.clean or "[pincode]" in ctx.state.clean:
            if not policy_for(c.brand).allows(OutcomeAction.ADDRESS_UPDATE):
                return End(ctx.deps.reset(c, "redirect"))
            c.language = detect_language(ctx.state.text, c.language)
            c.pending = None
            c.phase = "collecting"
            c.slots["needs_address"] = True
            event(c, "Address input redirected to secure form")
            return End(reply(c, "secure_address"))
        if "[phone]" in ctx.state.clean and not _has_real_words(ctx.state.clean):
            return End(ctx.deps.reset(c, "redirect"))
        return AgentNode()


@dataclass
class AgentNode(BaseNode[TurnState, TurnDeps, str]):
    async def run(self, ctx: GraphRunContext[TurnState, TurnDeps]) -> GuardAndRouteNode:
        c = ctx.state.c
        ctx.state.decision = await interpret(ctx.deps.agent, c, ctx.state.clean, ctx.deps.today(c))
        return GuardAndRouteNode()


@dataclass
class GuardAndRouteNode(BaseNode[TurnState, TurnDeps, str]):
    async def run(self, ctx: GraphRunContext[TurnState, TurnDeps]) -> End[str]:
        c = ctx.state.c
        decision = ctx.state.decision
        if decision and decision.intent == "identify":
            return End(identify(c, decision.language))
        if decision and decision.intent in ("chat", "out_of_scope"):
            if answer := conversational(c, decision):
                return End(answer)
            if decision.intent == "out_of_scope":
                return End(reply(c, "out_of_scope"))
            decision = None
        if decision is None or decision.intent == "handoff":
            if decision:
                c.language = decision.language
            c.pending = None
            c.phase = "collecting"
            c.slots["needs_address"] = False
            c.takeover = True
            return End(reply(c, "handoff"))
        return End(ctx.deps.respond(c, ctx.state.text, decision))


def _build_graph():
    builder = GraphBuilder(state_type=TurnState, deps_type=TurnDeps, output_type=str)
    builder.add(builder.edge_from(builder.start_node).transform(lambda _: FastPathNode()).to(FastPathNode))
    for node in (FastPathNode, AddressSplitNode, ScrubNode, AgentNode, GuardAndRouteNode):
        builder.add(builder.node(node))
    return builder.build()


TURN_GRAPH = _build_graph()


async def run_turn(agent, c: Conversation, text: str) -> str:
    from . import policy

    deps = TurnDeps(
        agent=agent,
        respond=policy.respond,
        today=policy._today,
        is_yes=lambda s: bool(policy._YES.fullmatch(s)),
        is_no=lambda s: bool(policy._NO.fullmatch(s)),
        normalize=policy._normalize,
        reset=policy._reset,
    )
    return await TURN_GRAPH.run(state=TurnState(c=c, text=text), deps=deps)
