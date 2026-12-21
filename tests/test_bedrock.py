import json

import httpx
import pytest

from dellivery_ndr.eval.bedrock import Bedrock, MAX_REQUESTS, MAX_TOKENS, RESERVE


async def test_cache_and_spend_cap(tmp_path):
    def respond(request):
        assert request.url.host == "bedrock-mantle.ap-south-1.api.aws"
        assert json.loads(request.content)["max_tokens"] == MAX_TOKENS
        result = dict(language="en", intent="redirect", day_offset=None, slot=None)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps(result)}}],
            "usage": {"prompt_tokens": 210, "completion_tokens": 20},
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        agent = Bedrock(client, tmp_path)
        first = await agent.run("test input", timeout=1)
        resumed = Bedrock(client, tmp_path)
        assert (await resumed.run("test input", timeout=1)).output == first.output
        assert resumed.state["attempts"] == 1 and resumed.state["input"] == 210
        assert "test input" not in (tmp_path / "usage.json").read_text()
        assert RESERVE * MAX_REQUESTS < 8
        resumed.state["attempts"] = MAX_REQUESTS
        with pytest.raises(RuntimeError, match="budget"):
            await resumed.run("new input", timeout=1)
