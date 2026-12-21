"""Typed, idempotent TMS operations.

Every write-back carries a deterministic Idempotency-Key so retries never
double-book a re-attempt.
"""
from __future__ import annotations

from typing import Any, AsyncIterator

from ..types import NdrEvent, Shipment, Slot
from .client import TmsClient
from .idempotency import idempotency_key


class Tms:
    def __init__(self, client: TmsClient | None = None) -> None:
        self.client = client or TmsClient()

    async def list_ndr(
        self,
        status: str = "open",
        api_key: str = "",
        per_page: int = 50,
    ) -> list[NdrEvent]:
        return [ndr async for ndr in self.iter_ndr(status, api_key, per_page)]

    async def iter_ndr(
        self, status: str = "open", api_key: str = "", per_page: int = 50
    ) -> AsyncIterator[NdrEvent]:
        """Process each page immediately, even if a later page hits the rate limit."""
        page = 1
        while page:
            data = await self.client.request(
                "GET", f"/v1/ndr?status={status}&page={page}&per_page={per_page}", api_key=api_key
            )
            for row in data["data"]:
                yield NdrEvent.from_json(row)
            page = data.get("next_page")

    async def get_ndr(self, awb: str, api_key: str = "") -> NdrEvent | None:
        data = await self.client.request("GET", f"/v1/ndr?awb={awb}", api_key=api_key)
        rows = data.get("data") or []
        return NdrEvent.from_json(rows[0]) if rows else None

    async def get_shipment(self, awb: str, api_key: str = "") -> Shipment:
        return Shipment.from_json(await self.client.request("GET", f"/v1/shipments/{awb}", api_key=api_key))

    async def check_pincode(self, pincode: str, api_key: str = "") -> dict[str, Any]:
        return await self.client.request("GET", f"/v1/pincodes/{pincode}", api_key=api_key)

    async def reattempt(
        self, awb: str, date: str, slot: Slot, note: str, api_key: str = ""
    ) -> tuple[Shipment, bool]:
        body = {"date": date, "slot": str(slot), "note": note}
        data, replayed = await self.client.write(
            "POST",
            f"/v1/shipments/{awb}/reattempt",
            body,
            api_key=api_key,
            idempotency_key=idempotency_key(awb, "reattempt", body),
        )
        return Shipment.from_json(data), replayed

    async def update_address(
        self, awb: str, address: dict[str, str], api_key: str = ""
    ) -> tuple[Shipment, bool]:
        data, replayed = await self.client.write(
            "POST",
            f"/v1/shipments/{awb}/address",
            address,
            api_key=api_key,
            idempotency_key=idempotency_key(awb, "address", address),
        )
        return Shipment.from_json(data), replayed

    async def set_prepaid(self, awb: str, api_key: str = "") -> tuple[Shipment, bool]:
        body = {"mode": "prepaid"}
        data, replayed = await self.client.write(
            "POST",
            f"/v1/shipments/{awb}/payment-mode",
            body,
            api_key=api_key,
            idempotency_key=idempotency_key(awb, "payment-mode", body),
        )
        return Shipment.from_json(data), replayed

    async def mark_rto(self, awb: str, reason: str, api_key: str = "") -> tuple[Shipment, bool]:
        body = {"reason": reason}
        data, replayed = await self.client.write(
            "POST",
            f"/v1/shipments/{awb}/rto",
            body,
            api_key=api_key,
            idempotency_key=idempotency_key(awb, "rto", body),
        )
        return Shipment.from_json(data), replayed

    async def opt_out(self, awb: str, api_key: str = "") -> tuple[Shipment, bool]:
        body = {}
        data, replayed = await self.client.write(
            "POST",
            f"/v1/shipments/{awb}/opt-out",
            body,
            api_key=api_key,
            idempotency_key=idempotency_key(awb, "opt-out", body),
        )
        return Shipment.from_json(data), replayed

