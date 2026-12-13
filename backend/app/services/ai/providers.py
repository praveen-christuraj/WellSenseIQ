"""Provider-neutral model contract and server-side provider adapters.

The agent depends on :class:`LLMProvider`, not Ollama or a hosted-model SDK.
The first adapters are the existing LAN Ollama client and a private
OpenAI-compatible Chat Completions endpoint. Provider calls are synchronous,
bounded, server-to-server, and never log prompts, completions, or credentials.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import http.client
import json
import logging
import socket
import ssl
import threading
import time
from typing import Any, Protocol, Sequence
from urllib.parse import urlsplit

from app.core.config import Settings, get_settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ToolCall:
    """A provider-proposed call. It is untrusted until the registry validates it."""

    name: str
    arguments: dict[str, Any]
    call_id: str = ""


@dataclass(frozen=True)
class ProviderTool:
    """A JSON-schema tool description sent to a model, never an executable."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ProviderRequest:
    system_prompt: str
    user_prompt: str
    json_mode: bool = False
    max_tokens: int | None = None
    temperature: float | None = None
    tools: tuple[ProviderTool, ...] = ()


@dataclass(frozen=True)
class ProviderReply:
    content: str
    model: str
    provider: str
    endpoint: str
    duration_ms: int
    tool_calls: tuple[ToolCall, ...] = ()
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str = ""


@dataclass(frozen=True)
class ProviderCapabilities:
    json_mode: bool = True
    native_tools: bool = False
    model_discovery: bool = False
    streaming: bool = False


