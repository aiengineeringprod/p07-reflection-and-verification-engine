"""Normalises model and evaluator failures into the shared taxonomy.

Messages are fixed strings. Provider exception text is never copied, because it can echo
prompts, endpoints or credentials.
"""

import asyncio

from .contracts import DomainError, ErrorCategory


class ModelFailure(Exception):
    """A normalised failure raised by an adapter, verifier or the orchestrator."""

    def __init__(self, category: ErrorCategory, code: str, message: str):
        self.category = category
        self.code = code
        self.message = message
        super().__init__(f"{category}:{code}")


def normalise_exception(exc: BaseException) -> ModelFailure:
    if isinstance(exc, ModelFailure):
        return exc
    if isinstance(exc, asyncio.TimeoutError | TimeoutError):
        return ModelFailure("dependency_timeout", "MODEL_TIMEOUT", "Model call timed out")
    return ModelFailure("internal", "INTERNAL_FAILURE", "Unexpected local failure")


__all__ = ["DomainError", "ModelFailure", "normalise_exception"]
