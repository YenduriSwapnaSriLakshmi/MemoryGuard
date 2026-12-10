import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertCircle, Eye, FileText, ShieldCheck, Trash2, Upload, X } from "lucide-react";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { StatusBadge } from "../components/StatusBadge";
import { api, extractErrorMessage } from "../services/api";
import type { HealthcareDocument } from "../types";

const DOC_TYPES = [
  { value: "medical_report", label: "Medical Report" },
  { value: "prescription", label: "Prescription" },
  { value: "lab_report", label: "Blood Test / Lab Report" },
  { value: "scan_report", label: "Scan Report" },
  { value: "hospital_bill", label: "Hospital Bill" },
  { value: "discharge_summary", label: "Discharge Summary" },
  { value: "insurance_policy", label: "Insurance Policy Document" },
  { value: "claim_form", label: "Insurance Claim Form" },
  { value: "registration_form", label: "Patient Registration Form" },
  { value: "other", label: "Other Supporting Document" },
];

export const DocumentsPage: React.FC = () => {
  const [documents, setDocuments] = useState<HealthcareDocument[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [docType, setDocType] = useState("medical_report");
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewMime, setPreviewMime] = useState<string>("");
  const [previewTitle, setPreviewTitle] = useState<string>("");

  const loadDocuments = async () => {
    try {
      const res = await api.get<HealthcareDocument[]>("/api/documents");
      setDocuments(res.data);
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to load documents."));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadDocuments();
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, []);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) return;
    setUploading(true);
    setError(null);
    try {
      const formData = new FormData();
      formData.append("file", selectedFile);
      formData.append("document_type", docType);
      await api.post("/api/documents/upload", formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setSelectedFile(null);
      await loadDocuments();
    } catch (err) {
      setError(extractErrorMessage(err, "Document upload failed."));
    } finally {
      setUploading(false);
    }
  };

  const handlePreview = async (doc: HealthcareDocument) => {
    setError(null);
    try {
      const res = await api.get(`/api/documents/${doc.id}/preview`, { responseType: "blob" });
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      const blobUrl = URL.createObjectURL(res.data);
      setPreviewUrl(blobUrl);
      setPreviewMime(doc.mime_type);
      setPreviewTitle(doc.original_filename);
    } catch (err) {
      setError(extractErrorMessage(err, "Unable to preview document."));
    }
  };

  const handleDelete = async (id: string) => {
    setError(null);
    try {
      await api.delete(`/api/documents/${id}`);
      await loadDocuments();
    } catch (err) {
      setError(extractErrorMessage(err, "Failed to delete document."));
    }
  };

  if (loading) return <LoadingSpinner label="Loading medical documents..." />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Medical &amp; Insurance Documents</h1>
        <p className="text-sm text-slate-500 mt-1">
          Upload PDF, JPG, or PNG documents. Originals remain encrypted at rest for you, while extracted entities are scored (MSS) and protected (STORE, MASK, ENCRYPT, DISCARD) before entering AI memory.
        </p>
      </div>

      {error && (
        <div className="mg-card p-4 border-rose-200 bg-rose-50 text-rose-700 flex items-center gap-2 text-sm">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Upload Form */}
      <form onSubmit={handleUpload} className="mg-card p-6 space-y-4">
        <h2 className="text-base font-semibold text-slate-900">Upload Healthcare or Insurance Document</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-end">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">Document Category</label>
            <select value={docType} onChange={(e) => setDocType(e.target.value)} className="mg-input">
              {DOC_TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">File (PDF, JPG, PNG · Max 10 MB)</label>
            <input
              type="file"
              accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
              onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
              className="mg-input py-2"
              required
            />
          </div>
          <div>
            <button type="submit" disabled={uploading || !selectedFile} className="mg-btn-primary w-full">
              <Upload className="h-4 w-4" />
              <span>{uploading ? "Processing & Protecting..." : "Upload & Protect"}</span>
            </button>
          </div>
        </div>
      </form>

      {/* Documents List */}
      <div className="mg-card overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-100">
          <h2 className="text-base font-semibold text-slate-900">Uploaded Documents ({documents.length})</h2>
        </div>
        {documents.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">
            No medical documents uploaded yet.
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {documents.map((doc) => (
              <div key={doc.id} className="p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
                <div className="space-y-1.5 min-w-0 flex-1">
                  <div className="flex items-center gap-2.5 flex-wrap">
                    <FileText className="h-4 w-4 text-teal-700 shrink-0" />
                    <span className="font-semibold text-slate-900 text-sm truncate">{doc.original_filename}</span>
                    <StatusBadge value={doc.processing_status} />
                    {doc.classification_label && (
                      <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                        {doc.classification_label.replace(/_/g, " ")}
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-slate-500">
                    {(doc.file_size_bytes / 1024).toFixed(1)} KB &middot; Method:{" "}
                    {doc.extraction_method || "pending"} &middot; Entities detected:{" "}
                    {doc.detected_entity_summary?.total_entities ?? 0} &middot; MSS:{" "}
                    {doc.sensitivity_score !== null && doc.sensitivity_score !== undefined
                      ? `${doc.sensitivity_score}/10`
                      : "N/A"}
                  </div>
                  {doc.redacted_summary && (
                    <div className="rounded-xl bg-slate-50 border border-slate-200/70 p-3 text-xs text-slate-700 font-mono whitespace-pre-wrap">
                      {doc.redacted_summary}
                    </div>
                  )}
                </div>
                <div className="flex items-center gap-2 shrink-0 flex-wrap">
                  <Link
                    to={`/documents/${doc.id}/analysis`}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-teal-200 bg-teal-50 px-3 py-2 text-xs font-medium text-teal-800 hover:bg-teal-100"
                  >
                    <ShieldCheck className="h-3.5 w-3.5" />
                    <span>Privacy Analysis</span>
                  </Link>
                  <button type="button" onClick={() => void handlePreview(doc)} className="mg-btn-secondary text-xs">
                    <Eye className="h-3.5 w-3.5" />
                    <span>Original</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDelete(doc.id)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700 hover:bg-rose-100"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    <span>Delete</span>
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Preview Modal */}
      {previewUrl && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="mg-card w-full max-w-4xl h-[85vh] flex flex-col overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
              <span className="font-semibold text-slate-900 text-sm truncate">{previewTitle}</span>
              <button
                type="button"
                onClick={() => {
                  URL.revokeObjectURL(previewUrl);
                  setPreviewUrl(null);
                }}
                className="p-1 text-slate-500 hover:text-slate-900"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="flex-1 bg-slate-100 p-2 overflow-auto flex items-center justify-center">
              {previewMime === "application/pdf" ? (
                <iframe src={previewUrl} title={previewTitle} className="w-full h-full rounded-lg border-0" />
              ) : (
                <img src={previewUrl} alt={previewTitle} className="max-w-full max-h-full object-contain rounded-lg" />
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
