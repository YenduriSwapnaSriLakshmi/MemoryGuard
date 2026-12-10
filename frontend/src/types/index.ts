export type UserRole = "patient" | "admin";

export interface UserProfile {
  phone?: string | null;
  date_of_birth?: string | null;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  postal_code?: string | null;
  emergency_contact_name?: string | null;
  emergency_contact_phone?: string | null;
  preferred_communication?: string | null;
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  profile?: UserProfile | null;
}

export interface DashboardData {
  user: {
    id: string;
    full_name: string;
    role: UserRole;
  };
  stats: {
    total_documents: number;
    active_memories: number;
    encrypted_memories: number;
    discarded_attempts: number;
  };
  recent_activities: {
    id: string;
    type: string;
    title: string;
    status: string;
    timestamp: string;
  }[];
}

export interface HealthcareDocument {
  id: string;
  original_filename: string;
  mime_type: string;
  file_size_bytes: number;
  document_type: string;
  classification_label?: string | null;
  processing_status: string;
  extraction_method?: string | null;
  redacted_summary?: string | null;
  detected_entity_summary?: {
    total_entities: number;
    by_type: Record<string, number>;
    by_action?: Record<string, number>;
    categories?: string[];
    memories_stored?: number;
    memories_discarded?: number;
    warnings: string[];
  } | null;
  sensitivity_score?: number | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentEntityAnalysisItem {
  id: string;
  document_id?: string;
  document_name?: string;
  entity_type: string;
  sensitivity_category: string;
  detection_source?: string;
  confidence: number;
  mss_score: number;
  classification: string;
  policy_action?: string;
  action?: string;
  decision_reason?: string;
  reason?: string;
  redacted_label: string;
  created_at: string;
}

export interface DocumentAnalysisReport {
  document: HealthcareDocument;
  detected_categories: string[];
  action_counts: Record<string, number>;
  safe_redacted_preview: string;
  entity_analyses: DocumentEntityAnalysisItem[];
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  model_used?: string | null;
  is_dev_mode?: boolean;
  privacy_summary?: {
    retrieved_memories_count?: number;
    withheld_protected_count?: number;
    candidates_evaluated?: number;
    decisions?: {
      category: string;
      action: string;
      mss_score: number;
      encrypted: boolean;
      discarded: boolean;
      reason: string;
    }[];
  } | null;
  created_at: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count?: number;
}

export interface ConversationDetail extends ConversationSummary {
  messages: ChatMessage[];
}

export interface MemoryItem {
  memory_id: string;
  memory_category: string;
  safe_summary: string;
  display_content: string;
  sensitivity_score: number;
  mss_breakdown?: Record<string, unknown> | null;
  policy_action: "STORE" | "MASK" | "ENCRYPT" | "TEMPORARY" | "DISCARD";
  policy_reason: string;
  is_encrypted: boolean;
  is_masked: boolean;
  status: string;
  created_at: string;
  updated_at: string;
  expires_at?: string | null;
  entities: {
    id: string;
    entity_type: string;
    sensitivity_category: string;
    detection_source: string;
    confidence: number;
    redacted_label: string;
  }[];
}

export interface PrivacyDashboardData {
  metrics: {
    total_documents_processed: number;
    total_memories: number;
    approved_memories: number;
    approved_memories_stored: number;
    protected_memories: number;
    encrypted_memories: number;
    masked_memories: number;
    temporary_memories: number;
    discarded_attempts: number;
    entities_masked: number;
    entities_encrypted: number;
    entities_discarded: number;
    entities_stored: number;
    sensitive_entities_detected: number;
    average_mss: number;
  };
  sensitivity_distribution: { band: string; count: number }[];
  policy_distribution: { action: string; count: number }[];
  document_privacy_analysis: DocumentEntityAnalysisItem[];
  decisions_table: {
    memory_id: string;
    memory_description: string;
    category: string;
    sensitivity_score: number;
    policy_action: string;
    encryption_status: boolean;
    is_masked: boolean;
    memory_status: string;
    created_date: string;
    expiration_date?: string | null;
  }[];
  recent_audit_events: AuditLogItem[];
}

export interface AuditLogItem {
  id: string;
  user_id?: string;
  memory_id?: string | null;
  event_type: string;
  detected_entity_category?: string | null;
  mss_score?: number | null;
  policy_action?: string | null;
  decision_reason: string;
  encryption_status: boolean;
  discard_status: boolean;
  retrieval_decision?: string | null;
  processing_duration_ms?: number | null;
  created_at: string;
}
