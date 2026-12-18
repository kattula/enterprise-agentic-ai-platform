import logging
import ssl
from contextvars import ContextVar
from typing import Annotated

import httpx
from pydantic import BaseModel, Field, HttpUrl, SecretStr, TypeAdapter

from ..core.identity import TenantScope
from .contracts import (
    Completion,
    ConfigurationError,
    InferenceRequest,
    PermanentError,
    ProviderTimeout,
    TransientError,
    Usage,
)

MAX_BYTES = 262144

# HTTPX info records include full URLs. Suppress only our outbound requests.
_inference_call = ContextVar("inference_call", default=False)
logging.getLogger("httpx").addFilter(lambda record: not _inference_call.get())


class _Message(BaseModel):
    content: str


class _Choice(BaseModel):
    message: _Message


class _Response(BaseModel):
    choices: Annotated[list[_Choice], Field(min_length=1, max_length=1)]
    usage: Usage | None = None


class OpenAICompatibleProvider:
    def __init__(
        self,
        base_url: str,
        api_key: SecretStr,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        try:
            url = TypeAdapter(HttpUrl).validate_python(base_url)
        except ValueError:
            raise ConfigurationError from None
        key = api_key.get_secret_value()
        if (
            url.username
            or url.password
            or url.query
            or url.fragment
            or not 0 < timeout <= 300
            or (
                key
                and (not key.isascii() or not key.isprintable() or key.strip() != key)
            )
        ):
            raise ConfigurationError
        self.url = str(url).rstrip("/") + "/chat/completions"
        self.key = api_key
        self.timeout = timeout
        self.transport = transport

    async def generate(
        self, request: InferenceRequest, model: str, context: TenantScope
    ) -> Completion:
        payload = {
            "model": model,
            "messages": [m.model_dump() for m in request.messages],
            "stream": False,
            "max_tokens": 512,
        }
        headers = {"Accept-Encoding": "identity"}
        if key := self.key.get_secret_value():
            headers["Authorization"] = f"Bearer {key}"
        token = _inference_call.set(True)
        try:
            async with (
                httpx.AsyncClient(
                    timeout=self.timeout, transport=self.transport, trust_env=False
                ) as client,
                client.stream(
                    "POST", self.url, json=payload, headers=headers
                ) as response,
            ):
                if response.status_code in {429, 502, 503, 504}:
                    raise TransientError
                if (
                    not response.is_success
                    or response.headers.get("content-encoding", "identity")
                    != "identity"
                ):
                    raise PermanentError
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > MAX_BYTES:
                        raise PermanentError
                    body.extend(chunk)
                result = _Response.model_validate_json(body)
                return Completion(
                    text=result.choices[0].message.content, usage=result.usage
                )
        except httpx.TimeoutException:
            raise ProviderTimeout from None
        except (httpx.LocalProtocolError, httpx.UnsupportedProtocol, httpx.ProxyError):
            raise PermanentError from None
        except httpx.TransportError as error:
            cause: BaseException | None = error
            while cause:
                if isinstance(cause, ssl.SSLError):
                    raise PermanentError from None
                cause = cause.__cause__
            raise TransientError from None
        except (ValueError, httpx.HTTPError, httpx.InvalidURL):
            raise PermanentError from None
        finally:
            _inference_call.reset(token)


class VLLMProvider(OpenAICompatibleProvider):
    """vLLM serves its configured model names through the same /v1 interface."""
