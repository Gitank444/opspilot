"""Creates live providers from settings and reports whether they are ready."""

import httpx
from pydantic import BaseModel

from opspilot.config import ProviderName, Settings
from opspilot.providers.base import ModelProvider, ProviderError
from opspilot.providers.ollama import OllamaProvider


class ProviderStatus(BaseModel):
    name: ProviderName
    model: str
    live: bool
    ready: bool
    detail: str


def build_live_provider(settings: Settings, name: ProviderName) -> ModelProvider:
    if settings.public_demo:
        raise ProviderError("Live models are switched off in the public demo.")
    if name == "ollama":
        return OllamaProvider(
            settings.ollama_url,
            settings.ollama_model,
            settings.ollama_num_ctx,
            settings.model_timeout_s,
        )
    if name == "anthropic":
        if not settings.has_anthropic_key or settings.anthropic_api_key is None:
            raise ProviderError("ANTHROPIC_API_KEY is not set in .env.")
        # Imported here because the SDK is slow to load and the public demo never needs it.
        from opspilot.providers.anthropic_provider import AnthropicProvider

        return AnthropicProvider(
            settings.anthropic_api_key.get_secret_value(),
            settings.anthropic_model,
            settings.anthropic_effort,
            settings.model_timeout_s,
        )
    raise ProviderError("Replay is not a live provider.")


def provider_status(settings: Settings, name: ProviderName) -> ProviderStatus:
    if name == "replay":
        return ProviderStatus(
            name=name,
            model="scripted",
            live=False,
            ready=True,
            detail="Scripted playback. No model is called.",
        )
    if name == "anthropic":
        ready = settings.has_anthropic_key
        detail = "API key found." if ready else "Set ANTHROPIC_API_KEY in .env."
        return ProviderStatus(
            name=name, model=settings.anthropic_model, live=True, ready=ready, detail=detail
        )
    model = settings.ollama_model
    try:
        response = httpx.get(f"{settings.ollama_url.rstrip('/')}/api/tags", timeout=2.0)
        response.raise_for_status()
        installed = {m["name"] for m in response.json().get("models", [])}
    except (httpx.HTTPError, KeyError, ValueError):
        ready, detail = False, "Ollama is not running. Start it with: ollama serve"
    else:
        ready = model in installed or f"{model}:latest" in installed
        detail = "Model installed." if ready else f"Run: ollama pull {model}"
    return ProviderStatus(name=name, model=model, live=True, ready=ready, detail=detail)
