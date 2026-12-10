import React from "react";

const BADGE_STYLES: Record<string, string> = {
  // Policy actions
  STORE: "bg-emerald-50 text-emerald-700 border-emerald-200",
  MASK: "bg-amber-50 text-amber-700 border-amber-200",
  ENCRYPT: "bg-blue-50 text-blue-700 border-blue-200",
  TEMPORARY: "bg-indigo-50 text-indigo-700 border-indigo-200",
  DISCARD: "bg-rose-50 text-rose-700 border-rose-200",
  // Claim statuses
  Submitted: "bg-sky-50 text-sky-700 border-sky-200",
  "Under Review": "bg-amber-50 text-amber-700 border-amber-200",
  "Documents Required": "bg-orange-50 text-orange-700 border-orange-200",
  Approved: "bg-emerald-50 text-emerald-700 border-emerald-200",
  Settled: "bg-teal-50 text-teal-700 border-teal-200",
  Rejected: "bg-rose-50 text-rose-700 border-rose-200",
  // Generic statuses
  active: "bg-emerald-50 text-emerald-700 border-emerald-200",
  completed: "bg-emerald-50 text-emerald-700 border-emerald-200",
  expired: "bg-slate-100 text-slate-600 border-slate-200",
  failed: "bg-rose-50 text-rose-700 border-rose-200",
};

export const StatusBadge: React.FC<{ value: string; className?: string }> = ({ value, className = "" }) => {
  const style = BADGE_STYLES[value] || "bg-slate-100 text-slate-700 border-slate-200";
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${style} ${className}`}
    >
      {value}
    </span>
  );
};
