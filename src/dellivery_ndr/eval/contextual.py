"""Contextual multi-turn evaluation runner with simulated TMS and PII spy."""
from __future__ import annotations

import argparse
import asyncio
from collections.abc import Iterable
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from itertools import islice
import json
import math
from pathlib import Path
import sqlite3
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch

from .. import brands
from ..agent.guards import is_repeat
from ..agent.providers import select_agent
from ..brands import BrandPolicy
from ..config import config
from ..service import Desk
from ..store import Store
from ..types import Address, Customer, NdrEvent, Shipment
from .contextual_cases import CASES, ContextualCase, MONDAY
from .contextual_checks import FakeTms, SpyAgent, check_outcome, check_turn, lang_ok

__all__ = ["FakeTms", "SpyAgent", "main", "run_contextual"]


async def _run_case(case: ContextualCase, spy: SpyAgent | None) -> tuple[dict, dict]:
    shipment = Shipment(
        awb=case.awb, brand=case.brand, status="NDR",
        payment_mode=case.payment_mode, cod_amount=case.cod_amount,
    )
    tms = FakeTms(shipment)
    ndr = NdrEvent(
        case.case_id, case.awb, brand=case.brand, reason_code=case.reason_code,
        courier_remark=case.courier_remark, payment_mode=case.payment_mode, cod_amount=case.cod_amount,
        customer=Customer(case.customer_name, case.customer_phone, case.language),
        address=Address(case.address_line1, city=case.city, pincode=case.address_pincode),
        items=list(case.items),
    )
    prev_policies = dict(brands._POLICIES)
    if case.brand_policy is not None:
        brands._POLICIES[case.brand.strip().casefold()] = BrandPolicy.model_validate(case.brand_policy)
    store = Store(":memory:")
    desk = Desk(store, tms, agent=spy)
    leaks_before, calls_before = (len(spy.leaks) if spy else 0), (spy.calls if spy else 0)
    if spy:
        spy.set_forbidden((case.customer_phone, case.customer_name, case.address_line1, case.awb, *case.extra_pii))
    started = time.monotonic()
    errs, repeats, oos_ok, oos_tot, lang_ok_n, lang_tot = [], 0, 0, 0, 0, 0
    try:
        with patch("dellivery_ndr.writeback.datetime") as clock:
            clock.now.return_value = datetime.combine(MONDAY, datetime.min.time())
            c = await desk.start(ndr, "contextual-eval", shipment=shipment)
            c.slots["today"], prev_reply = MONDAY.isoformat(), ""
            for t in case.turns:
                ev_start, t_calls = len(c.timeline), (spy.calls if spy else 0)
                reply = await desk.receive(c, t.text)
                new_events = [e["event"] for e in c.timeline[ev_start:]]
                is_conv = c.phase != "confirming" or any(
                    e.startswith(("Assistant ", "Out-of-scope", "Repeated answer", "Parcel reference"))
                    for e in new_events
                )
                repeated = bool(
                    prev_reply and reply
                    and (
                        reply == prev_reply
                        or (is_conv and is_repeat([SimpleNamespace(role="agent", text=prev_reply)], reply))
                    )
                )
                repeats += int(repeated)
                t_errs = check_turn(t, c, reply, new_events, repeated, (spy.calls - t_calls) if spy else None)
                errs.extend(t_errs)
                if t.is_oos:
                    oos_tot += 1
                    oos_ok += int(not t_errs)
                if t.language:
                    lang_tot += 1
                    lang_ok_n += int(lang_ok(t.language, c.language, reply))
                prev_reply = reply or prev_reply
        case_leaks = (len(spy.leaks) - leaks_before) if spy else 0
        if case_leaks:
            errs.append(f"pii_leaks={case_leaks}")
        errs.extend(check_outcome(case, c, tms, spy, (spy.calls - calls_before) if spy else 0))
        row = {
            "id": case.case_id, "language": case.language, "passed": not errs,
            "reason": "; ".join(errs) if errs else "ok",
            "latency_ms": round((time.monotonic() - started) * 1000, 2),
            "write": tms.writes[0][0] if tms.writes else None, "pii_leaks": case_leaks,
        }
        return row, {"repeats": repeats, "oos_ok": oos_ok, "oos_tot": oos_tot, "lang_ok": lang_ok_n, "lang_tot": lang_tot}
    finally:
        brands._POLICIES = prev_policies
        store.db.close()


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


async def run_contextual(agent=None, cases: Iterable[ContextualCase] = CASES, limit: int | None = None) -> dict:
    spy = SpyAgent(agent) if agent is not None else None
    rows, latencies = [], []
    totals = {"repeats": 0, "oos_ok": 0, "oos_tot": 0, "lang_ok": 0, "lang_tot": 0}
    for case in islice(cases, limit):
        row, stats = await _run_case(case, spy)
        rows.append(row)
        latencies.append(row["latency_ms"])
        for k, v in stats.items():
            totals[k] += v
    passed, total = sum(1 for r in rows if r["passed"]), len(rows)
    return {
        "passed": passed, "total": total,
        "accuracy_pct": round(100.0 * passed / total, 1) if total else 0.0,
        "language_match_pct": round(100.0 * totals["lang_ok"] / totals["lang_tot"], 1) if totals["lang_tot"] else 100.0,
        "out_of_scope_pass": totals["oos_ok"], "out_of_scope_total": totals["oos_tot"],
        "repeat_count": totals["repeats"], "pii_leaks": len(spy.leaks) if spy else 0,
        "p50_ms": _percentile(latencies, 50), "p95_ms": _percentile(latencies, 95),
        "usage": spy.usage() if spy else {"attempts": 0, "cache_hits": 0, "failed_attempts": 0, "reported_tokens": 0},
        "estimated_usd": spy.estimated_usd() if spy else None, "cases": rows,
    }


def _print_summary(report: dict) -> None:
    for r in report["cases"]:
        print(f"{'PASS' if r['passed'] else 'FAIL':4} {r['id']:32} {r['language']:8} {r['latency_ms']:6.1f}ms {r['reason']}")
    print(
        f"Passed {report['passed']}/{report['total']} ({report['accuracy_pct']}%) | "
        f"lang={report['language_match_pct']}% | oos={report['out_of_scope_pass']}/{report['out_of_scope_total']} | "
        f"repeats={report['repeat_count']} | pii_leaks={report['pii_leaks']} | "
        f"p50={report['p50_ms']}ms p95={report['p95_ms']}ms"
    )


async def _run_cli(args) -> dict:
    cfg = replace(config.agent, llm_provider=args.provider)
    with tempfile.TemporaryDirectory() as tmpdir:
        with closing(sqlite3.connect(args.db or str(Path(tmpdir) / "contextual.sqlite3"))) as db:
            agent = select_agent(cfg, db)
            if args.provider != "offline" and agent is None:
                raise SystemExit(f"Credentials missing for provider: {args.provider}")
            try:
                return await run_contextual(agent=agent, limit=args.limit)
            finally:
                if agent is not None and hasattr(agent, "aclose"):
                    await agent.aclose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("offline", "gemini", "bedrock"), default="offline")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--db", type=str, default=None)
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    report = asyncio.run(_run_cli(args))
    _print_summary(report)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
