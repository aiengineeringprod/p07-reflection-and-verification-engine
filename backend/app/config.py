import json
import os
from dataclasses import dataclass, field

from .contracts import CONTRACT_VERSION, POLICY_VERSION, Principal

__all__ = ["CONTRACT_VERSION", "POLICY_VERSION", "Settings"]


@dataclass(frozen=True)
class Settings:
    """Runtime configuration. Secrets come from the environment, never from source."""

    database_url: str
    auth_keys: dict[str, Principal] = field(default_factory=dict)
    model_provider: str = "fixture"
    azure_endpoint: str = ""
    azure_deployment: str = ""
    azure_api_version: str = "2024-10-21"
    azure_api_key: str = ""
    external_evaluator_url: str = ""
    max_rounds_limit: int = 5
    stale_after_seconds: float = 150.0
    backoff_base_seconds: float = 0.2
    backoff_cap_seconds: float = 1.0

    @classmethod
    def from_env(cls) -> "Settings":
        keys = json.loads(os.environ["AUTH_KEYS"])
        if not isinstance(keys, dict) or not keys:
            raise ValueError("AUTH_KEYS must be a non-empty object")
        if any(len(key) < 32 or key.startswith("replace-") for key in keys):
            raise ValueError("Every API key must be random and at least 32 characters")
        provider = os.getenv("MODEL_PROVIDER", "fixture")
        if provider not in {"fixture", "azure_openai"}:
            raise ValueError("MODEL_PROVIDER must be fixture or azure_openai")
        return cls(
            database_url=os.environ["DATABASE_URL"],
            auth_keys={key: Principal.model_validate(value) for key, value in keys.items()},
            model_provider=provider,
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT", ""),
            azure_deployment=os.getenv("AZURE_OPENAI_DEPLOYMENT", ""),
            azure_api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21"),
            azure_api_key=os.getenv("AZURE_OPENAI_API_KEY", ""),
            external_evaluator_url=os.getenv("EXTERNAL_EVALUATOR_URL", ""),
            stale_after_seconds=float(os.getenv("STALE_AFTER_SECONDS", "150")),
        )
