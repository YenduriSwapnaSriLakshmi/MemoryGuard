"""AI Assistant chat, regeneration, and LLM configuration endpoints."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.agent.agent import HealthcareAIAgent
from backend.agent.llm_service import LLMConfigurationError, LLMProviderError, LLMService
from backend.config import PROJECT_ROOT, get_settings, reset_settings_cache
from backend.database.db import get_db
from backend.database.models import Conversation, Message, User
from backend.dependencies import get_current_user, rate_limit, require_admin

router = APIRouter(prefix="/api/chat", tags=["AI Assistant"])
admin_llm_router = APIRouter(prefix="/api/admin/llm-config", tags=["LLM Configuration"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None
    document_id: str | None = None
    stream: bool = False


class LLMConfigUpdateRequest(BaseModel):
    provider: str = Field(min_length=2, max_length=64)
    model: str = Field(min_length=1, max_length=128)
    base_url: str = Field(min_length=5, max_length=300)
    api_key: str | None = Field(default=None, max_length=512)
    dev_mode: bool = False


def _mask_secret(secret: str) -> str:
    if not secret:
        return ""
    if len(secret) <= 8:
        return "****"
    return f"{secret[:4]}****{secret[-4:]}"


def _update_env_file(updates: dict[str, str]) -> None:
    env_path = PROJECT_ROOT / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    remaining = dict(updates)
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            new_lines.append(line)
            continue
        key = line.split("=", 1)[0].strip()
        if key in remaining:
            new_lines.append(f"{key}={remaining.pop(key)}")
        else:
            new_lines.append(line)
    for key, val in remaining.items():
        new_lines.append(f"{key}={val}")
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


@router.post("", dependencies=[Depends(rate_limit("ai_chat", max_requests=40))])
async def chat(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    agent = HealthcareAIAgent()

    if payload.stream:
        async def event_stream():
            try:
                async for event in agent.stream_chat(
                    db,
                    user=current_user,
                    user_message=payload.message,
                    conversation_id=payload.conversation_id,
                    document_id=payload.document_id,
                ):
                    yield f"data: {json.dumps(event)}\n\n"
            except LLMConfigurationError as exc:
                yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"
            except LLMProviderError as exc:
                yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    try:
        return await agent.process_chat(
            db,
            user=current_user,
            user_message=payload.message,
            conversation_id=payload.conversation_id,
            document_id=payload.document_id,
        )
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except LLMProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/{conversation_id}/regenerate", dependencies=[Depends(rate_limit("ai_chat", max_requests=40))])
async def regenerate_last_response(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    if conv.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    msgs = (
        db.query(Message)
        .filter(Message.conversation_id == conv.id, Message.user_id == current_user.id)
        .order_by(Message.created_at.asc())
        .all()
    )
    last_user_msg = next((m for m in reversed(msgs) if m.role == "user"), None)
    if last_user_msg is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No user prompt found in conversation to regenerate.",
        )

    for m in reversed(msgs):
        if m.id == last_user_msg.id:
            break
        if m.role == "assistant":
            db.delete(m)
    db.commit()

    agent = HealthcareAIAgent()
    try:
        return await agent.process_chat(
            db,
            user=current_user,
            user_message=last_user_msg.content,
            conversation_id=conv.id,
            persist_user_message=False,
        )
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except LLMProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/provider-status")
def get_provider_status(current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Return safe, non-secret status of the active AI provider."""
    svc = LLMService()
    s = get_settings()
    return {
        "provider": s.llm_provider,
        "model": s.llm_model,
        "is_configured": svc.is_configured(),
        "dev_mode": s.llm_dev_mode,
    }


@admin_llm_router.get("")
def get_llm_config(current_user: User = Depends(require_admin)) -> dict[str, Any]:
    """Admin-only view of LLM configuration (API key is always masked)."""
    s = get_settings()
    svc = LLMService()
    return {
        "provider": s.llm_provider,
        "model": s.llm_model,
        "base_url": s.llm_base_url,
        "dev_mode": s.llm_dev_mode,
        "has_api_key": bool(s.llm_api_key),
        "masked_api_key": _mask_secret(s.llm_api_key),
        "is_configured": svc.is_configured(),
    }


@admin_llm_router.put("")
def update_llm_config(
    payload: LLMConfigUpdateRequest,
    current_user: User = Depends(require_admin),
) -> dict[str, Any]:
    """Admin-only endpoint to update LLM provider settings in .env and reload immediately."""
    clean_base = payload.base_url.strip()
    if not re.match(r"^https?://", clean_base, re.IGNORECASE):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Base URL must start with http:// or https://",
        )

    updates = {
        "LLM_PROVIDER": payload.provider.strip(),
        "LLM_MODEL": payload.model.strip(),
        "LLM_BASE_URL": clean_base,
        "LLM_DEV_MODE": "true" if payload.dev_mode else "false",
    }
    if payload.api_key is not None and payload.api_key.strip():
        updates["LLM_API_KEY"] = payload.api_key.strip()

    for key, val in updates.items():
        os.environ[key] = val

    _update_env_file(updates)
    reset_settings_cache()

    s = get_settings()
    svc = LLMService()
    return {
        "provider": s.llm_provider,
        "model": s.llm_model,
        "base_url": s.llm_base_url,
        "dev_mode": s.llm_dev_mode,
        "has_api_key": bool(s.llm_api_key),
        "masked_api_key": _mask_secret(s.llm_api_key),
        "is_configured": svc.is_configured(),
    }


@admin_llm_router.post("/test")
async def test_llm_connection(current_user: User = Depends(require_admin)) -> dict[str, Any]:
    """Send a minimal test prompt to verify the configured external LLM provider."""
    svc = LLMService()
    if not svc.is_configured():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No external LLM API key or Ollama endpoint is currently configured.",
        )
    try:
        res = await svc.generate(
            [
                {"role": "system", "content": "Reply with one short sentence confirming connectivity."},
                {"role": "user", "content": "Hello, confirm you are connected."},
            ]
        )
        return {
            "ok": True,
            "provider": res.provider,
            "model": res.model,
            "reply": res.content[:200],
        }
    except LLMProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
