"""Configurable OpenAI-compatible LLM provider abstraction."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, AsyncIterator

import httpx

from backend.config import get_settings

logger = logging.getLogger("memoryguard.agent.llm")


class LLMConfigurationError(RuntimeError):
    """Raised when LLM API credentials or endpoint configuration are missing."""


class LLMProviderError(RuntimeError):
    """Raised when the configured LLM provider fails or returns an invalid response."""


@dataclass
class LLMResponse:
    """Standardized LLM completion result."""

    content: str
    model: str
    provider: str
    is_dev_mode: bool = False
    usage: dict[str, Any] | None = None


class LLMService:
    """Provider-agnostic OpenAI-compatible LLM client driven by environment configuration."""

    def __init__(self) -> None:
        self.settings = get_settings()

    def is_configured(self) -> bool:
        provider = self.settings.llm_provider.lower()
        if provider == "ollama":
            return bool(self.settings.llm_base_url and self.settings.llm_model)
        return bool(self.settings.llm_api_key and self.settings.llm_base_url and self.settings.llm_model)

    def _build_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.settings.llm_api_key:
            headers["Authorization"] = f"Bearer {self.settings.llm_api_key}"
        return headers

    def _chat_completions_url(self) -> str:
        provider = self.settings.llm_provider.lower().strip()
        base = self.settings.llm_base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        if provider == "gemini" and ("api.openai.com" in base or not base):
            return "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
        if provider == "groq" and ("api.openai.com" in base or not base):
            return "https://api.groq.com/openai/v1/chat/completions"
        if provider == "ollama" and not base.endswith("/v1"):
            return f"{base}/v1/chat/completions"
        return f"{base}/chat/completions"

    @staticmethod
    def _format_mss_response(mss_analysis: dict[str, Any], mss_definition: str) -> list[str]:
        lines: list[str] = [
            "### Memory Sensitivity Score (MSS) Analysis",
            mss_definition,
            "",
        ]
        if mss_analysis.get("has_document") is False and mss_analysis.get("source") != "user_text":
            lines.append(
                "**Document Analysis Status**: No uploaded healthcare document was found for your account to score. "
                "Upload a PDF, JPG, or PNG in **Medical Documents** (or ask to score a specific text snippet) "
                "to compute a live MSS breakdown."
            )
            return lines

        if mss_analysis.get("has_document") and not mss_analysis.get("extraction_available"):
            lines.append(
                f"**Document**: {mss_analysis.get('document_name')} ({mss_analysis.get('document_type')})\n"
                f"**Status**: {mss_analysis.get('message')}"
            )
            return lines

        if mss_analysis.get("document_name"):
            lines.append(
                f"**Analyzed Document**: `{mss_analysis['document_name']}` "
                f"({mss_analysis.get('document_type', 'document')})"
            )

        categories = mss_analysis.get("detected_entity_categories") or []
        entities = mss_analysis.get("detected_entities") or []
        lines.append(
            f"- **Detected Entity Categories**: {', '.join(categories) if categories else 'None detected'}"
        )
        if entities:
            ent_summary = ", ".join(
                f"{e['entity_type']} (confidence: {e['confidence']})" for e in entities
            )
            lines.append(f"- **Detected Entity Types & Confidence**: {ent_summary}")
        else:
            lines.append("- **Detected Entity Types & Confidence**: None detected")

        lines.extend(
            [
                f"- **MSS Score**: {mss_analysis.get('mss_score')} / 10",
                f"- **Sensitivity Classification**: {mss_analysis.get('sensitivity_classification')}",
                f"- **Policy Action**: `{mss_analysis.get('policy_action')}`",
                f"- **Explainable Reason**: {mss_analysis.get('explainable_reason')}",
                f"- **Eligible for Long-Term Memory**: {'Yes' if mss_analysis.get('eligible_for_long_term_memory') else 'No'} "
                f"({mss_analysis.get('memory_eligibility_reason')})",
            ]
        )
        return lines

    def _dev_fallback_response(self, messages: list[dict[str, str]], context_snapshot: dict[str, Any]) -> LLMResponse:
        """Explicitly labeled development-mode response when LLM_DEV_MODE=true and no API key is set."""
        intent = context_snapshot.get("request_type", "general")
        lines = [
            "> **Development Mode Notice (`LLM_DEV_MODE=true`)**: No external `LLM_API_KEY` is configured. "
            "The response below is assembled directly from MemoryGuard's live services and your authorized database context.\n"
        ]

        if intent == "mss_analysis":
            mss_analysis = context_snapshot.get("mss_analysis", {})
            mss_def = context_snapshot.get("mss_definition", "")
            lines.extend(self._format_mss_response(mss_analysis, mss_def))

        elif intent == "memory_recall":
            memories = context_snapshot.get("memories", [])
            if memories:
                lines.append("Based on MemoryGuard's authorized retrieval, here are your permitted memories:")
                for mem in memories:
                    lines.append(f"- **{mem['category']}**: {mem['content']}")
            else:
                lines.append("No permitted long-term memories are currently available for retrieval.")

        elif intent == "document_summary":
            docs = context_snapshot.get("documents", [])
            if docs:
                lines.append("**Authorized Document Summaries**:")
                for d in docs[:3]:
                    lines.append(
                        f"- **{d['original_filename']}** ({d.get('classification_label') or d['document_type']}): "
                        f"{d.get('excerpt') or d.get('redacted_summary') or 'Processed.'}"
                    )
                lines.append(
                    "\n*Note: Document summaries are informational only and do not constitute professional medical advice.*"
                )
            else:
                lines.append("No uploaded medical documents were found in your account.")

        elif intent == "privacy_explanation":
            lines.append(context_snapshot.get("privacy_overview", ""))

        else:
            user_msg = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "").strip()
            lower_msg = user_msg.lower().rstrip("?.! ")
            user_name = context_snapshot.get("user_name") or "there"
            if lower_msg in {"hi", "hii", "hello", "helo", "hey", "good morning", "good afternoon", "good evening"}:
                lines.append(
                    f"Hello {user_name}! I'm running in offline **Development Mode** right now "
                    "(because no external `LLM_API_KEY` is configured in `.env`).\n\n"
                    "Try asking me:\n"
                    "- *\"Summarize my uploaded medical report.\"*\n"
                    "- *\"What is the Memory Sensitivity Score?\"*\n"
                    "- *\"What do you remember about me?\"*\n"
                    "- *\"How does MemoryGuard protect my privacy?\"*"
                )
            elif lower_msg in {"thanks", "thank you", "ok", "okay", "bye", "goodbye"}:
                lines.append(f"You're welcome, {user_name}! Let me know whenever you need help with your documents, memories, or privacy settings.")
            else:
                lines.append(
                    f"I received your message: *\"{user_msg[:120]}\"*.\n\n"
                    "In offline **Development Mode** (`LLM_DEV_MODE=true`), free-form chat relies on rule-based responses. "
                    "To enable full conversational AI, configure an external LLM provider or Ollama in `memoryguard/.env`."
                )

        return LLMResponse(
            content="\n".join(lines),
            model="dev-mode-grounded-fallback",
            provider="dev_mode",
            is_dev_mode=True,
        )

    async def generate(
        self,
        messages: list[dict[str, str]],
        context_snapshot: dict[str, Any] | None = None,
    ) -> LLMResponse:
        """Generate a completion using the configured OpenAI-compatible provider."""
        if not self.is_configured():
            if self.settings.llm_dev_mode:
                return self._dev_fallback_response(messages, context_snapshot or {})
            raise LLMConfigurationError(
                "LLM credentials are not configured. Set LLM_API_KEY, LLM_BASE_URL, and LLM_MODEL in .env "
                "(or enable LLM_DEV_MODE=true for offline local testing)."
            )

        payload = {
            "model": self.settings.llm_model,
            "messages": messages,
            "temperature": self.settings.llm_temperature,
        }

        url = self._chat_completions_url()
        try:
            async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
                resp = await client.post(url, headers=self._build_headers(), json=payload)
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:300] if exc.response is not None else str(exc)
            logger.error("LLM HTTP error %s: %s", exc.response.status_code if exc.response else "?", detail)
            raise LLMProviderError(f"LLM provider returned HTTP error: {detail}") from exc
        except Exception as exc:
            logger.error("LLM request failed: %s", exc)
            raise LLMProviderError(f"Failed to contact LLM provider: {exc}") from exc

        choices = data.get("choices") or []
        if not choices or not choices[0].get("message", {}).get("content"):
            raise LLMProviderError("LLM provider returned an empty completion response.")

        return LLMResponse(
            content=choices[0]["message"]["content"],
            model=data.get("model", self.settings.llm_model),
            provider=self.settings.llm_provider,
            is_dev_mode=False,
            usage=data.get("usage"),
        )

    async def stream_generate(
        self,
        messages: list[dict[str, str]],
        context_snapshot: dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        """Yield text chunks from a streaming OpenAI-compatible response."""
        if not self.is_configured():
            if self.settings.llm_dev_mode:
                fallback = self._dev_fallback_response(messages, context_snapshot or {})
                for token in fallback.content.split(" "):
                    yield token + " "
                return
            raise LLMConfigurationError(
                "LLM credentials are not configured. Set LLM_API_KEY, LLM_BASE_URL, and LLM_MODEL in .env."
            )

        payload = {
            "model": self.settings.llm_model,
            "messages": messages,
            "temperature": self.settings.llm_temperature,
            "stream": True,
        }
        url = self._chat_completions_url()

        try:
            async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
                async with client.stream("POST", url, headers=self._build_headers(), json=payload) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", errors="ignore")[:300]
                        raise LLMProviderError(f"LLM provider returned HTTP {resp.status_code}: {body}")
                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data_str)
                            delta = chunk["choices"][0].get("delta", {}).get("content")
                            if delta:
                                yield delta
                        except Exception:
                            continue
        except LLMProviderError:
            raise
        except Exception as exc:
            logger.error("LLM streaming request failed: %s", exc)
            raise LLMProviderError(f"Failed to contact LLM provider: {exc}") from exc
