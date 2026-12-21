"""Central runtime configuration.

Every tunable is env-driven so a deployment can change behaviour without a
code change.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "no")


@dataclass(frozen=True)
class TmsConfig:
    base_url: str = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net")
    default_key: str = os.getenv("TMS_API_KEY", "")
    rate_limit_per_minute: int = int(os.getenv("TMS_RATE_LIMIT", "30"))
    max_attempts: int = int(os.getenv("TMS_MAX_ATTEMPTS", "5"))
    timeout_s: float = float(os.getenv("TMS_TIMEOUT_S", "15"))


@dataclass(frozen=True)
class AgentConfig:
    # The TMS accepts re-attempt dates from today to 3 days ahead (IST), no Sunday.
    reattempt_window_days: int = 3
    # One reminder, then hand to ops. The client was explicit: do not spam.
    reminder_delay_s: int = int(os.getenv("REMINDER_DELAY_S", "1800"))


@dataclass(frozen=True)
class LlmConfig:
    api_key: str = os.getenv("OPENAI_API_KEY", "") or os.getenv("LLM_API_KEY", "")
    model: str = os.getenv("LLM_MODEL", "gpt-4o-mini")
    base_url: str = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    enabled: bool = field(default_factory=lambda: bool(os.getenv("OPENAI_API_KEY")))


@dataclass(frozen=True)
class Config:
    port: int = int(os.getenv("PORT", "8080"))
    eval_hooks: bool = field(default_factory=lambda: _bool("EVAL_HOOKS", True))
    tms: TmsConfig = field(default_factory=TmsConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    llm: LlmConfig = field(default_factory=LlmConfig)


config = Config()

