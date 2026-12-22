"""Central runtime configuration.

Every tunable is env-driven so a deployment can change behaviour without a
code change.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv(".env", interpolate=False)
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "no")


@dataclass(frozen=True)
class TmsConfig:
    base_url: str = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net")
    default_key: str = os.getenv("TMS_API_KEY", "")
    poll_enabled: bool = field(default_factory=lambda: _bool("TMS_POLL", True))
    rate_limit_per_minute: int = int(os.getenv("TMS_RATE_LIMIT", "30"))
    max_attempts: int = int(os.getenv("TMS_MAX_ATTEMPTS", "5"))
    timeout_s: float = float(os.getenv("TMS_TIMEOUT_S", "15"))


@dataclass(frozen=True)
class AgentConfig:
    gemini_api_key: str = field(default="", repr=False)
    gemini_model: str = "gemini-3.5-flash-lite"
    bedrock_token: str = field(default="", repr=False)
    aws_region: str = "ap-south-1"
    llm_provider: str = "auto"
    llm_call_limit: int = 500
    # One reminder, then hand to ops. The client was explicit: do not spam.
    reminder_delay_s: int = int(os.getenv("REMINDER_DELAY_S", "1800"))


@dataclass(frozen=True)
class Config:
    port: int = int(os.getenv("PORT", "8080"))
    eval_hooks: bool = field(default_factory=lambda: _bool("EVAL_HOOKS", False))
    speech_home: str = os.getenv("SPEECH_HOME", "")
    tms: TmsConfig = field(default_factory=TmsConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    ops_password: str = os.getenv("OPS_PASSWORD", "")
    database: str = os.getenv("DATABASE_PATH", "ndr.sqlite3")
    usd_inr: float = float(os.getenv("USD_INR", "90"))
    contact_cost: float = float(os.getenv("CONTACT_COST_INR", "0"))


def _env(name: str, default: str) -> str:
    # Docker --env-file retains surrounding quotes that python-dotenv removes.
    value = os.getenv(name, default).strip()
    if len(value) >= 2 and value[0] in {"'", '"'} and value[-1] == value[0]:
        return value[1:-1]
    return value


config = Config(agent=AgentConfig(
    bedrock_token=_env("AWS_BEARER_TOKEN_BEDROCK", ""),
    aws_region=_env("AWS_REGION", AgentConfig.aws_region),
    gemini_api_key=_env("GEMINI_API_KEY", ""),
    gemini_model=_env("GEMINI_MODEL", AgentConfig.gemini_model),
    llm_provider=_env("LLM_PROVIDER", AgentConfig.llm_provider).lower(),
    llm_call_limit=max(1, int(_env("LLM_CALL_LIMIT", str(AgentConfig.llm_call_limit)))),
))
