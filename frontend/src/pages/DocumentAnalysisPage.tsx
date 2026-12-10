import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertCircle, ArrowLeft, Ban, EyeOff, Lock, ShieldCheck } from "lucide-react";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { StatusBadge } from "../components/StatusBadge";
import { api, extractErrorMessage } from "../services/api";
import type { DocumentAnalysisReport } from "../types";

export const DocumentAnalysisPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const [report, setReport] = useState<DocumentAnalysisReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      if (!id) return;
      try {
        const res = await api.get<DocumentAnalysisReport>(`/api/documents/${id}/analysis`);
        setReport(res.data);
      } catch (err) {
        setError(extractErrorMessage(err, "Failed to load document privacy analysis."));
      } finally {
        setLoading(false);
      }
    };
    void load();
  }, [id]);

  if (loading) return <LoadingSpinner label="Loading document privacy analysis..." />;
  if (error || !report) {
    return (
      <div className="mg-card p-6 border-rose-200 bg-rose-50 text-rose-700 flex items-center gap-2">
        <AlertCircle className="h-5 w-5" />
        <span>{error || "Analysis unavailable."}</span>
      </div>
    );
  }

  const { document: doc, detected_categories, action_counts, safe_redacted_preview, entity_analyses } = report;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <Link to="/documents" className="inline-flex items-center gap-1.5 text-xs font-medium text-teal-700 hover:underline mb-2">
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Medical Documents
          </Link>
          <h1 className="text-2xl font-bold text-slate-900">Document Privacy Analysis</h1>
          <p className="text-sm text-slate-500 mt-1">
            {doc.original_filename} &middot; Encrypted original preserved separately from MemoryGuard AI memory.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge value={doc.processing_status} />
          <span className="rounded-full bg-teal-50 border border-teal-200 px-3 py-1 text-xs font-semibold text-teal-800">
            Document MSS: {doc.sensitivity_score ?? "N/A"} / 10
          </span>
        </div>
      </div>

      {/* Protection Action Counts */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        <div className="mg-card p-4">
          <div className="text-xs text-slate-500 flex items-center gap-1">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" /> Stored (Low)
          </div>
          <div className="text-2xl font-bold text-emerald-600 mt-1">{action_counts.STORE ?? 0}</div>
        </div>
        <div className="mg-card p-4">
          <div className="text-xs text-slate-500 flex items-center gap-1">
            <EyeOff className="h-3.5 w-3.5 text-amber-600" /> Masked
          </div>
          <div className="text-2xl font-bold text-amber-600 mt-1">{action_counts.MASK ?? 0}</div>
        </div>
        <div className="mg-card p-4">
          <div className="text-xs text-slate-500 flex items-center gap-1">
            <Lock className="h-3.5 w-3.5 text-blue-600" /> Encrypted (AES-256-GCM)
          </div>
          <div className="text-2xl font-bold text-blue-600 mt-1">{action_counts.ENCRYPT ?? 0}</div>
        </div>
        <div className="mg-card p-4">
          <div className="text-xs text-slate-500 flex items-center gap-1">
            <Ban className="h-3.5 w-3.5 text-rose-600" /> Discarded
          </div>
          <div className="text-2xl font-bold text-rose-600 mt-1">{action_counts.DISCARD ?? 0}</div>
        </div>
      </div>

      {/* Detected Categories & Safe Redacted Preview */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="mg-card p-5 space-y-3">
          <h2 className="text-base font-semibold text-slate-900">Detected Sensitive Categories</h2>
          {detected_categories.length === 0 ? (
            <p className="text-sm text-slate-500">No sensitive categories detected.</p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {detected_categories.map((cat) => (
                <span key={cat} className="rounded-full bg-slate-100 border border-slate-200 px-3 py-1 text-xs font-medium text-slate-800">
                  {cat.replace(/_/g, " ")}
                </span>
              ))}
            </div>
          )}
          <div className="pt-3 border-t border-slate-100 space-y-1.5 text-xs text-slate-600">
            <div><span className="font-semibold text-slate-800">Extraction Method:</span> {doc.extraction_method || "N/A"}</div>
            <div><span className="font-semibold text-slate-800">Classification:</span> {(doc.classification_label || doc.document_type).replace(/_/g, " ")}</div>
            <div><span className="font-semibold text-slate-800">Approved AI Memories:</span> {doc.detected_entity_summary?.memories_stored ?? 0}</div>
          </div>
        </div>

        <div className="lg:col-span-2 mg-card p-5 space-y-3">
          <h2 className="text-base font-semibold text-slate-900">Safe Redacted Preview</h2>
          <p className="text-xs text-slate-500">
            Sensitive values are replaced with typed placeholders or partial masks before leaving the privacy boundary.
          </p>
          <div className="rounded-xl bg-slate-50 border border-slate-200 p-4 text-xs font-mono text-slate-800 whitespace-pre-wrap max-h-64 overflow-y-auto">
            {safe_redacted_preview || "No machine-readable text available."}
          </div>
        </div>
      </div>

      {/* Entity-Level Breakdown */}
      <div className="mg-card overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-100">
          <h2 className="text-base font-semibold text-slate-900">Entity-Level MSS &amp; Policy Decisions</h2>
        </div>
        {entity_analyses.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No sensitive entities detected in this document.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="px-4 py-3">Entity Type</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Confidence</th>
                  <th className="px-4 py-3">MSS</th>
                  <th className="px-4 py-3">Classification</th>
                  <th className="px-4 py-3">Protection Action</th>
                  <th className="px-4 py-3">Protected Label</th>
                  <th className="px-4 py-3">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {entity_analyses.map((ent) => (
                  <tr key={ent.id}>
                    <td className="px-4 py-3 font-semibold text-slate-900 text-xs">{ent.entity_type}</td>
                    <td className="px-4 py-3 text-xs text-slate-600">{ent.sensitivity_category.replace(/_/g, " ")}</td>
                    <td className="px-4 py-3 text-xs text-slate-600">{Math.round(ent.confidence * 100)}%</td>
                    <td className="px-4 py-3 font-semibold text-slate-900">{ent.mss_score}</td>
                    <td className="px-4 py-3 text-xs text-slate-700">{ent.classification}</td>
                    <td className="px-4 py-3">
                      <StatusBadge value={ent.policy_action || "MASK"} />
                    </td>
                    <td className="px-4 py-3 text-xs font-mono text-slate-700">{ent.redacted_label}</td>
                    <td className="px-4 py-3 text-xs text-slate-600 max-w-sm">{ent.decision_reason}</td>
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
