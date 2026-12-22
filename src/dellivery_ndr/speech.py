"""Local speech and bundled reply recordings for sandbox reviewers."""
import asyncio
import json
import os
import sys
import wave
from array import array
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response

from .agent.replies import _COPY, _LANGS, _WARM
from .service import TERMINAL

WORKER = str(Path(__file__).with_suffix(".cjs"))
MAX_BYTES = 16000 * 2 * 15
CACHE_ENTRIES = 16
CACHE_AUDIO_BYTES = 2 * 1024 * 1024
# Only reviewed reply copy can share synthesized audio across conversations.
CACHEABLE = {
    (language, prefix + texts[index])
    for index, language in enumerate(_LANGS)
    for key, texts in _COPY.items()
    if "{" not in texts[index]
    for prefix in ("", _WARM.get("opening" if key.isupper() else key, ("",) * 4)[index])
}


def eligible(desk, c):
    return (c.contact not in desk.store.blocked and not c.takeover
            and c.phase not in TERMINAL and c.phase != "ready")


async def speech(home, operation, language, data):
    if operation == "speak":
        if language in ("hi", "hinglish"):
            path = Path(home) / "kajal" / (sha256(data).hexdigest() + ".wav")
            try:
                audio = path.read_bytes()
                if audio:
                    return audio
            except OSError:
                pass
        elif language == "ta":
            try:
                return await piper(home, data)
            except (HTTPException, OSError, ValueError, KeyError, TypeError, wave.Error):
                pass
    if operation == "speak" and language != "en":
        args = ["espeak-ng", "-v", "hi" if language == "hinglish" else language,
                "--stdout", "--stdin"]
    else:
        args = ["node", WORKER, operation, "hi" if language == "hinglish" else language]
    return await run_worker(home, args, data)


async def piper(home, data):
    model = Path(home, "tamil.onnx").resolve()
    if not model.is_file():
        raise FileNotFoundError(model)
    rate = json.loads(model.with_suffix(".onnx.json").read_text())["audio"]["sample_rate"]
    pcm = await run_worker(home, ["piper", "--model", str(model), "--output-raw"], data)
    output = BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return output.getvalue()


async def run_worker(home, args, data):
    try:
        process = await asyncio.create_subprocess_exec(
            *args, cwd=home, env={"PATH": os.environ["PATH"], "HOME": str(home)},
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL)
        try:
            result, _ = await asyncio.wait_for(process.communicate(data), timeout=30)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
    except (OSError, TimeoutError):
        raise HTTPException(503, "Local speech is unavailable") from None
    if process.returncode or not result:
        raise HTTPException(503, "Local speech is unavailable")
    return result


def routes(get_desk, find, home):
    router = APIRouter(prefix="/api/chat/{id}")
    gate = asyncio.Lock()
    cache = {}

    async def run(c, operation, data):
        if gate.locked():
            raise HTTPException(429, "Speech is busy. Try again shortly.")
        async with gate:
            result = await speech(home, operation, c.language, data)
        if not eligible(get_desk(), c):
            raise HTTPException(409, "Call ended")
        return result

    def active(id):
        c = find(id)
        if not eligible(get_desk(), c):
            raise HTTPException(409, "Call ended")
        return c

    @router.post("/listen")
    async def listen(id: str, request: Request):
        c = active(id)
        if request.headers.get("content-type") != "audio/pcm":
            raise HTTPException(415)
        data = bytearray()
        async for part in request.stream():
            if len(data) + len(part) > MAX_BYTES:
                raise HTTPException(413)
            data.extend(part)
        if len(data) < 8000 or len(data) % 2:
            raise HTTPException(422, "Record a short phrase")
        samples = array("h", data)
        if sys.byteorder != "little":
            samples.byteswap()
        if max(map(abs, samples)) < 300:
            raise HTTPException(422, "No speech detected")
        text = (await run(c, "listen", data)).decode().strip()
        if not 0 < len(text) <= 2000:
            raise HTTPException(422, "Please repeat that")
        return {"text": text}

    @router.get("/speak")
    async def speak(id: str, at: str):
        c = active(id)
        last = c.messages[-1]
        if last.role != "agent" or last.at != at:
            raise HTTPException(409)
        key = (c.language, last.text)
        if key in cache:
            result = cache[key]
        else:
            result = await run(c, "speak", last.text.encode())
            if last is not c.messages[-1]:
                raise HTTPException(409)
            if key in CACHEABLE and len(result) <= CACHE_AUDIO_BYTES:
                if len(cache) == CACHE_ENTRIES:
                    del cache[next(iter(cache))]
                cache[key] = result
        return Response(result, media_type="audio/wav")

    return router
