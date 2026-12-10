import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  AlertCircle,
  ArrowRight,
  Ban,
  Bot,
  Brain,
  FileText,
  Lock,
  ShieldCheck,
} from "lucide-react";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { StatusBadge } from "../components/StatusBadge";
import { api, extractErrorMessage } from "../services/api";
import type { DashboardData } from "../types";

export const DashboardPage: React.FC = () => {
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      try {
        const res = await api.get<DashboardData>("/api/dashboard");
        setData(res.data);
      } catch (err) {
        setError(extractErrorMessage(err, "Unable to load dashboard."));
      } finally {
        setLoading(false);
      }
    };
    void load();
  }, []);

  if (loading) return <LoadingSpinner label="Loading your healthcare privacy dashboard..." />;
  if (error || !data) {
    return (
      <div className="mg-card p-6 border-rose-200 bg-rose-50 text-rose-700 flex items-center gap-3">
        <AlertCircle className="h-5 w-5 shrink-0" />
        <span>{error || "Dashboard unavailable."}</span>
      </div>
    );
  }

  const { stats } = data;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            Welcome back, {data.user.full_name}
          </h1>
          <p className="text-sm text-slate-500 mt-1">
            Privacy-aware healthcare document workspace and AI memory protection overview.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Link to="/documents" className="mg-btn-secondary">
            <FileText className="h-4 w-4" />
            <span>Upload Document</span>
          </Link>
          <Link to="/assistant" className="mg-btn-primary">
            <Bot className="h-4 w-4" />
            <span>Open AI Assistant</span>
          </Link>
        </div>
      </div>

      {/* Hero Banner */}
      <div className="mg-card p-6 bg-gradient-to-r from-teal-700 to-blue-700 text-white border-0 shadow-md">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="space-y-2">
            <div className="inline-flex items-center gap-2 rounded-full bg-white/15 px-3 py-1 text-xs font-medium">
              <ShieldCheck className="h-3.5 w-3.5" />
              <span>MemoryGuard Privacy Layer Active</span>
            </div>
            <h2 className="text-xl font-bold">Protected Healthcare AI Workspace</h2>
            <p className="text-sm text-teal-100 max-w-2xl">
              Your uploaded medical documents remain separated from conversational memory, sensitive identifiers are scored with MSS, and credentials are automatically discarded.
            </p>
          </div>
          <Link
            to="/privacy-dashboard"
            className="rounded-xl bg-white text-teal-800 px-4 py-2.5 text-sm font-semibold shrink-0 hover:bg-teal-50 transition"
          >
            View Privacy Dashboard
          </Link>
        </div>
      </div>

      {/* Real DB Stats */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="mg-card p-5 flex items-center justify-between">
          <div>
            <div className="text-xs font-medium text-slate-500">Medical Documents</div>
            <div className="text-2xl font-bold text-slate-900 mt-1">{stats.total_documents}</div>
          </div>
          <div className="h-10 w-10 rounded-xl bg-teal-50 text-teal-700 flex items-center justify-center">
            <FileText className="h-5 w-5" />
          </div>
        </div>

        <div className="mg-card p-5 flex items-center justify-between">
          <div>
            <div className="text-xs font-medium text-slate-500">Active Memories</div>
            <div className="text-2xl font-bold text-slate-900 mt-1">{stats.active_memories}</div>
          </div>
          <div className="h-10 w-10 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center">
            <Brain className="h-5 w-5" />
          </div>
        </div>

        <div className="mg-card p-5 flex items-center justify-between">
          <div>
            <div className="text-xs font-medium text-slate-500">Encrypted Memories</div>
            <div className="text-2xl font-bold text-blue-600 mt-1">{stats.encrypted_memories}</div>
          </div>
          <div className="h-10 w-10 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center">
            <Lock className="h-5 w-5" />
          </div>
        </div>

        <div className="mg-card p-5 flex items-center justify-between">
          <div>
            <div className="text-xs font-medium text-slate-500">Discarded Secrets</div>
            <div className="text-2xl font-bold text-rose-600 mt-1">{stats.discarded_attempts}</div>
          </div>
          <div className="h-10 w-10 rounded-xl bg-rose-50 text-rose-600 flex items-center justify-center">
            <Ban className="h-5 w-5" />
          </div>
        </div>
      </div>

      {/* Recent Activities */}
      <div className="mg-card overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
          <h2 className="text-base font-semibold text-slate-900">Recent Activities</h2>
          <Link to="/audit-logs" className="text-xs font-semibold text-teal-700 hover:underline flex items-center gap-1">
            <span>View audit logs</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
        {data.recent_activities.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No document uploads or privacy events recorded yet.
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {data.recent_activities.map((item) => (
              <div key={item.id} className="px-6 py-4 flex items-center justify-between gap-4">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="h-9 w-9 rounded-xl bg-slate-100 text-slate-600 flex items-center justify-center shrink-0">
                    {item.type === "document" ? <FileText className="h-4 w-4" /> : <Activity className="h-4 w-4" />}
                  </div>
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-slate-900 truncate">{item.title}</div>
                    <div className="text-xs text-slate-500">
                      {new Date(item.timestamp).toLocaleString()}
                    </div>
                  </div>
                </div>
                <StatusBadge value={item.status} />
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
