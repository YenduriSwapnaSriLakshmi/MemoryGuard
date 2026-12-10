import React, { useEffect, useState } from "react";
import { AlertCircle, Brain, Lock, Search, Trash2 } from "lucide-react";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { StatusBadge } from "../components/StatusBadge";
import { api, extractErrorMessage } from "../services/api";
import type { MemoryItem } from "../types";

export const MemoriesPage: React.FC = () => {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [action, setAction] = useState("");
  const [sensitivityBand, setSensitivityBand] = useState("");
  const [selected, setSelected] = useState<MemoryItem | null>(null);

  const loadMemories = async () => {
    setLoading(true);
    try {
      const params: Record<string, string | number> = { page_size: 50 };
      if (search.trim()) params.search = search.trim();
      if (category) params.category = category;
      if (action) params.policy_action = action;
      if (sensitivityBand === "low") {
        params.min_score = 0;
        params.max_score = 2.99;
      } else if (sensitivityBand === "moderate") {
        params.min_score = 3;
        params.max_score = 4.99;
      } else if (sensitivityBand === "sensitive") {
        params.min_score = 5;
        params.max_score = 6.99;
      } else if (sensitivityBand === "high") {
        params.min_score = 7;
        params.max_score = 10;
      }

      const res = await api.get<{ items: MemoryItem[]; total: number }>("/api/memories", { params });
      setItems(res.data.items);
      setTotal(res.data.total);
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load memories."));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadMemories();
  }, [category, action, sensitivityBand]);

  const handleDelete = async (memoryId: string) => {
    setError(null);
    try {
      await api.delete(`/api/memories/${memoryId}`);
      if (selected?.memory_id === memoryId) setSelected(null);
      await loadMemories();
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to delete memory."));
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">My Memories</h1>
        <p className="text-sm text-slate-500 mt-1">
          Inspect MemoryGuard-managed memory metadata, sensitivity scores, and retention dates. Raw encrypted payloads are never exposed.
        </p>
      </div>

      {error && (
        <div className="mg-card p-4 border-rose-200 bg-rose-50 text-rose-700 flex items-center gap-2 text-sm">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Search & Filter Bar */}
      <div className="mg-card p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <div className="lg:col-span-2 flex gap-2">
          <div className="relative flex-1">
            <Search className="h-4 w-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && void loadMemories()}
              placeholder="Search memory descriptions..."
              className="mg-input pl-9"
            />
          </div>
          <button type="button" onClick={() => void loadMemories()} className="mg-btn-secondary">
            Search
          </button>
        </div>

        <select value={category} onChange={(e) => setCategory(e.target.value)} className="mg-input">
          <option value="">All Categories</option>
          <option value="general_preference">General Preference</option>
          <option value="communication_preference">Communication Preference</option>
          <option value="education_occupation">Education / Occupation</option>
          <option value="location_general">Location</option>
          <option value="personal_identifier">Personal Identity</option>
          <option value="contact_information">Contact Information</option>
          <option value="address">Address</option>
          <option value="insurance_information">Insurance Information</option>
          <option value="medical_clinical">Medical / Clinical</option>
          <option value="financial">Financial</option>
        </select>

        <select value={sensitivityBand} onChange={(e) => setSensitivityBand(e.target.value)} className="mg-input">
          <option value="">All Sensitivity Levels</option>
          <option value="low">Low (0-2)</option>
          <option value="moderate">Moderate (3-4)</option>
          <option value="sensitive">Sensitive (5-6)</option>
          <option value="high">Highly Sensitive (7-10)</option>
        </select>

        <select value={action} onChange={(e) => setAction(e.target.value)} className="mg-input">
          <option value="">All Policy Actions</option>
          <option value="STORE">STORE</option>
          <option value="MASK">MASK</option>
          <option value="ENCRYPT">ENCRYPT</option>
          <option value="TEMPORARY">TEMPORARY</option>
        </select>
      </div>

      {loading ? (
        <LoadingSpinner label="Loading permitted memory records..." />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 mg-card overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-100 text-sm font-semibold text-slate-900">
              Active Memories ({total})
            </div>
            {items.length === 0 ? (
              <div className="p-10 text-center text-sm text-slate-500">
                No memories match your current filters.
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {items.map((m) => (
                  <div
                    key={m.memory_id}
                    onClick={() => setSelected(m)}
                    className={`p-4 cursor-pointer hover:bg-slate-50 transition flex items-start justify-between gap-4 ${
                      selected?.memory_id === m.memory_id ? "bg-teal-50/40" : ""
                    }`}
                  >
                    <div className="space-y-1 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <Brain className="h-4 w-4 text-teal-700 shrink-0" />
                        <span className="font-semibold text-sm text-slate-900">{m.safe_summary}</span>
                      </div>
                      <div className="flex items-center gap-2 flex-wrap text-xs text-slate-500">
                        <StatusBadge value={m.policy_action} />
                        <span>MSS: {m.sensitivity_score}/10</span>
                        <span>&middot; {m.memory_category.replace("_", " ")}</span>
                        {m.is_encrypted && (
                          <span className="inline-flex items-center gap-1 text-blue-700 font-medium">
                            <Lock className="h-3 w-3" /> Encrypted
                          </span>
                        )}
                      </div>
                      {m.expires_at && (
                        <div className="text-[11px] text-slate-400">
                          Expires: {new Date(m.expires_at).toLocaleString()}
                        </div>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleDelete(m.memory_id);
                      }}
                      title="Delete memory"
                      className="rounded-lg p-2 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="mg-card p-5 space-y-4 h-fit">
            <h2 className="text-base font-semibold text-slate-900">Memory Details</h2>
            {!selected ? (
              <p className="text-sm text-slate-500">Select a memory item to inspect its policy decision and detected entity metadata.</p>
            ) : (
              <div className="space-y-3 text-sm">
                <div>
                  <div className="text-xs text-slate-500">Safe Description</div>
                  <div className="font-medium text-slate-900 mt-0.5">{selected.safe_summary}</div>
                </div>
                <div>
                  <div className="text-xs text-slate-500">Permitted Display Content</div>
                  <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 text-xs font-mono text-slate-700 mt-1">
                    {selected.display_content}
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div className="rounded-xl bg-slate-50 p-2.5">
                    <div className="text-slate-500">MSS Score</div>
                    <div className="font-bold text-slate-900 mt-0.5">{selected.sensitivity_score} / 10</div>
                  </div>
                  <div className="rounded-xl bg-slate-50 p-2.5">
                    <div className="text-slate-500">Policy Action</div>
                    <div className="mt-1">
                      <StatusBadge value={selected.policy_action} />
                    </div>
                  </div>
                </div>
                <div>
                  <div className="text-xs text-slate-500">Policy Reason</div>
                  <div className="text-xs text-slate-700 mt-0.5">{selected.policy_reason}</div>
                </div>
                <div>
                  <div className="text-xs text-slate-500 mb-1">Detected Entity Types</div>
                  {selected.entities.length === 0 ? (
                    <div className="text-xs text-slate-400">No sensitive entities detected.</div>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {selected.entities.map((ent) => (
                        <span
                          key={ent.id}
                          className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-700"
                        >
                          {ent.entity_type} ({Math.round(ent.confidence * 100)}%)
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
