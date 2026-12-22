"""Offer only the single, still-current reminder to an open customer channel."""
from .agent.replies import standard_reminder
from .service import TERMINAL


def voice_reminder(c, blocked):
    if blocked or c.takeover or c.phase in TERMINAL or not c.reminders or not c.messages:
        return None
    if not c.timeline or c.timeline[-1]["event"] != "Reminder sent":
        return None
    last = c.messages[-1]
    if last.role != "agent" or last.at > c.timeline[-1]["at"]:
        return None
    call = dict(id=last.at, text=last.text, language=c.language)
    if last.text == standard_reminder(c.language):
        call["audio_url"] = f"/static/voice-{c.language}.wav"
    return call
