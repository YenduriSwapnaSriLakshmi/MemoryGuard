"""Stage 4 verification tests: AI Agent, LLM config error, mocked OpenAI-compatible LLM, and MemoryGuard integration."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.agent.llm_service import LLMResponse, LLMService
from backend.config import reset_settings_cache


def test_chat_requires_llm_credentials_when_dev_mode_off(client: TestClient):
    login = client.post(
        "/api/auth/login",
        json={"email": "patient.demo@memoryguard-synthetic.example", "password": "Patient@12345"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    resp = client.post("/api/chat", headers=headers, json={"message": "What does my policy cover?"})
    assert resp.status_code == 503
    assert "LLM credentials are not configured" in resp.json()["detail"]


def test_chat_with_llm_and_memoryguard_enforcement(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    captured_prompts = []

    async def fake_generate(self, messages, context_snapshot=None):
        captured_prompts.append(messages)
        return LLMResponse(
            content="Your Comprehensive Care Gold Plan covers inpatient hospitalization and diagnostics.",
            model="gpt-4o-mini-test",
            provider="openai_compatible",
            is_dev_mode=False,
        )

    monkeypatch.setattr(LLMService, "generate", fake_generate)

    login = client.post(
        "/api/auth/login",
        json={"email": "patient.demo@memoryguard-synthetic.example", "password": "Patient@12345"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Turn 1: share preference + email (MASK) + MRN (ENCRYPT) + password (DISCARD) + ask about privacy
    turn1 = client.post(
        "/api/chat",
        headers=headers,
        json={
            "message": (
                "My favorite language is Java. My email is user.chat@example.com. "
                "My MRN is MRN-774411. My password is ChatPassword99! How does MemoryGuard protect my privacy?"
            )
        },
    )
    assert turn1.status_code == 200
    data1 = turn1.json()
    conv_id = data1["conversation_id"]
    decisions = data1["privacy_events"]["decisions"]
    actions = {d["action"] for d in decisions}
    assert "STORE" in actions
    assert "MASK" in actions
    assert "ENCRYPT" in actions
    assert "DISCARD" in actions

    # Turn 2: ask what assistant remembers -> only permitted memories reach ANY part of the LLM prompt
    turn2 = client.post(
        "/api/chat",
        headers=headers,
        json={"conversation_id": conv_id, "message": "What do you remember about me?"},
    )
    assert turn2.status_code == 200
    full_prompt_turn2 = "\n".join(m["content"] for m in captured_prompts[-1])
    assert "My favorite language is Java." in full_prompt_turn2
    assert "user.chat@example.com" not in full_prompt_turn2
    assert "ChatPassword99!" not in full_prompt_turn2

    # Turn 3: even a non-recall follow-up in the same conversation must not receive raw secrets/emails from Turn 1 history
    turn3 = client.post(
        "/api/chat",
        headers=headers,
        json={"conversation_id": conv_id, "message": "Can you explain waiting periods?"},
    )
    assert turn3.status_code == 200
    full_prompt_turn3 = "\n".join(m["content"] for m in captured_prompts[-1])
    assert "user.chat@example.com" not in full_prompt_turn3
    assert "ChatPassword99!" not in full_prompt_turn3

    # Regenerate last response
    regen = client.post(f"/api/chat/{conv_id}/regenerate", headers=headers)
    assert regen.status_code == 200

    # Conversations list & search
    convs = client.get("/api/conversations?search=privacy", headers=headers)
    assert convs.status_code == 200
    assert len(convs.json()) >= 1


def test_ollama_configuration_and_url_normalization(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LLM_MODEL", "llama3.2")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:11434")
    reset_settings_cache()

    svc = LLMService()
    assert svc.is_configured() is True
    assert svc._chat_completions_url() == "http://127.0.0.1:11434/v1/chat/completions"

    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    reset_settings_cache()
    svc2 = LLMService()
    assert svc2._chat_completions_url() == "http://127.0.0.1:11434/v1/chat/completions"

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "test-gemini-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.openai.com/v1")
    reset_settings_cache()
    assert (
        LLMService()._chat_completions_url()
        == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    )

    monkeypatch.setenv("LLM_PROVIDER", "groq")
    reset_settings_cache()
    assert LLMService()._chat_completions_url() == "https://api.groq.com/openai/v1/chat/completions"


def test_provider_status_and_admin_llm_config_rbac(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("LLM_API_KEY", "sk-secret-value-123456")
    reset_settings_cache()

    patient_login = client.post(
        "/api/auth/login",
        json={"email": "patient.demo@memoryguard-synthetic.example", "password": "Patient@12345"},
    )
    p_headers = {"Authorization": f"Bearer {patient_login.json()['access_token']}"}

    status_resp = client.get("/api/chat/provider-status", headers=p_headers)
    assert status_resp.status_code == 200
    assert status_resp.json()["is_configured"] is True
    assert "sk-secret-value-123456" not in str(status_resp.json())

    # Patient cannot access admin LLM config
    assert client.get("/api/admin/llm-config", headers=p_headers).status_code == 403

    # Admin sees masked key only, never raw key
    admin_login = client.post(
        "/api/auth/login",
        json={"email": "admin.demo@memoryguard-synthetic.example", "password": "Admin@12345"},
    )
    a_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
    cfg_resp = client.get("/api/admin/llm-config", headers=a_headers)
    assert cfg_resp.status_code == 200
    assert cfg_resp.json()["has_api_key"] is True
    assert "sk-secret-value-123456" not in str(cfg_resp.json())
    assert cfg_resp.json()["masked_api_key"].startswith("sk-s")
