import httpx
from fastapi.testclient import TestClient

from dellivery_ndr.config import Config, TmsConfig
from dellivery_ndr.main import create_app
from dellivery_ndr.tms.client import TmsClient
from dellivery_ndr.tms.endpoints import Tms

AUTH = ("desk", "secret")


def test_ops_parcel_summary_and_detail_exclude_pii(tmp_path):
    def handle(request):
        if request.url.path == "/v1/ndr":
            return httpx.Response(200, json={"data": [{
                "awb": "DLV9994821", "ndr_id": "NDR4821", "brand": "Wakefit",
                "reason_code": "ADDRESS_ISSUE", "attempt_no": 2,
                "courier_remark": "Called Riya Sen at 9876543210 near 42 Park Rd 411001",
                "payment_mode": "COD", "cod_amount": 399,
                "items": [{"name": "Kurta", "qty": 1}],
                "customer": {"name": "Riya Sen", "phone": "9876543210"},
                "address": {"line1": "42 Park Rd", "city": "Pune", "pincode": "411001"},
            }]})
        if request.url.path.startswith("/v1/shipments/"):
            return httpx.Response(200, json={
                "awb": "DLV9994821", "status": "NDR", "payment_mode": "COD", "cod_amount": 399,
                "next_attempt": {"date": "2026-12-24", "slot": "morning"}, "opted_out": False,
            })
        return httpx.Response(200, json={"opted_out": False})

    cfg = Config(database=str(tmp_path / "ops.sqlite3"), eval_hooks=True,
                 ops_password=AUTH[1], tms=TmsConfig(default_key=""))
    client = TmsClient(cfg.tms)
    client._client = httpx.AsyncClient(base_url="https://mock", transport=httpx.MockTransport(handle))
    with TestClient(create_app(cfg, Tms(client))) as api:
        cid = api.post("/api/eval/conversations", json={"awb": "DLV9994821", "tms_api_key": "fake-key"}).json()["conversation_id"]
        c = api.app.state.desk.store.chats[cid]
        c.slots["parcel"]["phone"] = "9876543210"
        c.slots["parcel"]["line1"] = "42 Park Rd"
        c.slots["parcel"]["pincode"] = "411001"
        c.slots["parcel"]["awb"] = "DLV9994821"
        c.slots["parcel"]["name"] = "Riya Sen"

        listed = api.get("/api/conversations", auth=AUTH).json()[0]
        assert listed["parcel"] == {"items_summary": "1x Kurta", "cod_amount": 399, "payment_mode": "COD"}

        detail = api.get(f"/api/conversations/{cid}", auth=AUTH).json()
        parcel = detail["parcel"]
        assert parcel["items"] == ["1x Kurta"]
        assert parcel["cod_amount"] == 399
        assert parcel["payment_mode"] == "COD"
        assert parcel["attempt_no"] == 2
        assert parcel["city"] == "Pune"
        assert parcel["awb_last4"] == "4821"
        assert parcel["next_attempt"] == {"date": "2026-12-24", "slot": "morning"}
        assert "Riya" not in (parcel["courier_remark"] or "")
        assert "9876543210" not in (parcel["courier_remark"] or "")
        for forbidden in ("phone", "name", "line1", "pincode", "awb", "customer"):
            assert forbidden not in parcel
        serialized = str(parcel)
        for pii in ("Riya Sen", "9876543210", "42 Park Rd", "411001", "DLV9994821"):
            assert pii not in serialized

        html = api.get("/").text
        for marker in ('id="parcel-card"', 'id="tab-ops"', 'id="tab-customer"', 'id="customer-frame"', 'id="copy-link"'):
            assert marker in html
