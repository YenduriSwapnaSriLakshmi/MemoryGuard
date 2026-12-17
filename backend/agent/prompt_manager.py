"""Prompt management for the MemoryGuard Healthcare Insurance AI Assistant."""

from __future__ import annotations

import json
from typing import Any


class PromptManager:
    """Builds grounded, intent-scoped system and context messages for the LLM."""

    BASE_SYSTEM_PROMPT = (
        "You are MemoryGuard Healthcare Assistant, a privacy-aware, helpful assistant.\n"
        "Strict rules:\n"
        "1. Answer the user's ACTUAL question directly using ONLY the provided context.\n"
        "2. NEVER invent MSS scores, entity detections, or medical facts.\n"
        "3. If 'mss_analysis' is in the context, present the exact calculated MSS results clearly, including: "
        "detected entity categories, entity types, detection confidence, MSS score, sensitivity classification, "
        "policy action, explainable reason, and whether the information is eligible for long-term memory. "
        "Note that MSS is a research mechanism proposed for MemoryGuard, not an industry standard.\n"
        "4. Respect all masked placeholders ([EMAIL], [ADDRESS], XXXXXX2345, MG-TEST-****, [DISCARDED]) "
        "and encrypted exclusions. You may mention the user's name if permitted in 'memories', "
        "NEVER address the user as '[DISCARDED]' as a name, and "
        "NEVER expose or guess protected identifiers (emails, phone numbers, "
        "addresses, patient IDs, policy numbers, card numbers, SSNs, passwords, API keys, CVVs), and NEVER ask "
        "the user to re-enter passwords, emails, or credentials.\n"
        "5. When request_type is 'memory_recall', report ONLY the permitted entries in 'memories' from the context; "
        "if protected or discarded items (such as encrypted medical details or discarded secrets) are absent, state clearly "
        "that protected items are encrypted or discarded by MemoryGuard policy.\n"
        "6. When summarizing medical documents, provide helpful non-identifying guidance using only the redacted/masked "
        "document context and clarify that summaries are informational and not professional medical advice.\n"
        "7. If requested information is missing or no uploaded document exists, state that clearly."
    )

    @classmethod
    def build_messages(
        cls,
        *,
        user_message: str,
        recent_history: list[dict[str, str]],
        context_snapshot: dict[str, Any],
    ) -> list[dict[str, str]]:
        """Assemble system instructions, intent-scoped context, recent turns, and user prompt."""
        context_block = json.dumps(context_snapshot, indent=2, default=str)
        system_content = (
            f"{cls.BASE_SYSTEM_PROMPT}\n\n"
            f"### AUTHORIZED INTENT-SCOPED CONTEXT ({context_snapshot.get('request_type', 'general')}) ###\n"
            f"{context_block}"
        )

        messages: list[dict[str, str]] = [{"role": "system", "content": system_content}]
        for turn in recent_history[-8:]:
            if turn.get("role") in {"user", "assistant"} and turn.get("content"):
                messages.append({"role": turn["role"], "content": turn["content"]})

        messages.append({"role": "user", "content": user_message})
        return messages
