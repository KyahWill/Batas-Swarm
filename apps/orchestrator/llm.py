import ssl
from dataclasses import dataclass
from enum import StrEnum

import httpx
import truststore
from openai import NOT_GIVEN, AsyncOpenAI

from config import Settings


class ModelTier(StrEnum):
    HIGH = "high"
    MID = "mid"
    FAST = "fast"


@dataclass
class LLMResult:
    text: str
    model_id: str
    input_tokens: int
    output_tokens: int


class QwenClient:
    """Shared Qwen Cloud client (ADR 0002 / doc 08).

    Resolves tier -> concrete model id from runtime config and reports token
    usage per call. Retries on 429/5xx with backoff are delegated to the
    OpenAI SDK's built-in retry handling.
    """

    def __init__(self, settings: Settings):
        # Verify TLS against the OS trust store instead of certifi's bundle —
        # required behind TLS-inspecting proxies (e.g. Zscaler) whose root CA
        # lives in the system keychain.
        ssl_context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        # The SDK refuses an empty api_key at construction; `configured` gates
        # real calls behind a 503 upstream, so a placeholder is safe here.
        self._client = AsyncOpenAI(
            api_key=settings.dashscope_api_key or "not-configured",
            base_url=settings.dashscope_base_url,
            timeout=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            http_client=httpx.AsyncClient(verify=ssl_context),
        )
        self._tier_map = {
            ModelTier.HIGH: settings.model_high,
            ModelTier.MID: settings.model_mid,
            ModelTier.FAST: settings.model_fast,
        }
        self.configured = bool(settings.dashscope_api_key)

    def resolve(self, tier: ModelTier) -> str:
        return self._tier_map[tier]

    async def complete(
        self,
        tier: ModelTier,
        messages: list[dict],
        json_output: bool = False,
    ) -> LLMResult:
        model_id = self.resolve(tier)
        response = await self._client.chat.completions.create(
            model=model_id,
            messages=messages,
            response_format={"type": "json_object"} if json_output else NOT_GIVEN,
        )
        usage = response.usage
        return LLMResult(
            text=response.choices[0].message.content or "",
            model_id=model_id,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
        )
