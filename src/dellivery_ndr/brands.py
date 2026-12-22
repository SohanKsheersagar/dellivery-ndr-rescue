"""Brand policies apply locally to both automatic and operator actions."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from .config import _env
from .types import Language, OutcomeAction as Action


class BrandPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tone: Literal["standard", "warm"] = "standard"
    languages: tuple[Language, ...] = Field(default=tuple(Language), min_length=1)
    allowed_actions: frozenset[Action] = frozenset(Action) - {Action.OPT_OUT}

    @property
    def manual_only(self) -> bool:
        return self.allowed_actions <= {Action.OPT_OUT}

    def allows(self, action: str) -> bool:
        return action == Action.OPT_OUT or action in self.allowed_actions


def load_policies() -> dict[str, BrandPolicy]:
    data = TypeAdapter(dict[str, BrandPolicy]).validate_json(_env("BRAND_POLICIES", "{}"))
    policies = {name.strip().casefold(): policy for name, policy in data.items()}
    if "" in policies or len(policies) != len(data):
        raise ValueError("BRAND_POLICIES requires distinct, non-empty brand names")
    return policies


_DEFAULT = BrandPolicy()
_POLICIES = load_policies()


def policy_for(brand: str) -> BrandPolicy:
    return _POLICIES.get((brand or "").strip().casefold(), _DEFAULT)
