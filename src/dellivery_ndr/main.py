"""One ASGI worker owns the pilot desk and its background jobs."""
import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, StringConstraints
from typing import Annotated

from . import ops, speech
from .address_form import FormError, submit_address
from .agent.gemini import provider_name, select_agent
from .agent.policy import needs_address_form
from .config import Config, config
from .service import Desk
from .store import Store, tenant
from .tms.client import TmsClient
from .tms.endpoints import Tms
from .tms.errors import TmsError
from .voice import voice_reminder

STATIC = Path(__file__).with_name("console")
logging.getLogger("httpx").setLevel(logging.WARNING)


class Start(BaseModel):
    awb: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    tms_api_key: str = Field(pattern=r"^[!-~]{1,512}$")


class Turn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class AddressFormBody(BaseModel):
    line1: str = Field(default="", max_length=300)
    landmark: str = Field(default="", max_length=300)
    city: str = Field(default="", max_length=200)
    pincode: str = Field(default="", max_length=32)


async def ingest_new(desk: Desk, key: str):
    scope = tenant(key)
    async for ndr in desk.tms.iter_ndr(api_key=key):
        if (scope, ndr.ndr_id or ndr.awb) in desk.store.index:
            continue
        try:
            shipment = await desk.tms.get_shipment(ndr.awb, key)
        except (TmsError, ValueError, KeyError):
            # Leave this NDR unseen until consent can be checked on a later poll.
            continue
        await desk.start(ndr, key, shipment.opted_out, shipment)


async def poll(desk: Desk, key: str):
    while True:
        try:
            await ingest_new(desk, key)
        except (TmsError, ValueError, KeyError):
            logging.warning("NDR poll failed, retrying next interval")
        await asyncio.sleep(60)


async def timers(desk: Desk, delay: int):
    while True:
        await desk.tick(delay)
        await asyncio.sleep(min(30, max(1, delay)))


def create_app(cfg: Config = config, tms: Tms | None = None):
    @asynccontextmanager
    async def lifespan(app):
        store = Store(cfg.database)
        agent = select_agent(cfg.agent, store.db)
        desk = Desk(store, tms or Tms(TmsClient(cfg.tms)),
                    cfg.tms.default_key, agent=agent)
        app.state.desk = desk
        jobs = [asyncio.create_task(timers(desk, cfg.agent.reminder_delay_s))]
        if cfg.tms.default_key and cfg.tms.poll_enabled:
            jobs.append(asyncio.create_task(poll(desk, cfg.tms.default_key)))
        try:
            yield
        finally:
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            await desk.tms.client.aclose()
            if hasattr(agent, "aclose"):
                await agent.aclose()
            elif hasattr(agent, "client"):
                await agent.client.aclose()
            desk.store.db.close()

    app = FastAPI(lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC))

    @app.middleware("http")
    async def private(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Invalid input"}, status_code=422)

    @app.exception_handler(TmsError)
    async def unavailable(request, exc):
        return JSONResponse({"detail": "TMS request failed"}, status_code=502)

    @app.get("/healthz")
    async def healthz():
        agent = app.state.desk.agent
        return {"ok": True, "provider": provider_name(agent) if agent else "Offline"}

    @app.get("/")
    async def home():
        return FileResponse(STATIC / "index.html")

    @app.get("/chat")
    async def chat():
        return FileResponse(STATIC / "chat.html")

    def find(id: str):
        c = app.state.desk.store.chats.get(id)
        if c is None:
            raise HTTPException(404)
        return c

    simulate = bool(cfg.eval_hooks and cfg.speech_home)
    if simulate:
        app.include_router(speech.routes(lambda: app.state.desk, find, cfg.speech_home))

    @app.get("/api/chat/{id}")
    async def history(id: str):
        c = find(id)
        blocked = c.contact in app.state.desk.store.blocked
        return dict(
            messages=[asdict(m) for m in c.messages], phase=c.phase, takeover=c.takeover,
            needs_address=needs_address_form(c, blocked), city_hint=str(c.slots.get("city") or ""),
            call_available=simulate and speech.eligible(app.state.desk, c),
            blocked=blocked, voice_reminder=voice_reminder(c, blocked),
        )

    @app.post("/api/chat/{id}/messages")
    async def send(id: str, turn: Turn):
        answer = await app.state.desk.receive(find(id), turn.text)
        return {"messages": [{"text": answer}] if answer else []}

    @app.post("/api/chat/{id}/address")
    async def submit_address_form(id: str, body: AddressFormBody):
        c = find(id)
        try:
            answer = await submit_address(app.state.desk, c, body.line1, body.landmark, body.city, body.pincode)
        except FormError as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status)
        return {"messages": [{"text": answer}], "needs_address": False, "phase": c.phase}

    if cfg.eval_hooks:
        @app.post("/api/eval/conversations")
        async def start(body: Start):
            desk = app.state.desk
            key = body.tms_api_key
            ndr = await desk.tms.get_ndr(body.awb, key)
            if not ndr or ndr.awb != body.awb:
                raise HTTPException(404, "NDR not found")
            shipment = await desk.tms.get_shipment(body.awb, key)
            c = await desk.start(ndr, key, shipment.opted_out, shipment)
            messages = [] if c.contact in desk.store.blocked else [{"text": c.messages[0].text}]
            return {"conversation_id": c.id, "messages": messages}

        app.post("/api/eval/conversations/{id}/messages")(send)

    app.include_router(ops.routes(lambda: app.state.desk, cfg.ops_password, cfg.contact_cost, cfg.usd_inr, simulate, eval_hooks=cfg.eval_hooks))
    return app


app = create_app()


def run():
    uvicorn.run(app, host="0.0.0.0", port=config.port, access_log=False)


if __name__ == "__main__":
    run()
