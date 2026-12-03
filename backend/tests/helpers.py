"""Shared fixtures and scripted adapters. Tests use fixture or scripted adapters only: no network."""

import asyncio
from typing import Any

from app.config import Settings
from app.contracts import Claim, Draft, EvidenceItem, Principal
from app.providers import FixtureAdapter, GenerationResult

KEY_ENGINEER = "test-engineer-key-0123456789abcdefghij"
KEY_OPERATOR = "test-operator-key-0123456789abcdefgh"
KEY_OTHER = "test-other-tenant-key-0123456789abcdef"

PRINCIPALS = {
    KEY_ENGINEER: Principal(tenant_id="learning-lab", caller_id="local-engineer", role="engineer"),
    KEY_OPERATOR: Principal(tenant_id="learning-lab", caller_id="local-operator", role="operator"),
    KEY_OTHER: Principal(tenant_id="other-tenant", caller_id="outsider", role="engineer"),
}

TASK = "Can a customer return an item after 30 days?"


def make_settings(database_url: str = "postgresql+asyncpg://unused") -> Settings:
    return Settings(
        database_url=database_url,
        auth_keys=dict(PRINCIPALS),
        backoff_base_seconds=0.001,
        backoff_cap_seconds=0.002,
    )


def evidence(*texts: str) -> list[EvidenceItem]:
    defaults = [
        "Items may be returned within 30 days of delivery with a receipt.",
        "Returns after 30 days are reviewed case by case.",
    ]
    items = list(texts) or defaults
    return [
        EvidenceItem(id=f"ev-{i + 1}", source=f"Policy section {i + 1}", text=t) for i, t in enumerate(items)
    ]


def run_body(**changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "tenant_id": "learning-lab",
        "caller_id": "local-engineer",
        "purpose": "Verify a refund-policy answer",
        "task": TASK,
        "evidence": [
            {
                "id": "ev-1",
                "source": "Refund policy 2.1",
                "text": "Items may be returned within 30 days of delivery with a receipt.",
            },
            {
                "id": "ev-2",
                "source": "Refund policy 2.3",
                "text": "Returns after 30 days are reviewed case by case.",
            },
        ],
        "max_rounds": 3,
        "timeout_seconds": 20,
        "token_budget": 4096,
        "max_retries": 2,
        "scenario": "none",
    }
    body.update(changes)
    return body


def good_draft() -> dict[str, Any]:
    return Draft(
        answer="Items may be returned within 30 days of delivery with a receipt.",
        claims=[Claim(text="Returns within 30 days need a receipt.", citations=["ev-1"])],
    ).model_dump()


class ScriptedAdapter(FixtureAdapter):
    """Fixture adapter with a scripted generate() so tests can drive timeouts and failures."""

    def __init__(self, generate_fn=None, critique_issues: list[str] | None = None):
        self.calls = 0
        self._generate_fn = generate_fn
        self._critique = critique_issues or []

    async def generate(self, task, evidence, feedback, round_no, scenario, attempt):
        self.calls += 1
        if self._generate_fn is None:
            return await super().generate(task, evidence, feedback, round_no, scenario, attempt)
        return await self._generate_fn(self, task, evidence, feedback, round_no, scenario, attempt)

    async def critique(self, task, draft: Draft):
        return list(self._critique), 0


async def slow_then_ok(adapter, task, ev, feedback, round_no, scenario, attempt):
    await asyncio.sleep(0.6)
    return GenerationResult(draft=good_draft(), tokens=10)


async def always_timeout(adapter, *_args):
    raise TimeoutError("scripted timeout")


async def always_bad_request(adapter, *_args):
    raise ValueError("scripted non-retryable failure")
