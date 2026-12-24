"""Capped, private audio cache. Never send transcripts or address text to Polly."""
import hashlib
import io
import os
import wave

import httpx

from .agent.replies import _COPY, _LANGS, reply
from .types import ReasonCode

# Neural speech costs $16 per million characters. A failed dispatch also consumes budget.
CHARACTER_LIMIT = 110_000
MAX_LENGTH = 280


def trusted(c, text):
    if not text or len(text) > MAX_LENGTH or (c.pending and c.pending.address):
        return False
    if c.timeline and c.timeline[-1]["event"] == "Assistant answered a question":
        return True
    if c.pending and c.pending.date and c.pending.slot:
        expected = reply(c, "confirm_reattempt").format(date=c.pending.date, slot=reply(c, c.pending.slot))
        if text == expected:
            return True
    index = _LANGS.index(c.language)
    return text == reply(c, ReasonCode(c.reason)) or any(
        text == group[index] and "{" not in text for group in _COPY.values()
    )


def wav(pcm):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        out.writeframes(pcm)
    return stream.getvalue()


def _release(db, digest):
    with db:
        db.execute("DELETE FROM kajal WHERE digest=? AND audio IS NULL", (digest,))


async def synthesize(db, c, text):
    endpoint = os.getenv("KAJAL_URL")
    key = os.getenv("KAJAL_KEY")
    if not endpoint or not key or c.language not in ("hi", "hinglish") or not trusted(c, text):
        return None
    digest = hashlib.sha256(("Kajal-hi-IN-v1:" + text).encode()).hexdigest()
    db.execute("CREATE TABLE IF NOT EXISTS kajal (digest TEXT PRIMARY KEY, chars INTEGER, audio BLOB)")
    with db:
        cached = db.execute("SELECT audio FROM kajal WHERE digest=? AND audio IS NOT NULL", (digest,)).fetchone()
        if cached:
            return cached[0]
        db.execute("DELETE FROM kajal WHERE digest=? AND audio IS NULL", (digest,))
        row = db.execute("INSERT INTO kajal(digest, chars) SELECT ?, ? WHERE "
                         "(SELECT coalesce(sum(chars),0) FROM kajal) + ? <= ?",
                         (digest, len(text), len(text), CHARACTER_LIMIT))
        if not row.rowcount:
            return None
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(endpoint, json={"text": text}, headers={
                "x-api-key": key, "accept": "audio/pcm"})
            response.raise_for_status()
    except httpx.HTTPError:
        _release(db, digest)
        return None
    pcm = response.content
    if (not response.headers.get("content-type", "").startswith("audio/pcm")
            or len(pcm) % 2 or not 1600 <= len(pcm) <= 1_600_000):
        _release(db, digest)
        return None
    audio = wav(pcm)
    with db:
        db.execute("UPDATE kajal SET audio=? WHERE digest=?", (audio, digest))
    return audio
