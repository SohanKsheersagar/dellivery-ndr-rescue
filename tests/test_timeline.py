from dellivery_ndr.timeline import merge_events, history
from dellivery_ndr.types import Conversation, Message, Shipment


def test_combined_events_are_scoped_sorted_and_redacted():
    first = Conversation("a", "shipment", tenant="one")
    second = Conversation("b", "shipment", tenant="one")
    other = Conversation("c", "shipment", tenant="two")
    at = "2026-12-12T15:00:00Z"
    shipment = Shipment(timeline=[dict(at=at, event="DELIVERY_FAILED", detail="private"),
                                  dict(at=at, event="private 123"), {}, None])
    merge_events(first, shipment)
    merge_events(second, shipment)
    second.messages.append(Message("customer", "private", "2026-12-12T15:01:00Z"))
    other.messages.append(Message("ops", "private", at))
    events = history([second, other, first], first)
    assert [item["event"] for item in events] == ["TMS · Delivery failed", "Customer replied"]
    assert "private" not in str(events)
