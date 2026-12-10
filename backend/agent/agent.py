"""Independent AI Agent orchestrating intent-aware context, LLM generation, and MemoryGuard enforcement."""

from __future__ import annotations

from typing import Any, AsyncIterator

from sqlalchemy.orm import Session

from backend.agent.context_builder import ContextBuilder
from backend.agent.llm_service import LLMService
from backend.agent.prompt_manager import PromptManager
from backend.database.db import utc_now
from backend.database.models import Conversation, Message, User
from backend.memory.memory_manager import MemoryManager


class HealthcareAIAgent:
    """AI Agent that never accesses raw memory tables directly and delegates all memory decisions to MemoryGuard."""

    def __init__(
        self,
        llm_service: LLMService | None = None,
        context_builder: ContextBuilder | None = None,
        memory_manager: MemoryManager | None = None,
    ) -> None:
        self.llm_service = llm_service or LLMService()
        self.context_builder = context_builder or ContextBuilder()
        self.memory_manager = memory_manager or MemoryManager()

    def _get_or_create_conversation(
        self, db: Session, user: User, conversation_id: str | None, first_message: str
    ) -> Conversation:
        if conversation_id:
            conv = (
                db.query(Conversation)
                .filter(Conversation.id == conversation_id, Conversation.user_id == user.id)
                .first()
            )
            if conv is not None:
                return conv
        title = first_message.strip()[:80] or "New Conversation"
        conv = Conversation(user_id=user.id, title=title)
        db.add(conv)
        db.flush()
        return conv

    @staticmethod
    def _summarize_memory_decisions(
        memory_results: list[dict[str, Any]],
        retrieval_meta: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "retrieved_memories_count": retrieval_meta.get("returned", 0),
            "withheld_protected_count": retrieval_meta.get("withheld_protected", 0),
            "candidates_evaluated": len(memory_results),
            "decisions": [
                {
                    "category": item.get("category"),
                    "action": item.get("decision", {}).get("action"),
                    "mss_score": item.get("mss", {}).get("score"),
                    "encrypted": item.get("decision", {}).get("encrypted", False),
                    "discarded": item.get("decision", {}).get("discarded", False),
                    "reason": item.get("decision", {}).get("reason"),
                }
                for item in memory_results
            ],
        }

    async def process_chat(
        self,
        db: Session,
        *,
        user: User,
        user_message: str,
        conversation_id: str | None = None,
        document_id: str | None = None,
        persist_user_message: bool = True,
    ) -> dict[str, Any]:
        """Run full AI + MemoryGuard pipeline for a user chat turn."""
        conv = self._get_or_create_conversation(db, user, conversation_id, user_message)

        ctx_bundle = self.context_builder.build_context(
            db,
            user=user,
            user_message=user_message,
            conversation_id=conv.id,
            document_id=document_id,
        )

        if persist_user_message:
            user_msg_row = Message(
                conversation_id=conv.id,
                user_id=user.id,
                role="user",
                content=self.context_builder.sanitize_secrets_only(user_message),
            )
            db.add(user_msg_row)
            db.flush()

        safe_prompt_user_message = self.context_builder.sanitize_for_llm(user_message)
        prompt_messages = PromptManager.build_messages(
            user_message=safe_prompt_user_message,
            recent_history=ctx_bundle["recent_history"],
            context_snapshot=ctx_bundle["context_snapshot"],
        )

        llm_response = await self.llm_service.generate(
            prompt_messages,
            context_snapshot=ctx_bundle["context_snapshot"],
        )

        memory_results = self.memory_manager.analyze_and_store_conversation(
            db,
            user_id=user.id,
            user_message=user_message,
            conversation_id=conv.id,
        )

        retrieval_meta = ctx_bundle["context_snapshot"]["memory_retrieval_meta"]
        privacy_summary = self._summarize_memory_decisions(memory_results, retrieval_meta)

        assistant_msg = Message(
            conversation_id=conv.id,
            user_id=user.id,
            role="assistant",
            content=llm_response.content,
            model_used=llm_response.model,
            privacy_summary=privacy_summary,
        )
        db.add(assistant_msg)
        conv.updated_at = utc_now()
        db.commit()
        db.refresh(assistant_msg)

        response: dict[str, Any] = {
            "conversation_id": conv.id,
            "conversation_title": conv.title,
            "intent": ctx_bundle["request_type"],
            "message": {
                "id": assistant_msg.id,
                "role": assistant_msg.role,
                "content": assistant_msg.content,
                "model_used": assistant_msg.model_used,
                "is_dev_mode": llm_response.is_dev_mode,
                "privacy_summary": privacy_summary,
                "created_at": assistant_msg.created_at.isoformat(),
            },
            "privacy_events": privacy_summary,
        }
        if "mss_analysis" in ctx_bundle["context_snapshot"]:
            response["mss_analysis"] = ctx_bundle["context_snapshot"]["mss_analysis"]
        return response

    async def stream_chat(
        self,
        db: Session,
        *,
        user: User,
        user_message: str,
        conversation_id: str | None = None,
        document_id: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream assistant response tokens and emit final MemoryGuard privacy summary."""
        conv = self._get_or_create_conversation(db, user, conversation_id, user_message)
        ctx_bundle = self.context_builder.build_context(
            db,
            user=user,
            user_message=user_message,
            conversation_id=conv.id,
            document_id=document_id,
        )

        db.add(
            Message(
                conversation_id=conv.id,
                user_id=user.id,
                role="user",
                content=self.context_builder.sanitize_secrets_only(user_message),
            )
        )
        db.flush()

        safe_prompt_user_message = self.context_builder.sanitize_for_llm(user_message)
        prompt_messages = PromptManager.build_messages(
            user_message=safe_prompt_user_message,
            recent_history=ctx_bundle["recent_history"],
            context_snapshot=ctx_bundle["context_snapshot"],
        )

        yield {
            "type": "meta",
            "conversation_id": conv.id,
            "conversation_title": conv.title,
            "intent": ctx_bundle["request_type"],
        }

        full_chunks: list[str] = []
        async for chunk in self.llm_service.stream_generate(
            prompt_messages, context_snapshot=ctx_bundle["context_snapshot"]
        ):
            full_chunks.append(chunk)
            yield {"type": "token", "content": chunk}

        full_content = "".join(full_chunks).strip()
        memory_results = self.memory_manager.analyze_and_store_conversation(
            db,
            user_id=user.id,
            user_message=user_message,
            conversation_id=conv.id,
        )
        retrieval_meta = ctx_bundle["context_snapshot"]["memory_retrieval_meta"]
        privacy_summary = self._summarize_memory_decisions(memory_results, retrieval_meta)

        assistant_msg = Message(
            conversation_id=conv.id,
            user_id=user.id,
            role="assistant",
            content=full_content,
            model_used=self.llm_service.settings.llm_model
            if self.llm_service.is_configured()
            else "dev-mode-grounded-fallback",
            privacy_summary=privacy_summary,
        )
        db.add(assistant_msg)
        conv.updated_at = utc_now()
        db.commit()
        db.refresh(assistant_msg)

        yield {
            "type": "done",
            "conversation_id": conv.id,
            "intent": ctx_bundle["request_type"],
            "message": {
                "id": assistant_msg.id,
                "role": assistant_msg.role,
                "content": assistant_msg.content,
                "model_used": assistant_msg.model_used,
                "privacy_summary": privacy_summary,
                "created_at": assistant_msg.created_at.isoformat(),
            },
        }
