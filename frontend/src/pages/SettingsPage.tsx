import React, { useEffect, useState } from "react";
import { AlertCircle, Bot, CheckCircle2, Save, Sparkles } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { api, extractErrorMessage } from "../services/api";

interface LLMConfigState {
  provider: string;
  model: string;
  base_url: string;
  dev_mode: boolean;
  has_api_key: boolean;
  masked_api_key: string;
  is_configured: boolean;
}

const PROVIDER_PRESETS: Record<string, { label: string; provider: string; model: string; base_url: string }> = {
  gemini: {
    label: "Google Gemini (Free API Tier)",
    provider: "gemini",
    model: "gemini-2.5-flash",
    base_url: "https://generativelanguage.googleapis.com/v1beta/openai",
  },
  groq: {
    label: "Groq (Free Llama 3.3 Tier)",
    provider: "groq",
    model: "llama-3.3-70b-versatile",
    base_url: "https://api.groq.com/openai/v1",
  },
  openai: {
    label: "OpenAI (ChatGPT)",
    provider: "openai_compatible",
    model: "gpt-4o-mini",
    base_url: "https://api.openai.com/v1",
  },
  ollama: {
    label: "Local Ollama (Offline)",
    provider: "ollama",
    model: "llama3.2",
    base_url: "http://127.0.0.1:11434/v1",
  },
};

