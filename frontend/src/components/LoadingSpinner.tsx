import React from "react";
import { Loader2 } from "lucide-react";

export const LoadingSpinner: React.FC<{ label?: string }> = ({ label = "Loading..." }) => (
  <div className="flex flex-col items-center justify-center py-14 text-slate-500">
    <Loader2 className="h-7 w-7 animate-spin text-teal-600 mb-3" />
    <p className="text-sm font-medium">{label}</p>
  </div>
);
