"""Provider-agnostic LLM + embedding factory.

TEACHING POINT: agents never import a vendor SDK. They call `get_llm()` and
`get_embedding_model()`. Switching from OpenAI to Claude, Gemini, Groq,
OpenRouter, an OpenAI-compatible gateway, or the Euron Euri gateway is a
configuration change, not a code change.

The `fake` provider is a deterministic offline model. It lets tests, CI and
`DEMO_MODE` run the full LangGraph workflows with no API key. Its answers are
intentionally simple; use a real provider for real quality.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from enum import Enum
from functools import lru_cache
from typing import Any, Literal, get_args, get_origin

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel

from app.core.config import settings

logger = logging.getLogger(__name__)

# Default models per provider. Override with LLM_MODEL.
DEFAULT_MODELS: dict[str, str] = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-sonnet-5",
    "gemini": "gemini-2.5-flash",
    "openrouter": "openai/gpt-4o-mini",
    "groq": "llama-3.3-70b-versatile",
    "openai_compatible": "gpt-4o-mini",
    "euri": "gpt-4.1-mini",
    "fake": "fake-chat",
}

DEFAULT_EMBEDDING_MODELS: dict[str, str] = {
    "openai": "text-embedding-3-small",
    "gemini": "models/text-embedding-004",
    "openrouter": "openai/text-embedding-3-small",
    "openai_compatible": "text-embedding-3-small",
    "euri": "text-embedding-3-small",
    "fake": "fake-embed",
}

# Rough public list prices (USD per 1M tokens) used for *estimated* cost telemetry only.
# PRODUCTION EXTENSION: load from a config file / pricing API instead of hard-coding.
PRICE_PER_1M_TOKENS: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1-mini": (0.40, 1.60),
    "claude-sonnet-5": (3.00, 15.00),
    "gemini-2.5-flash": (0.30, 2.50),
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "fake-chat": (0.0, 0.0),
}


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    inp, out = PRICE_PER_1M_TOKENS.get(model, (0.0, 0.0))
    return round((prompt_tokens * inp + completion_tokens * out) / 1_000_000, 6)


# --------------------------------------------------------------------------- #
# Fake (offline) chat model
# --------------------------------------------------------------------------- #
def _text_of(messages: list[BaseMessage]) -> str:
    return "\n".join(str(m.content) for m in messages if isinstance(m, (HumanMessage, SystemMessage)))


def _tokens(name: str) -> list[str]:
    return [t for t in re.split(r"[_\-\s/]+", str(name).lower()) if len(t) > 2]


def _pick_option(options: list[Any], text: str) -> Any:
    """Choose the option whose words appear in the prompt, else the first one."""
    lowered = text.lower()
    best, best_score = options[0], 0
    for opt in options:
        value = opt.value if isinstance(opt, Enum) else opt
        score = sum(1 for tok in _tokens(value) if tok in lowered)
        if score > best_score:
            best, best_score = opt, score
    return best


RISK_WORDS = ("refund", "delete", "security", "legal", "breach", "dispute", "outage", "data loss", "lawsuit")


def _fake_value(annotation: Any, name: str, text: str, depth: int = 0) -> Any:  # noqa: C901
    """Build a plausible value for a Pydantic field from its type annotation."""
    origin = get_origin(annotation)
    args = get_args(annotation)

    if origin is Literal:
        return _pick_option(list(args), text)
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return _pick_option(list(annotation), text)
    if origin in (list, set, tuple):
        inner = args[0] if args else str
        if depth > 2:
            return []
        if isinstance(inner, type) and issubclass(inner, BaseModel):
            return [build_fake_instance(inner, text, depth + 1)]
        if inner is str:
            pretty = name.replace("_", " ")
            return [f"Demo {pretty} item 1", f"Demo {pretty} item 2"]
        return []
    if origin is dict:
        return {}
    if origin is not None and type(None) in args:  # Optional[X] / X | None
        non_none = [a for a in args if a is not type(None)]
        return _fake_value(non_none[0], name, text, depth) if non_none else None
    if annotation is bool:
        lowered = text.lower()
        risky = any(w in lowered for w in RISK_WORDS)
        sensitive_field = any(
            k in name for k in ("escalat", "approval", "risk", "required", "needs", "human")
        )
        return risky if sensitive_field else False
    if annotation is int:
        return 1
    if annotation is float:
        return 0.75
    if annotation is str:
        return _fake_text(name, text)
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return build_fake_instance(annotation, text, depth + 1)
    return None


def _fake_text(name: str, text: str) -> str:
    """Return short deterministic prose based on the field name and the prompt."""
    snippet = re.sub(r"\s+", " ", text.strip())[-400:]
    lower = name.lower()
    if any(k in lower for k in ("response", "reply", "message", "email", "draft", "body")):
        return (
            "Thank you for contacting us. I've reviewed your request together with our documentation "
            "and your account details. Here is what we found and the recommended next steps. "
            "(Offline demo response - configure a real LLM provider for production-quality text.)"
        )
    if any(k in lower for k in ("summary", "diagnosis", "reason", "rationale", "explanation", "analysis")):
        return f"Demo {lower.replace('_', ' ')}: based on the provided context - {snippet[:160]}"
    if "title" in lower or "name" in lower or "subject" in lower:
        return f"Demo {lower.replace('_', ' ')}"
    if "query" in lower or "question" in lower:
        return snippet[:120] or "demo query"
    if "sql" in lower or "cypher" in lower:
        return ""
    return f"Demo {lower.replace('_', ' ')}"


def build_fake_instance(schema: type[BaseModel], text: str, depth: int = 0) -> BaseModel:
    """Construct a valid instance of `schema` using heuristics over the prompt."""
    values: dict[str, Any] = {}
    for field_name, field in schema.model_fields.items():
        if not field.is_required() and field.default_factory is not None:
            values[field_name] = field.default_factory()  # type: ignore[call-arg]
            continue
        if not field.is_required() and field.default is not None:
            values[field_name] = field.default
            continue
        values[field_name] = _fake_value(field.annotation, field_name, text, depth)
    return schema.model_validate(values)


class FakeChatModel(BaseChatModel):
    """Deterministic chat model for offline demos and tests."""

    model_name: str = "fake-chat"

    @property
    def _llm_type(self) -> str:
        return "fake-chat"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        text = _text_of(messages)
        last_human = next((str(m.content) for m in reversed(messages) if isinstance(m, HumanMessage)), "")
        compact = re.sub(r"\s+", " ", last_human)[:240]
        content = f"Offline demo answer. I reviewed the request and available context. Key request: {compact}"
        prompt_tokens = max(1, len(text) // 4)
        completion_tokens = max(1, len(content) // 4)
        msg = AIMessage(
            content=content,
            usage_metadata={
                "input_tokens": prompt_tokens,
                "output_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
            response_metadata={"model_name": self.model_name},
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])

    def bind_tools(self, tools: Any, **kwargs: Any) -> Runnable:  # type: ignore[override]
        # TEACHING POINT: the fake model never calls tools on its own; the graphs
        # call tools explicitly so behaviour stays deterministic offline.
        return self

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Runnable:  # type: ignore[override]
        if not (isinstance(schema, type) and issubclass(schema, BaseModel)):
            raise TypeError("FakeChatModel.with_structured_output expects a Pydantic model class")

        def _run(input_value: Any) -> BaseModel:
            if isinstance(input_value, str):
                text = input_value
            elif isinstance(input_value, list):
                text = _text_of(input_value)
            else:  # PromptValue
                text = _text_of(input_value.to_messages())
            return build_fake_instance(schema, text)

        return RunnableLambda(_run)


# --------------------------------------------------------------------------- #
# Fake (offline) embeddings
# --------------------------------------------------------------------------- #
class FakeEmbeddings(Embeddings):
    """Deterministic hashed bag-of-words embeddings.

    They are not semantic, but overlapping vocabulary produces similar vectors,
    which is enough to demonstrate retrieval offline.
    """

    def __init__(self, dimensions: int = 384) -> None:
        self.dimensions = dimensions

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dimensions
        for token in re.findall(r"[a-z0-9]+", text.lower()):
            h = int(hashlib.md5(token.encode()).hexdigest(), 16)  # noqa: S324 - not security related
            vec[h % self.dimensions] += 1.0
            vec[(h >> 8) % self.dimensions] += 0.5
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


# --------------------------------------------------------------------------- #
# Factories
# --------------------------------------------------------------------------- #
def _resolve_provider(provider: str, api_key: str) -> str:
    if provider != "fake" and not api_key and settings.demo_mode:
        logger.warning(
            "LLM_PROVIDER=%s but no API key configured; falling back to 'fake' (DEMO_MODE)", provider
        )
        return "fake"
    return provider


@lru_cache(maxsize=8)
def get_llm(temperature: float | None = None, **kwargs: Any) -> BaseChatModel:
    """Return a chat model for the configured provider."""
    provider = _resolve_provider(settings.llm_provider, settings.llm_api_key)
    model = settings.llm_model or DEFAULT_MODELS[provider]
    temp = settings.llm_temperature if temperature is None else temperature
    common: dict[str, Any] = {"temperature": temp, **kwargs}

    if provider == "fake":
        return FakeChatModel()
    if provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=model, api_key=settings.llm_api_key, base_url=settings.llm_base_url or None, **common
        )
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=model, api_key=settings.llm_api_key, max_tokens=settings.llm_max_tokens, **common
        )
    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(model=model, google_api_key=settings.llm_api_key, **common)
    if provider == "groq":
        from langchain_groq import ChatGroq

        return ChatGroq(model=model, api_key=settings.llm_api_key, **common)
    if provider in ("openrouter", "openai_compatible", "euri"):
        # TEACHING POINT: many gateways speak the OpenAI wire protocol. Only the base URL changes.
        from langchain_openai import ChatOpenAI

        base_urls = {
            "openrouter": "https://openrouter.ai/api/v1",
            "euri": "https://api.euron.one/api/v1/euri",
            "openai_compatible": settings.llm_base_url,
        }
        base_url = settings.llm_base_url or base_urls[provider]
        return ChatOpenAI(model=model, api_key=settings.llm_api_key, base_url=base_url, **common)
    raise ValueError(f"Unsupported LLM_PROVIDER: {provider}")


@lru_cache(maxsize=1)
def get_embedding_model() -> Embeddings:
    """Return an embedding model for the configured provider."""
    api_key = settings.embedding_api_key or settings.llm_api_key
    provider = _resolve_provider(settings.embedding_provider, api_key)
    model = settings.embedding_model or DEFAULT_EMBEDDING_MODELS.get(provider, "fake-embed")

    if provider == "fake":
        return FakeEmbeddings(settings.embedding_dimensions)
    if provider == "gemini":
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        return GoogleGenerativeAIEmbeddings(model=model, google_api_key=api_key)
    if provider in ("openai", "openrouter", "openai_compatible", "euri"):
        from langchain_openai import OpenAIEmbeddings

        base_urls = {
            "openai": None,
            "openrouter": "https://openrouter.ai/api/v1",
            "euri": "https://api.euron.one/api/v1/euri",
            "openai_compatible": settings.embedding_base_url or settings.llm_base_url,
        }
        base_url = settings.embedding_base_url or base_urls[provider]
        return OpenAIEmbeddings(model=model, api_key=api_key, base_url=base_url)
    raise ValueError(f"Unsupported EMBEDDING_PROVIDER: {provider} (anthropic/groq do not offer embeddings)")


def llm_info() -> dict[str, Any]:
    """Non-secret description of the configured AI providers (for /health/ready and /settings)."""
    return {
        "llm_provider": settings.llm_provider,
        "llm_model": settings.llm_model or DEFAULT_MODELS.get(settings.llm_provider),
        "embedding_provider": settings.embedding_provider,
        "embedding_model": settings.embedding_model
        or DEFAULT_EMBEDDING_MODELS.get(settings.embedding_provider),
        "api_key_configured": bool(settings.llm_api_key),
        "tracing": settings.langchain_tracing_v2,
    }


def usage_from_message(message: AIMessage) -> dict[str, Any]:
    """Extract token usage + estimated cost from a model response (for observability)."""
    usage = getattr(message, "usage_metadata", None) or {}
    meta = getattr(message, "response_metadata", None) or {}
    model = meta.get("model_name") or settings.llm_model or "unknown"
    prompt = int(usage.get("input_tokens", 0))
    completion = int(usage.get("output_tokens", 0))
    return {
        "model": model,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": prompt + completion,
        "estimated_cost_usd": estimate_cost_usd(model, prompt, completion),
    }


__all__ = [
    "FakeChatModel",
    "FakeEmbeddings",
    "build_fake_instance",
    "estimate_cost_usd",
    "get_embedding_model",
    "get_llm",
    "llm_info",
    "usage_from_message",
]