export const SettingsPage: React.FC = () => {
  const { user, refreshUser } = useAuth();
  const [fullName, setFullName] = useState(user?.full_name || "");
  const [phone, setPhone] = useState(user?.profile?.phone || "");
  const [city, setCity] = useState(user?.profile?.city || "");
  const [stateVal, setStateVal] = useState(user?.profile?.state || "");
  const [address, setAddress] = useState(user?.profile?.address || "");
  const [preferredComm, setPreferredComm] = useState(
    user?.profile?.preferred_communication || "Detailed explanations"
  );
  const [saving, setSaving] = useState(false);
  const [success, setSuccess] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [llmConfig, setLlmConfig] = useState<LLMConfigState | null>(null);
  const [llmProvider, setLlmProvider] = useState("gemini");
  const [llmModel, setLlmModel] = useState("gemini-2.5-flash");
  const [llmBaseUrl, setLlmBaseUrl] = useState("https://generativelanguage.googleapis.com/v1beta/openai");
  const [llmApiKey, setLlmApiKey] = useState("");
  const [llmDevMode, setLlmDevMode] = useState(false);
  const [llmSaving, setLlmSaving] = useState(false);
  const [llmTesting, setLlmTesting] = useState(false);
  const [llmStatusMsg, setLlmStatusMsg] = useState<string | null>(null);
  const [llmErrorMsg, setLlmErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (user?.role === "admin") {
      api
        .get<LLMConfigState>("/api/admin/llm-config")
        .then((res) => {
          setLlmConfig(res.data);
          setLlmProvider(res.data.provider);
          setLlmModel(res.data.model);
          setLlmBaseUrl(res.data.base_url);
          setLlmDevMode(res.data.dev_mode);
        })
        .catch(() => {
          // Ignore if unavailable
        });
    }
  }, [user?.role]);

  const applyPreset = (key: string) => {
    const preset = PROVIDER_PRESETS[key];
    if (!preset) return;
    setLlmProvider(preset.provider);
    setLlmModel(preset.model);
    setLlmBaseUrl(preset.base_url);
    setLlmDevMode(false);
  };

  const handleSaveLlm = async (e: React.FormEvent) => {
    e.preventDefault();
    setLlmSaving(true);
    setLlmStatusMsg(null);
    setLlmErrorMsg(null);
    try {
      const res = await api.put<LLMConfigState>("/api/admin/llm-config", {
        provider: llmProvider,
        model: llmModel,
        base_url: llmBaseUrl,
        api_key: llmApiKey.trim() || null,
        dev_mode: llmDevMode,
      });
      setLlmConfig(res.data);
      setLlmApiKey("");
      setLlmStatusMsg(
        res.data.is_configured && !res.data.dev_mode
          ? `Saved! Active AI provider: ${res.data.provider} (${res.data.model}).`
          : "AI provider settings saved."
      );
    } catch (err) {
      setLlmErrorMsg(extractErrorMessage(err, "Failed to save AI provider configuration."));
    } finally {
      setLlmSaving(false);
    }
  };

  const handleTestLlm = async () => {
    setLlmTesting(true);
    setLlmStatusMsg(null);
    setLlmErrorMsg(null);
    try {
      const res = await api.post<{ ok: boolean; model: string; reply: string }>("/api/admin/llm-config/test");
      setLlmStatusMsg(`Connected to ${res.data.model}: "${res.data.reply}"`);
    } catch (err) {
      setLlmErrorMsg(extractErrorMessage(err, "Connection test failed."));
    } finally {
      setLlmTesting(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSuccess(false);
    setError(null);
    try {
      await api.put("/api/auth/profile", {
        full_name: fullName,
        phone: phone || null,
        city: city || null,
        state: stateVal || null,
        address: address || null,
        preferred_communication: preferredComm || null,
      });
      await refreshUser();
      setSuccess(true);
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to update profile."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Account & Privacy Settings</h1>
        <p className="text-sm text-slate-500 mt-1">
          Manage your profile details, AI provider configuration, and active security guarantees.
        </p>
      </div>

      {error && (
        <div className="mg-card p-4 border-rose-200 bg-rose-50 text-rose-700 flex items-center gap-2 text-sm">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {success && (
        <div className="mg-card p-4 border-emerald-200 bg-emerald-50 text-emerald-700 flex items-center gap-2 text-sm">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>Profile updated successfully.</span>
        </div>
      )}

      <form onSubmit={handleSave} className="mg-card p-6 space-y-4">
        <h2 className="text-base font-semibold text-slate-900">Personal Profile</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Full Name</label>
            <input
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="mg-input"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Email (read-only)</label>
            <input type="email" disabled value={user?.email || ""} className="mg-input bg-slate-100" />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Phone</label>
            <input type="text" value={phone} onChange={(e) => setPhone(e.target.value)} className="mg-input" />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Preferred Communication</label>
            <input
              type="text"
              value={preferredComm}
              onChange={(e) => setPreferredComm(e.target.value)}
              className="mg-input"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">City</label>
            <input type="text" value={city} onChange={(e) => setCity(e.target.value)} className="mg-input" />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">State</label>
            <input type="text" value={stateVal} onChange={(e) => setStateVal(e.target.value)} className="mg-input" />
          </div>
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-700 mb-1">Address</label>
          <input type="text" value={address} onChange={(e) => setAddress(e.target.value)} className="mg-input" />
        </div>
        <button type="submit" disabled={saving} className="mg-btn-primary">
          <Save className="h-4 w-4" />
          <span>{saving ? "Saving..." : "Save Profile"}</span>
        </button>
      </form>

      {/* Admin External AI Provider Settings */}
      {user?.role === "admin" && (
        <form onSubmit={handleSaveLlm} className="mg-card p-6 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div className="flex items-center gap-2">
              <Bot className="h-5 w-5 text-teal-700" />
              <h2 className="text-base font-semibold text-slate-900">External AI Provider Configuration</h2>
            </div>
            {llmConfig && (
              <span
                className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                  llmConfig.is_configured && !llmConfig.dev_mode
                    ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                    : "bg-amber-50 text-amber-700 border border-amber-200"
                }`}
              >
                {llmConfig.is_configured && !llmConfig.dev_mode
                  ? `Active: ${llmConfig.model}`
                  : "Offline Dev Mode"}
              </span>
            )}
          </div>

          <p className="text-xs text-slate-500">
            Select a provider preset and paste your API key. Keys are stored server-side in <code>.env</code> and never exposed back to the browser.
          </p>

          <div className="flex flex-wrap gap-2">
            {Object.entries(PROVIDER_PRESETS).map(([key, preset]) => (
              <button
                key={key}
                type="button"
                onClick={() => applyPreset(key)}
                className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:border-teal-500 hover:bg-teal-50 transition"
              >
                {preset.label}
              </button>
            ))}
          </div>

          {llmErrorMsg && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700 flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{llmErrorMsg}</span>
            </div>
          )}
          {llmStatusMsg && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-700 flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>{llmStatusMsg}</span>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Provider</label>
              <input
                type="text"
                required
                value={llmProvider}
                onChange={(e) => setLlmProvider(e.target.value)}
                className="mg-input"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Model Name</label>
              <input
                type="text"
                required
                value={llmModel}
                onChange={(e) => setLlmModel(e.target.value)}
                className="mg-input"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Base URL (OpenAI-Compatible)</label>
            <input
              type="url"
              required
              value={llmBaseUrl}
              onChange={(e) => setLlmBaseUrl(e.target.value)}
              className="mg-input"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">
              API Key {llmConfig?.has_api_key ? `(Current: ${llmConfig.masked_api_key})` : "(Not set)"}
            </label>
            <input
              type="password"
              value={llmApiKey}
              onChange={(e) => setLlmApiKey(e.target.value)}
              placeholder="Paste new API key (leave blank to keep existing)"
              className="mg-input"
            />
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={llmDevMode}
              onChange={(e) => setLlmDevMode(e.target.checked)}
            />
            <span>Enable Offline Development Fallback Mode (<code>LLM_DEV_MODE</code>)</span>
          </label>
          <div className="flex flex-wrap gap-3">
            <button type="submit" disabled={llmSaving} className="mg-btn-primary">
              <Save className="h-4 w-4" />
              <span>{llmSaving ? "Saving..." : "Save AI Settings"}</span>
            </button>
            <button
              type="button"
              onClick={() => void handleTestLlm()}
              disabled={llmTesting}
              className="mg-btn-secondary"
            >
              <Sparkles className="h-4 w-4" />
              <span>{llmTesting ? "Testing..." : "Test Connection"}</span>
            </button>
          </div>
        </form>
      )}

      <div className="mg-card p-6 space-y-2 text-xs text-slate-600">
        <h2 className="text-sm font-semibold text-slate-900">Privacy & Compliance Scope</h2>
        <p>
          MemoryGuard enforces Argon2 password hashing, JWT authentication, user-level data isolation, Fernet authenticated encryption for protected memories/documents, mandatory secret discard, and sanitized audit logging.
        </p>
        <p className="text-slate-500">
          Note: Technical controls in this research prototype do not by themselves constitute HIPAA certification or regulatory compliance; production deployment requires legal governance, BAAs, key rotation KMS, TLS termination, and operational access audits.
        </p>
      </div>
    </div>
  );
};
