import json
import wave
from hashlib import sha256
from io import BytesIO
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from dellivery_ndr.agent.replies import reply
from dellivery_ndr.config import Config, TmsConfig
from dellivery_ndr.main import create_app
from dellivery_ndr.speech import MAX_BYTES, speech
from dellivery_ndr.store import message, tenant
from dellivery_ndr.types import Conversation, Language

CID = "X" * 32
PATH = "/api/chat/" + CID
HEADERS = {"content-type": "audio/pcm"}
PCM = b"\x10\x30" * 8000


def preview(enabled=True, home="test"):
    return TestClient(create_app(Config(database=":memory:", eval_hooks=enabled,
                                       speech_home=home, tms=TmsConfig(default_key=""))))


@pytest.mark.parametrize("enabled, home", [(True, ""), (False, "test")])
def test_speech_requires_both_sandbox_and_local_runtime(enabled, home):
    with preview(enabled, home) as client:
        assert client.post(PATH + "/listen", content=PCM, headers=HEADERS).status_code == 404
        assert client.get(PATH + "/speak", params={"at": "x"}).status_code == 404


def test_synthetic_tenant_reconnects_without_bulk_polling(monkeypatch):
    poll = AsyncMock()
    monkeypatch.setattr("dellivery_ndr.main.poll", poll)
    monkeypatch.setenv("TMS_POLL", "0")
    cfg = Config(database=":memory:", eval_hooks=True, tms=TmsConfig(default_key="demo"))
    with TestClient(create_app(cfg)) as client:
        assert client.app.state.desk.keys == {tenant("demo"): "demo"}
    poll.assert_not_called()


def test_speech_is_a_draft_and_only_last_assistant_reply_can_play(monkeypatch):
    worker = AsyncMock(side_effect=[b"yes", b"yes", b"RIFF"])
    monkeypatch.setattr("dellivery_ndr.speech.speech", worker)
    with preview() as client:
        c = Conversation(CID, "synthetic")
        message(c, "agent", reply(c, "confirm_rto"))
        desk = client.app.state.desk
        client.portal.call(desk.store.save, c)
        assert client.get(PATH).json()["call_available"]
        assert client.post(PATH + "/listen", content=PCM).status_code == 415
        for invalid in (b"", bytes(10000), bytes(MAX_BYTES + 1)):
            assert client.post(PATH + "/listen", content=invalid, headers=HEADERS).is_error
        draft = client.post(PATH + "/listen", content=PCM, headers=HEADERS)
        assert draft.json() == {"text": "yes"}
        assert client.post(PATH + "/listen", content=PCM, headers=HEADERS).json() == draft.json()
        assert len(c.messages) == 1 and not c.reminders and not c.performed
        assert client.get(PATH + "/speak", params={"at": "stale"}).status_code == 409
        params = {"at": c.messages[-1].at}
        assert client.get(PATH + "/speak", params=params).content == b"RIFF"
        assert client.get(PATH + "/speak", params=params).content == b"RIFF"
        assert worker.await_args.args[-1] == c.messages[-1].text.encode()
        c.takeover = True
        assert client.post(PATH + "/listen", content=PCM, headers=HEADERS).status_code == 409
        c.takeover = False
        desk.store.blocked.add(c.contact)
        assert not client.get(PATH).json()["call_available"]
        assert client.get(PATH + "/speak", params=params).status_code == 409
        assert worker.await_count == 3


def test_personalized_address_audio_is_not_shared_or_cached(monkeypatch):
    worker = AsyncMock(side_effect=[b"first", b"second"])
    monkeypatch.setattr("dellivery_ndr.speech.speech", worker)
    with preview() as client:
        c = Conversation(CID, "synthetic")
        message(c, "agent", reply(c, "confirm_address_update").format(address="Blue House"))
        client.portal.call(client.app.state.desk.store.save, c)
        params = {"at": c.messages[-1].at}
        assert client.get(PATH + "/speak", params=params).content == b"first"
        assert client.get(PATH + "/speak", params=params).content == b"second"


@pytest.mark.parametrize("language", [Language.HI, Language.HINGLISH])
async def test_kajal_recordings_use_exact_reply_bytes(tmp_path, monkeypatch, language):
    worker = AsyncMock(return_value=b"fallback")
    monkeypatch.setattr("dellivery_ndr.speech.run_worker", worker)
    data = "नमस्ते".encode()
    folder = tmp_path / "kajal"
    folder.mkdir()
    (folder / (sha256(data).hexdigest() + ".wav")).write_bytes(b"prebuilt")
    assert await speech(tmp_path, "speak", language, data) == b"prebuilt"
    worker.assert_not_awaited()
    assert await speech(tmp_path, "speak", language, data + b"!") == b"fallback"
    assert worker.await_args.args[1][:3] == ["espeak-ng", "-v", "hi"]


async def test_tamil_piper_produces_wav_and_falls_back(tmp_path, monkeypatch):
    model = tmp_path / "tamil.onnx"
    model.touch()
    model.with_suffix(".onnx.json").write_text(json.dumps({"audio": {"sample_rate": 22050}}))
    worker = AsyncMock(side_effect=[PCM, HTTPException(503), b"fallback"])
    monkeypatch.setattr("dellivery_ndr.speech.run_worker", worker)
    data = "வணக்கம்".encode()
    sound = await speech(tmp_path, "speak", Language.TA, data)
    with wave.open(BytesIO(sound)) as wav:
        assert wav.getframerate() == 22050
        assert wav.readframes(wav.getnframes()) == PCM
    worker.assert_awaited_once_with(tmp_path, ["piper", "--model", str(model), "--output-raw"], data)
    assert await speech(tmp_path, "speak", Language.TA, data) == b"fallback"
    assert worker.await_args.args[1][:3] == ["espeak-ng", "-v", "ta"]
