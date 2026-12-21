from datetime import date, datetime
from zoneinfo import ZoneInfo

from .tms.endpoints import Tms
from .tms.errors import TmsHttpError
from .types import Conversation, OutcomeAction as Action, Slot


class ExpiredDate(ValueError):
    """A previously valid choice elapsed before confirmation."""


async def serviceable(tms: Tms, pin: str, key: str) -> bool:
    if len(pin) != 6 or not pin.isascii() or not pin.isdigit():
        return False
    try:
        result = await tms.check_pincode(pin, key)
    except TmsHttpError as exc:
        if exc.status in (400, 404, 422):
            return False
        raise
    return result.get("valid", True) is True and result.get("serviceable") is True


async def write(tms: Tms, c: Conversation, key: str):
    outcome = c.pending
    awb = c.awb
    match outcome.action:
        case Action.REATTEMPT:
            target = date.fromisoformat(outcome.date)
            today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
            if not 0 <= (target - today).days <= 3 or target.weekday() == 6:
                raise ExpiredDate
            return await tms.reattempt(awb, outcome.date, Slot(outcome.slot), "Confirmed", key)
        case Action.ADDRESS_UPDATE:
            address = outcome.address
            if not (address and address.line1 and address.landmark and address.city):
                raise ValueError("Incomplete address")
            if not await serviceable(tms, address.pincode, key):
                return None
            return await tms.update_address(awb, address.to_payload(), key)
        case Action.PREPAID:
            return await tms.set_prepaid(awb, key)
        case Action.RTO:
            return await tms.mark_rto(awb, "Customer confirmed return", key)
        case Action.OPT_OUT:
            return await tms.opt_out(awb, key)
    raise ValueError("Unknown action")
