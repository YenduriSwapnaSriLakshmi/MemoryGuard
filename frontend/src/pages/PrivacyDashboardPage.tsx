import React, { useEffect, useState } from "react";
import { AlertCircle, Ban, Brain, EyeOff, FileText, Lock, ShieldCheck } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { StatusBadge } from "../components/StatusBadge";
import { api, extractErrorMessage } from "../services/api";
import type { PrivacyDashboardData } from "../types";

export const PrivacyDashboardPage: React.FC = () => {
  const [data, setData] = useState<PrivacyDashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      try {
        const res = await api.get<PrivacyDashboardData>("/api/privacy/dashboard");
        setData(res.data);
      } catch (err) {
        setError(extractErrorMessage(err, "Failed to load privacy dashboard."));
      } finally {
        setLoading(false);
      }
    };
    void load();
  }, []);

  if (loading) return <LoadingSpinner label="Loading MemoryGuard privacy telemetry..." />;
  if (error || !data) {
    return (
      <div className="mg-card p-6 border-rose-200 bg-rose-50 text-rose-700 flex items-center gap-2">
        <AlertCircle className="h-5 w-5" />
        <span>{error || "Privacy dashboard unavailable."}</span>
      </div>
    );
  }

  const m = data.metrics;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">MemoryGuard Privacy Dashboard</h1>
        <p className="text-sm text-slate-500 mt-1">
          Real-time document &amp; AI memory privacy protection computed from database records. Original sensitive values are never displayed.
        </p>
      </div>

      {/* Primary Metrics Grid */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-7 gap-4">
        <div className="mg-card p-4">
          <div className="text-xs text-slate-500 flex items-center gap-1">
            <FileText className="h-3.5 w-3.5 text-teal-600" /> Docs Processed
          </div>
          <div className="text-2xl font-bold text-slate-900 mt-1">{m.total_documents_processed}</div>
        </div>
        <div className="mg-card p-4">
          <div className="text-xs text-slate-500">Entities Detected</div>
          <div className="text-2xl font-bold text-slate-900 mt-1">{m.sensitive_entities_detected}</div>
        </div>
        <div className="mg-card p-4">
          <div className="text-xs text-slate-500 flex items-center gap-1">
            <EyeOff className="h-3.5 w-3.5 text-amber-600" /> Entities Masked
          </div>
          <div className="text-2xl font-bold text-amber-600 mt-1">{m.entities_masked}</div>
        </div>
        <div className="mg-card p-4">
          <div className="text-xs text-slate-500 flex items-center gap-1">
            <Lock className="h-3.5 w-3.5 text-blue-600" /> Entities Encrypted
          </div>
          <div className="text-2xl font-bold text-blue-600 mt-1">{m.entities_encrypted}</div>
        </div>
        <div className="mg-card p-4">
          <div className="text-xs text-slate-500 flex items-center gap-1">
            <Ban className="h-3.5 w-3.5 text-rose-600" /> Entities Discarded
          </div>
          <div className="text-2xl font-bold text-rose-600 mt-1">{m.entities_discarded}</div>
        </div>
        <div className="mg-card p-4">
          <div className="text-xs text-slate-500 flex items-center gap-1">
            <Brain className="h-3.5 w-3.5 text-emerald-600" /> Approved Memories
          </div>
          <div className="text-2xl font-bold text-emerald-600 mt-1">{m.approved_memories_stored}</div>
        </div>
        <div className="mg-card p-4">
          <div className="text-xs text-slate-500 flex items-center gap-1">
            <ShieldCheck className="h-3.5 w-3.5 text-teal-700" /> Average MSS
          </div>
          <div className="text-2xl font-bold text-teal-700 mt-1">{m.average_mss}</div>
        </div>
      </div>

      {/* Distribution Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="mg-card p-5">
          <h2 className="text-base font-semibold text-slate-900 mb-4">Sensitivity Distribution (MSS 0-10)</h2>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.sensitivity_distribution}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="band" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                <Tooltip />
                <Bar dataKey="count" fill="#2563eb" radius={[8, 8, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="mg-card p-5">
          <h2 className="text-base font-semibold text-slate-900 mb-4">Privacy Action Distribution</h2>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.policy_distribution}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="action" tick={{ fontSize: 12 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                <Tooltip />
                <Bar dataKey="count" fill="#0d9488" radius={[8, 8, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Document-Level Privacy Analysis Table */}
      <div className="mg-card overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-100">
          <h2 className="text-base font-semibold text-slate-900">Document-Level Privacy Analysis</h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Entity detections, confidence scores, MSS ratings, classifications, and enforcement reasons without exposing raw values.
          </p>
        </div>
        {data.document_privacy_analysis.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No document entity analyses recorded yet. Upload a PDF or image in Medical Documents.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="px-4 py-3">Document</th>
                  <th className="px-4 py-3">Entity Type</th>
                  <th className="px-4 py-3">Confidence</th>
                  <th className="px-4 py-3">MSS</th>
                  <th className="px-4 py-3">Classification</th>
                  <th className="px-4 py-3">Action</th>
                  <th className="px-4 py-3">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.document_privacy_analysis.map((row) => {
                  const actionVal = row.action || row.policy_action || "MASK";
                  const reasonVal = row.reason || row.decision_reason || "";
                  return (
                    <tr key={row.id}>
                      <td className="px-4 py-3 text-xs font-medium text-slate-700 max-w-[160px] truncate">
                        {row.document_name || "Document"}
                      </td>
                      <td className="px-4 py-3 font-semibold text-slate-900 text-xs">{row.entity_type}</td>
                      <td className="px-4 py-3 text-xs text-slate-600">{Math.round(row.confidence * 100)}%</td>
                      <td className="px-4 py-3 font-semibold text-slate-800">{row.mss_score}</td>
                      <td className="px-4 py-3 text-xs text-slate-700">{row.classification}</td>
                      <td className="px-4 py-3">
                        <StatusBadge value={actionVal} />
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600 max-w-md">{reasonVal}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Memory Policy Decision Table */}
      <div className="mg-card overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-100">
          <h2 className="text-base font-semibold text-slate-900">Memory Policy Decisions</h2>
        </div>
        {data.decisions_table.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No memory decisions recorded yet.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="px-4 py-3">Memory Description</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">MSS</th>
                  <th className="px-4 py-3">Policy Action</th>
                  <th className="px-4 py-3">Encrypted</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Created</th>
                  <th className="px-4 py-3">Expires</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.decisions_table.map((row) => (
                  <tr key={row.memory_id}>
                    <td className="px-4 py-3 font-medium text-slate-900 max-w-xs truncate">
                      {row.memory_description}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">{row.category}</td>
                    <td className="px-4 py-3 font-semibold text-slate-800">{row.sensitivity_score}</td>
                    <td className="px-4 py-3">
                      <StatusBadge value={row.policy_action} />
                    </td>
                    <td className="px-4 py-3 text-xs">
                      {row.encryption_status ? (
                        <span className="text-blue-700 font-semibold">Yes (AES-256-GCM)</span>
                      ) : (
                        <span className="text-slate-500">No</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge value={row.memory_status} />
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-500">
                      {new Date(row.created_date).toLocaleDateString()}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-500">
                      {row.expiration_date ? new Date(row.expiration_date).toLocaleDateString() : "N/A"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