class ProviderError(RuntimeError):
    """Normalized, safe-to-display provider failure (never includes request body)."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "server_error",
        provider: str = "",
        model: str = "",
        endpoint: str = "",
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.provider = provider
        self.model = model
        self.endpoint = endpoint
        self.status_code = status_code


class LLMProvider(Protocol):
    """The narrow application-side contract shared by all model transports."""

    name: str
    capabilities: ProviderCapabilities

    def complete(self, request: ProviderRequest) -> ProviderReply: ...

    def status(self, *, probe: bool = False) -> dict[str, Any]: ...


_OPENAI_SEMAPHORES: dict[int, threading.BoundedSemaphore] = {}
_SEMAPHORE_LOCK = threading.Lock()


def _semaphore(limit: int) -> threading.BoundedSemaphore:
    key = max(1, min(int(limit), 64))
    with _SEMAPHORE_LOCK:
        return _OPENAI_SEMAPHORES.setdefault(key, threading.BoundedSemaphore(key))


def _provider_error_code(status: int) -> str:
    if status in (401, 403):
        return "auth_error"
    if status == 404:
        return "bad_endpoint"
    if status == 429:
        return "server_error"
    if status >= 500:
        return "server_error"
    return "invalid_response"


def _short_endpoint(url: str) -> str:
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or "configured endpoint"
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        port = parsed.port
        return f"{host}:{port}" if port else host
    except ValueError:
        return "configured endpoint"


def provider_model(cfg: Settings) -> str:
    """Configured model identifier for the selected adapter."""
    if cfg.ai_provider != "ollama":
        return cfg.ai_model
    return cfg.ollama_model


def provider_max_tokens(cfg: Settings) -> int:
    """Configured output budget for the selected adapter."""
    return int(cfg.ai_max_tokens if cfg.ai_provider != "ollama" else cfg.ollama_max_tokens)


def provider_endpoint(cfg: Settings) -> str:
    """Safe host-only endpoint label for the selected adapter."""
    if cfg.ai_provider == "ollama":
        return cfg.ollama_endpoint_label
    return _short_endpoint(cfg.ai_base_url) if cfg.ai_base_url else ""


def _tls_context(cfg: Settings, endpoint: str) -> ssl.SSLContext:
    ca_file = (cfg.ai_ca_cert or "").strip()
    if ca_file:
        try:
            return ssl.create_default_context(cafile=ca_file)
        except (OSError, ssl.SSLError) as exc:
            raise ProviderError(
                "AI provider TLS configuration is invalid. Check AI_CA_CERT on the API host.",
                code="misconfigured",
                provider="openai_compatible",
                model=cfg.ai_model,
                endpoint=_short_endpoint(endpoint),
            ) from exc
    return ssl.create_default_context()


def _http_json(
    cfg: Settings,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
) -> tuple[int, bytes, int, str]:
    """Make one bounded TLS-verified HTTP request against the configured host."""
    base = (cfg.ai_base_url or "").strip().rstrip("/")
    try:
        parsed = urlsplit(base)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("scheme and host required")
        host = parsed.hostname
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise ProviderError(
            "AI provider endpoint is not configured correctly. Check AI_BASE_URL and the selected provider.",
            code="misconfigured",
            provider="openai_compatible",
            model=cfg.ai_model,
        ) from exc

    base_prefix = (parsed.path or "").rstrip("/")
    full_path = f"{base_prefix}/{path.lstrip('/')}"
    headers = {
        "Accept": "application/json",
        "User-Agent": "WellSenseIQ-AIClient/1.0",
        "Connection": "close",
    }
    body = None
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if cfg.ai_api_key:
        headers["Authorization"] = f"Bearer {cfg.ai_api_key}"

    endpoint = _short_endpoint(base)
    connection: http.client.HTTPConnection
    if parsed.scheme == "https":
        connection = http.client.HTTPSConnection(
            host,
            port,
            timeout=max(1, int(cfg.ai_connect_timeout_seconds)),
            context=_tls_context(cfg, base),
        )
    else:
        connection = http.client.HTTPConnection(
            host,
            port,
            timeout=max(1, int(cfg.ai_connect_timeout_seconds)),
        )

    phase = "connect"
    started = time.monotonic()
    try:
        connection.connect()
        phase = "read"
        if connection.sock is not None:
            connection.sock.settimeout(max(1, int(cfg.ai_timeout_seconds)))
        connection.request(method, full_path, body=body, headers=headers)
        response = connection.getresponse()
        raw = response.read(2 * 1024 * 1024 + 1)
        status = int(response.status)
    except (ssl.SSLError, socket.gaierror, ConnectionRefusedError, TimeoutError, socket.timeout, OSError, http.client.HTTPException) as exc:
        name = type(exc).__name__
        if isinstance(exc, ssl.SSLError):
            code, detail = "tls_error", "TLS verification failed"
        elif isinstance(exc, socket.gaierror):
            code, detail = "dns_error", "the configured host could not be resolved"
        elif isinstance(exc, ConnectionRefusedError):
            code, detail = "connection_refused", "the configured host refused the connection"
        elif isinstance(exc, (TimeoutError, socket.timeout)):
            code, detail = "timeout", f"the provider did not answer within {cfg.ai_timeout_seconds}s"
        else:
            code, detail = "unreachable", "the configured host could not be reached"
        log.warning("AI provider %s %s failed (%s)", method, endpoint, name)
        raise ProviderError(
            f"AI provider communication error: {detail}. Verify the private endpoint, network access, and TLS configuration.",
            code=code,
            provider="openai_compatible",
            model=cfg.ai_model,
            endpoint=endpoint,
        ) from exc
    finally:
        connection.close()

    duration_ms = max(0, int((time.monotonic() - started) * 1000))
    if len(raw) > 2 * 1024 * 1024:
        raise ProviderError(
            "AI provider response exceeded the 2 MB safety limit.",
            code="invalid_response",
            provider="openai_compatible",
            model=cfg.ai_model,
            endpoint=endpoint,
            status_code=status,
        )
    return status, raw, duration_ms, endpoint


def _response_json(raw: bytes, *, model: str, endpoint: str, provider: str) -> dict[str, Any]:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProviderError(
            "AI provider returned an invalid JSON response.",
            code="invalid_response",
            provider=provider,
            model=model,
            endpoint=endpoint,
        ) from exc
    if not isinstance(value, dict):
        raise ProviderError(
            "AI provider returned an invalid response shape.",
            code="invalid_response",
            provider=provider,
            model=model,
            endpoint=endpoint,
        )
    return value


class OllamaProvider:
    """Adapter around the established Ollama transport and its hardened status probe."""

    name = "ollama"
    capabilities = ProviderCapabilities(json_mode=True, native_tools=False, model_discovery=True, streaming=False)

    def complete(self, request: ProviderRequest) -> ProviderReply:
        from app.services import ollama

        try:
            answer = ollama.chat(
                system_prompt=request.system_prompt,
                user_prompt=request.user_prompt,
                json_mode=request.json_mode,
                max_tokens=request.max_tokens,
                temperature=request.temperature,
                think=False,
            )
        except ollama.OllamaCommunicationError as exc:
            raise ProviderError(
                exc.message,
                code=exc.code,
                provider=self.name,
                model=exc.model,
                endpoint=exc.endpoint,
                status_code=exc.status_code,
            ) from exc
        return ProviderReply(
            content=answer.content,
            model=answer.model,
            provider=self.name,
            endpoint=answer.endpoint,
            duration_ms=answer.duration_ms,
        )

    def status(self, *, probe: bool = False) -> dict[str, Any]:
        from app.services import ollama

        status = ollama.check_status(probe=probe)
        return status.model_dump()


class OpenAICompatibleProvider:
    """Private OpenAI-compatible Chat Completions adapter (non-streaming)."""

    name = "openai_compatible"
    capabilities = ProviderCapabilities(json_mode=True, native_tools=True, model_discovery=True, streaming=False)

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def complete(self, request: ProviderRequest) -> ProviderReply:
        cfg = self.settings
        payload: dict[str, Any] = {
            "model": cfg.ai_model,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            "temperature": cfg.ai_temperature if request.temperature is None else request.temperature,
            "max_tokens": max(1, min(int(request.max_tokens or cfg.ai_max_tokens), int(cfg.ai_max_tokens))),
        }
        if request.json_mode:
            payload["response_format"] = {"type": "json_object"}
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": item.name,
                        "description": item.description[:800],
                        "parameters": item.parameters,
                    },
                }
                for item in request.tools[:8]
            ]
            payload["tool_choice"] = "auto"

        semaphore = _semaphore(cfg.ai_max_concurrent)
        if not semaphore.acquire(timeout=min(5.0, float(cfg.ai_connect_timeout_seconds))):
            raise ProviderError(
                "AI provider is at its configured concurrency limit. Retry shortly; the verified local result is unchanged.",
                code="server_error",
                provider=self.name,
                model=cfg.ai_model,
                endpoint=_short_endpoint(cfg.ai_base_url),
            )
        try:
            status, raw, duration_ms, endpoint = _http_json(cfg, "POST", cfg.ai_chat_path, payload)
        finally:
            semaphore.release()

        if status < 200 or status >= 300:
            raise ProviderError(
                f"AI provider returned HTTP {status}. Verify the endpoint, credentials, model ID, and server logs.",
                code=_provider_error_code(status),
                provider=self.name,
                model=cfg.ai_model,
                endpoint=endpoint,
                status_code=status,
            )
        body = _response_json(raw, model=cfg.ai_model, endpoint=endpoint, provider=self.name)
        choices = body.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ProviderError(
                "AI provider response did not contain a chat completion choice.",
                code="invalid_response",
                provider=self.name,
                model=cfg.ai_model,
                endpoint=endpoint,
                status_code=status,
            )
        message = choices[0].get("message")
        if not isinstance(message, dict):
            raise ProviderError(
                "AI provider response did not contain a chat message.",
                code="invalid_response",
                provider=self.name,
                model=cfg.ai_model,
                endpoint=endpoint,
                status_code=status,
            )
        content = message.get("content", "")
        if isinstance(content, list):
            content = "".join(
                str(part.get("text", "")) for part in content if isinstance(part, dict)
            )
        if not isinstance(content, str):
            content = ""

        proposed: list[ToolCall] = []
        raw_calls = message.get("tool_calls", [])
        if isinstance(raw_calls, list):
            for item in raw_calls[:4]:
                if not isinstance(item, dict):
                    continue
                function = item.get("function")
                if not isinstance(function, dict):
                    continue
                name = function.get("name")
                raw_arguments = function.get("arguments", "{}")
                if isinstance(raw_arguments, str):
                    try:
                        arguments = json.loads(raw_arguments)
                    except json.JSONDecodeError:
                        continue
                else:
                    arguments = raw_arguments
                if isinstance(name, str) and isinstance(arguments, dict):
                    proposed.append(ToolCall(name=name, arguments=arguments, call_id=str(item.get("id", ""))))
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        try:
            prompt_tokens = int(usage["prompt_tokens"]) if usage.get("prompt_tokens") is not None else None
        except (ValueError, TypeError):
            prompt_tokens = None
        try:
            completion_tokens = int(usage["completion_tokens"]) if usage.get("completion_tokens") is not None else None
        except (ValueError, TypeError):
            completion_tokens = None
        # Treat provider-echoed metadata as untrusted; the configured identifier
        # is bounded, validated at startup, and is the name operators selected.
        model = cfg.ai_model
        finish_reason = choices[0].get("finish_reason")
        return ProviderReply(
            content=content.strip(),
            model=model or cfg.ai_model,
            provider=self.name,
            endpoint=endpoint,
            duration_ms=duration_ms,
            tool_calls=tuple(proposed),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            finish_reason=finish_reason if isinstance(finish_reason, str) else "",
        )

    def status(self, *, probe: bool = False) -> dict[str, Any]:
        cfg = self.settings
        endpoint = _short_endpoint(cfg.ai_base_url)
        base: dict[str, Any] = {
            "enabled": bool(cfg.ai_enabled),
            "provider": self.name,
            "model": cfg.ai_model,
            "endpoint": endpoint,
            "api_path": cfg.ai_chat_path,
            "timeout_seconds": int(cfg.ai_timeout_seconds),
            "status": "configured" if cfg.ai_enabled else "disabled",
            "probed": bool(probe),
            "reachable": False,
            "model_available": None,
            "installed_models": [],
            "latency_ms": None,
            "error_code": "" if cfg.ai_enabled else "disabled",
            "message": "Private company AI is configured." if cfg.ai_enabled else "Company AI is disabled in server configuration.",
        }
        if not cfg.ai_enabled or not probe:
            return base
        try:
            status, raw, duration_ms, endpoint = _http_json(cfg, "GET", cfg.ai_models_path)
            if status < 200 or status >= 300:
                raise ProviderError(
                    f"AI provider model discovery returned HTTP {status}.",
                    code=_provider_error_code(status),
                    provider=self.name,
                    model=cfg.ai_model,
                    endpoint=endpoint,
                    status_code=status,
                )
            body = _response_json(raw, model=cfg.ai_model, endpoint=endpoint, provider=self.name)
            items = body.get("data", body.get("models", []))
            names: list[str] = []
            if isinstance(items, list):
                for item in items[:250]:
                    if isinstance(item, str):
                        name = item
                    elif isinstance(item, dict):
                        name = item.get("id") or item.get("name")
                    else:
                        continue
                    if isinstance(name, str):
                        clean_name = " ".join(name.split())[:120]
                        if clean_name and clean_name not in names:
                            names.append(clean_name)
            matched = cfg.ai_model in names if names else None
            if matched is True:
                state = "ready"
                error_code = ""
                message = f"Connected to private company AI ({duration_ms} ms) · model '{cfg.ai_model}' ready."
            elif matched is False:
                state = "error"
                error_code = "model_missing"
                message = f"Connected to private company AI, but model '{cfg.ai_model}' was not listed."
            else:
                state = "configured"
                error_code = ""
                message = (
                    "Connected to private company AI, but its model-list endpoint returned no model IDs; "
                    f"availability of '{cfg.ai_model}' could not be verified."
                )
            base.update({
                "reachable": True,
                "model_available": matched,
                "installed_models": names,
                "latency_ms": duration_ms,
                "status": state,
                "error_code": error_code,
                "message": message,
            })
        except ProviderError as exc:
            base.update({
                "status": "error",
                "reachable": False,
                "error_code": exc.code,
                "message": exc.message,
            })
        return base


def provider_enabled(cfg: Settings) -> bool:
    """Enable generic adapters via AI_ENABLED; also allow legacy OLLAMA_ENABLED for Ollama."""
    if cfg.ai_provider == "ollama":
        return bool(cfg.ai_enabled or cfg.ollama_enabled)
    return bool(cfg.ai_enabled)


def get_provider(settings: Settings | None = None) -> LLMProvider:
    cfg = settings or get_settings()
    if cfg.ai_provider == "openai_compatible":
        return OpenAICompatibleProvider(cfg)
    return OllamaProvider()


def provider_status(settings: Settings | None = None, *, probe: bool = False) -> dict[str, Any]:
    cfg = settings or get_settings()
    provider = get_provider(cfg)
    if cfg.ai_provider == "ollama" and not provider_enabled(cfg):
        result = provider.status(probe=False)
        result.update({
            "enabled": False,
            "status": "disabled",
            "probed": bool(probe),
            "reachable": False,
            "model_available": None,
            "latency_ms": None,
            "error_code": "disabled",
            "message": "Company AI is disabled in server configuration.",
        })
        return result
    if cfg.ai_provider == "openai_compatible" and not cfg.ai_enabled:
        return provider.status(probe=False)
    return provider.status(probe=probe)


def normalized_chat(
    request: ProviderRequest,
    settings: Settings | None = None,
) -> ProviderReply:
    """Single normalized entry point used by the agent and compatibility facade."""
    cfg = settings or get_settings()
    if not provider_enabled(cfg):
        raise ProviderError(
            "WellSenseIQ AI is disabled in server configuration. Deterministic workspace answers remain available.",
            code="disabled",
            provider=cfg.ai_provider,
            model=cfg.ai_model if cfg.ai_provider == "openai_compatible" else cfg.ollama_model,
        )
    return get_provider(cfg).complete(request)
