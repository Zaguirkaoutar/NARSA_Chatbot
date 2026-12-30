"""Optional provider-agnostic LLM answer generation over validated passages."""

from .generator import (
    AnswerGenerator,
    GeneratedAnswer,
    GenerationError,
    OpenAICompatibleGenerator,
    PassageReference,
    build_generator,
)

__all__ = [
    "AnswerGenerator",
    "GeneratedAnswer",
    "GenerationError",
    "OpenAICompatibleGenerator",
    "PassageReference",
    "build_generator",
]
