import React, { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Prism as SyntaxHighlighter } from "react-syntax-highlighter";
import { oneLight } from "react-syntax-highlighter/dist/esm/styles/prism";
import {
  AlertCircle,
  Bot,
  Check,
  Copy,
  History,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  Square,
  Trash2,
  User as UserIcon,
  X,
} from "lucide-react";
import { api, extractErrorMessage, TOKEN_STORAGE_KEY } from "../services/api";
import type { ChatMessage, ConversationDetail, ConversationSummary } from "../types";

export const AssistantPage: React.FC = () => {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [streamingText, setStreamingText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [historyDrawerOpen, setHistoryDrawerOpen] = useState(false);
  const [providerStatus, setProviderStatus] = useState<{
    provider: string;
    model: string;
    is_configured: boolean;
    dev_mode: boolean;
  } | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const loadConversations = async (search?: string) => {
    try {
      const res = await api.get<ConversationSummary[]>("/api/conversations", {
        params: search ? { search } : undefined,
      });
      setConversations(res.data);
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load conversation history."));
    }
  };

  const selectConversation = async (convId: string) => {
    setError(null);
    try {
      const res = await api.get<ConversationDetail>(`/api/conversations/${convId}`);
      setActiveConvId(res.data.id);
      setMessages(res.data.messages);
      setHistoryDrawerOpen(false);
    } catch (err) {
      setError(extractErrorMessage(err, "Unable to open conversation."));
    }
  };

  useEffect(() => {
    void loadConversations();
    api
      .get("/api/chat/provider-status")
      .then((res) => setProviderStatus(res.data))
      .catch(() => {});
  }, []);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamingText]);

  const handleSearchChange = (val: string) => {
    setSearchQuery(val);
    void loadConversations(val);
  };

  const startNewConversation = () => {
    setActiveConvId(null);
    setMessages([]);
    setStreamingText("");
    setError(null);
    setHistoryDrawerOpen(false);
  };

  const handleDeleteConversation = async (convId: string, e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      await api.delete(`/api/conversations/${convId}`);
      if (activeConvId === convId) {
        startNewConversation();
      }
      await loadConversations(searchQuery);
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to delete conversation."));
    }
  };

  const handleCopy = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      setTimeout(() => setCopiedId(null), 1800);
    } catch {
      // Clipboard fallback ignored
    }
  };

  const handleStop = () => {
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    setSending(false);
  };

  const handleSend = async () => {
    const trimmed = input.trim();
    if (!trimmed || sending) return;

    setError(null);
    setInput("");
    setSending(true);
    setStreamingText("");

    const optimisticUserMsg: ChatMessage = {
      id: `temp-${Date.now()}`,
      role: "user",
      content: trimmed,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUserMsg]);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const token = localStorage.getItem(TOKEN_STORAGE_KEY);
      const baseUrl = import.meta.env.VITE_API_BASE_URL || "";
      const response = await fetch(`${baseUrl}/api/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          message: trimmed,
          conversation_id: activeConvId,
          stream: true,
        }),
        signal: controller.signal,
      });

      if (!response.ok || !response.body) {
        const errBody = await response.json().catch(() => ({}));
        throw new Error(errBody.detail || `Request failed with status ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let accumulated = "";
      let resolvedConvId = activeConvId;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          if (!line.startsWith("data:")) continue;
          const payloadStr = line.slice(5).trim();
          if (!payloadStr) continue;
          const evt = JSON.parse(payloadStr);
          if (evt.type === "meta") {
            resolvedConvId = evt.conversation_id;
            setActiveConvId(evt.conversation_id);
          } else if (evt.type === "token") {
            accumulated += evt.content;
            setStreamingText(accumulated);
          } else if (evt.type === "done") {
            setStreamingText("");
            setMessages((prev) => [...prev, evt.message as ChatMessage]);
            if (resolvedConvId) setActiveConvId(resolvedConvId);
            await loadConversations(searchQuery);
          } else if (evt.type === "error") {
            throw new Error(evt.detail || "Assistant generation failed.");
          }
        }
      }
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setError(extractErrorMessage(err, "Unable to send message."));
      }
      setStreamingText("");
    } finally {
      abortControllerRef.current = null;
      setSending(false);
    }
  };

  const handleRegenerate = async () => {
    if (!activeConvId || sending) return;
    setError(null);
    setSending(true);
    try {
      const res = await api.post(`/api/chat/${activeConvId}/regenerate`);
      setMessages((prev) => {
        const next = [...prev];
        if (next.length > 0 && next[next.length - 1].role === "assistant") {
          next.pop();
        }
        return [...next, res.data.message as ChatMessage];
      });
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to regenerate response."));
    } finally {
      setSending(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void handleSend();
    }
  };

  const HistorySidebar = () => (
    <div className="flex h-full flex-col bg-white border-r border-slate-200">
      <div className="p-3.5 border-b border-slate-100 space-y-2.5">
        <button type="button" onClick={startNewConversation} className="mg-btn-primary w-full text-xs py-2">
          <Plus className="h-4 w-4" />
          <span>New Conversation</span>
        </button>
        <div className="relative">
          <Search className="h-3.5 w-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => handleSearchChange(e.target.value)}
            placeholder="Search conversations..."
            className="mg-input pl-8 py-1.5 text-xs"
          />
        </div>
      </div>
      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        {conversations.length === 0 ? (
          <div className="text-xs text-slate-400 text-center py-8 px-3">No conversations yet.</div>
        ) : (
          conversations.map((c) => (
            <div
              key={c.id}
              onClick={() => void selectConversation(c.id)}
              className={`group flex items-center justify-between gap-2 rounded-xl px-3 py-2.5 text-xs cursor-pointer transition ${
                activeConvId === c.id
                  ? "bg-teal-50 text-teal-900 font-semibold"
                  : "text-slate-700 hover:bg-slate-50"
              }`}
            >
              <span className="truncate">{c.title}</span>
              <button
                type="button"
                onClick={(e) => void handleDeleteConversation(c.id, e)}
                title="Delete conversation"
                className="opacity-0 group-hover:opacity-100 text-slate-400 hover:text-rose-600 p-0.5"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );

  return (
    <div className="mg-card overflow-hidden flex h-[calc(100vh-8rem)] min-h-[540px]">
      {/* Desktop Conversation Sidebar */}
      <div className="hidden md:block w-72 shrink-0 h-full">
        <HistorySidebar />
      </div>

      {/* Mobile History Drawer */}
      {historyDrawerOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div className="fixed inset-0 bg-slate-900/40" onClick={() => setHistoryDrawerOpen(false)} />
          <div className="relative w-72 max-w-[85vw] h-full z-10">
            <button
              type="button"
              onClick={() => setHistoryDrawerOpen(false)}
              className="absolute right-2 top-3 z-20 p-1 text-slate-500"
            >
              <X className="h-4 w-4" />
            </button>
            <HistorySidebar />
          </div>
        </div>
      )}

      {/* Chat Thread Area */}
      <div className="flex-1 flex flex-col min-w-0 bg-slate-50/40">
        <div className="bg-white border-b border-slate-200 px-5 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setHistoryDrawerOpen(true)}
              className="md:hidden rounded-lg p-1.5 text-slate-600 hover:bg-slate-100"
            >
              <History className="h-4 w-4" />
            </button>
            <div className="h-8 w-8 rounded-lg bg-teal-50 text-teal-700 flex items-center justify-center">
              <Bot className="h-4 w-4" />
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h1 className="text-sm font-bold text-slate-900">MemoryGuard Healthcare Assistant</h1>
                {providerStatus && (
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      providerStatus.is_configured
                        ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                        : "bg-amber-50 text-amber-700 border border-amber-200"
                    }`}
                  >
                    {providerStatus.is_configured
                      ? `Live AI: ${providerStatus.model}`
                      : "Dev Mode (No API Key)"}
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-500">
                Grounded in your authorized medical documents &middot; Privacy-enforced memory
              </p>
            </div>
          </div>
          {activeConvId && messages.some((m) => m.role === "assistant") && (
            <button
              type="button"
              onClick={() => void handleRegenerate()}
              disabled={sending}
              className="mg-btn-secondary text-xs py-1.5 px-3"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Regenerate</span>
            </button>
          )}
        </div>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-5">
          {messages.length === 0 && !streamingText && (
            <div className="max-w-xl mx-auto text-center py-10 space-y-4">
              <div className="mx-auto h-12 w-12 rounded-2xl bg-teal-50 text-teal-700 flex items-center justify-center">
                <ShieldCheck className="h-6 w-6" />
              </div>
              <h2 className="text-lg font-bold text-slate-900">How can MemoryGuard assist you?</h2>
              <p className="text-sm text-slate-500">
                Ask to summarize uploaded medical documents, calculate Memory Sensitivity Scores (MSS), or recall permitted memories. MemoryGuard automatically protects sensitive data.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-left pt-2">
                {[
                  "Summarize my uploaded medical report.",
                  "What is the Memory Sensitivity Score?",
                  "What do you remember about me?",
                  "How does MemoryGuard protect my privacy?",
                ].map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => setInput(prompt)}
                    className="rounded-xl border border-slate-200 bg-white p-3 text-xs font-medium text-slate-700 hover:border-teal-400 hover:bg-teal-50/40 transition text-left"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((msg) => (
            <div key={msg.id} className={`flex gap-3 ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
              {msg.role !== "user" && (
                <div className="h-8 w-8 rounded-xl bg-teal-600 text-white flex items-center justify-center shrink-0 mt-1">
                  <Bot className="h-4 w-4" />
                </div>
              )}

              <div
                className={`max-w-[85%] sm:max-w-[75%] rounded-2xl px-4 py-3 text-sm ${
                  msg.role === "user"
                    ? "bg-teal-700 text-white shadow-sm"
                    : "bg-white border border-slate-200 text-slate-800 shadow-sm"
                }`}
              >
                {msg.role === "user" ? (
                  <div className="whitespace-pre-wrap">{msg.content}</div>
                ) : (
                  <div className="prose prose-sm max-w-none prose-slate">
                    <ReactMarkdown
                      remarkPlugins={[remarkGfm]}
                      components={{
                        code({ className, children, ...props }) {
                          const match = /language-(\w+)/.exec(className || "");
                          return match ? (
                            <SyntaxHighlighter
                              style={oneLight}
                              language={match[1]}
                              PreTag="div"
                            >
                              {String(children).replace(/\n$/, "")}
                            </SyntaxHighlighter>
                          ) : (
                            <code className="rounded bg-slate-100 px-1 py-0.5 text-xs font-mono" {...props}>
                              {children}
                            </code>
                          );
                        },
                      }}
                    >
                      {msg.content}
                    </ReactMarkdown>
                  </div>
                )}

                {msg.role === "assistant" && (
                  <div className="mt-2.5 pt-2 border-t border-slate-100 flex items-center justify-between gap-2 flex-wrap">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {msg.privacy_summary?.decisions?.map((d, idx) => (
                        <span
                          key={idx}
                          className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-600"
                          title={d.reason}
                        >
                          <ShieldCheck className="h-3 w-3 text-teal-600" />
                          <span>
                            {d.action} (MSS {d.mss_score})
                          </span>
                        </span>
                      ))}
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleCopy(msg.id, msg.content)}
                      className="inline-flex items-center gap-1 text-[11px] text-slate-500 hover:text-slate-800"
                    >
                      {copiedId === msg.id ? <Check className="h-3 w-3 text-emerald-600" /> : <Copy className="h-3 w-3" />}
                      <span>{copiedId === msg.id ? "Copied" : "Copy"}</span>
                    </button>
                  </div>
                )}
              </div>

              {msg.role === "user" && (
                <div className="h-8 w-8 rounded-xl bg-slate-200 text-slate-700 flex items-center justify-center shrink-0 mt-1">
                  <UserIcon className="h-4 w-4" />
                </div>
              )}
            </div>
          ))}

          {streamingText && (
            <div className="flex gap-3 justify-start">
              <div className="h-8 w-8 rounded-xl bg-teal-600 text-white flex items-center justify-center shrink-0 mt-1">
                <Bot className="h-4 w-4" />
              </div>
              <div className="max-w-[75%] rounded-2xl px-4 py-3 text-sm bg-white border border-slate-200 text-slate-800 shadow-sm">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{streamingText}</ReactMarkdown>
              </div>
            </div>
          )}

          {sending && !streamingText && (
            <div className="flex items-center gap-2 text-xs text-slate-500 pl-11">
              <Loader2 className="h-4 w-4 animate-spin text-teal-600" />
              <span>Consulting authorized context & MemoryGuard...</span>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {error && (
          <div className="mx-4 mb-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700 flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* Composer */}
        <div className="bg-white border-t border-slate-200 p-3 sm:p-4">
          <div className="flex items-end gap-2.5">
            <textarea
              rows={2}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask about your uploaded documents, MSS analysis, or memories... (Enter to send, Shift+Enter for new line)"
              className="mg-input resize-none"
            />
            {sending ? (
              <button
                type="button"
                onClick={handleStop}
                className="inline-flex items-center gap-1.5 rounded-xl bg-rose-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-rose-700 shrink-0"
              >
                <Square className="h-4 w-4" />
                <span>Stop</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void handleSend()}
                disabled={!input.trim()}
                className="mg-btn-primary shrink-0"
              >
                <Send className="h-4 w-4" />
                <span>Send</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
