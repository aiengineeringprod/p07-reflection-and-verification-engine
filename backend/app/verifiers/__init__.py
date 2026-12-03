"""Verifier registry. Order is the order of evaluation and of the UI verdict list.

Deterministic gates run first, then the model self-review, then the external evaluator. Every
verifier runs on every round so the revision history shows all verdicts, not just the first failure.
"""

from ..config import Settings
from .base import VerifyContext
from .citation import CitationVerifier
from .external import ExternalEvaluatorVerifier
from .injection import InjectionVerifier, find_injection_markers
from .policy import PolicyVerifier
from .schema import SchemaVerifier
from .self_critique import SelfCritiqueVerifier

__all__ = ["VerifyContext", "build_verifiers", "find_injection_markers"]


def build_verifiers(settings: Settings, adapter) -> list:
    return [
        SchemaVerifier(),
        CitationVerifier(),
        PolicyVerifier(),
        InjectionVerifier(),
        SelfCritiqueVerifier(adapter),
        ExternalEvaluatorVerifier(settings.external_evaluator_url),
    ]
