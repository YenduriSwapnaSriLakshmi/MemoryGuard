import React, { useEffect, useState } from "react";
import { Activity, AlertCircle } from "lucide-react";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { StatusBadge } from "../components/StatusBadge";
import { api, extractErrorMessage } from "../services/api";
import type { AuditLogItem } from "../types";

export const AuditLogsPage: React.FC = () => {
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [actionFilter, setActionFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const pageSize = 20;

  const loadLogs = async () => {
    setLoading(true);
    try {
      const res = await api.get<{ items: AuditLogItem[]; total: number }>("/api/audit-logs", {
        params: {
          page,
          page_size: pageSize,
          ...(actionFilter ? { policy_action: actionFilter } : {}),
        },
      });
      setLogs(res.data.items);
      setTotal(res.data.total);
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load audit logs."));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadLogs();
  }, [page, actionFilter]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Privacy Audit Logs</h1>
          <p className="text-sm text-slate-500 mt-1">
            Tamper-evident record of every MemoryGuard policy, encryption, discard, and retrieval decision. Raw PHI and credentials are never logged.
          </p>
        </div>
        <select
          value={actionFilter}
          onChange={(e) => {
            setPage(1);
            setActionFilter(e.target.value);
          }}
          className="mg-input w-auto min-w-[180px]"
        >
          <option value="">All Actions</option>
          <option value="STORE">STORE</option>
          <option value="MASK">MASK</option>
          <option value="ENCRYPT">ENCRYPT</option>
          <option value="TEMPORARY">TEMPORARY</option>
          <option value="DISCARD">DISCARD</option>
          <option value="DELETE">DELETE</option>
        </select>
      </div>

      {error && (
        <div className="mg-card p-4 border-rose-200 bg-rose-50 text-rose-700 flex items-center gap-2 text-sm">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div className="mg-card overflow-hidden">
        {loading ? (
          <LoadingSpinner label="Loading audit history..." />
        ) : logs.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">
            No audit events recorded yet.
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-3">Timestamp</th>
                    <th className="px-4 py-3">Event</th>
                    <th className="px-4 py-3">Entity Category</th>
                    <th className="px-4 py-3">MSS</th>
                    <th className="px-4 py-3">Action</th>
                    <th className="px-4 py-3">Retrieval</th>
                    <th className="px-4 py-3">Reason</th>
                    <th className="px-4 py-3">Duration</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {logs.map((log) => (
                    <tr key={log.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3 text-xs text-slate-500 whitespace-nowrap">
                        {new Date(log.created_at).toLocaleString()}
                      </td>
                      <td className="px-4 py-3 text-xs font-semibold text-slate-800">
                        <span className="inline-flex items-center gap-1.5">
                          <Activity className="h-3.5 w-3.5 text-teal-600" />
                          <span>{log.event_type}</span>
                        </span>
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600">
                        {log.detected_entity_category || "N/A"}
                      </td>
                      <td className="px-4 py-3 font-semibold text-slate-800">
                        {log.mss_score !== null && log.mss_score !== undefined ? log.mss_score : "N/A"}
                      </td>
                      <td className="px-4 py-3">
                        {log.policy_action ? <StatusBadge value={log.policy_action} /> : <span className="text-xs text-slate-400">N/A</span>}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600">{log.retrieval_decision || "N/A"}</td>
                      <td className="px-4 py-3 text-xs text-slate-700 max-w-xs">{log.decision_reason}</td>
                      <td className="px-4 py-3 text-xs text-slate-500">
                        {log.processing_duration_ms !== null && log.processing_duration_ms !== undefined
                          ? `${log.processing_duration_ms} ms`
                          : "N/A"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="px-5 py-3 border-t border-slate-100 flex items-center justify-between text-xs text-slate-500">
              <span>
                Showing {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, total)} of {total}
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={page === 1}
                  onClick={() => setPage((p) => p - 1)}
                  className="mg-btn-secondary py-1 px-3 text-xs"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={page * pageSize >= total}
                  onClick={() => setPage((p) => p + 1)}
                  className="mg-btn-secondary py-1 px-3 text-xs"
                >
                  Next
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
};
