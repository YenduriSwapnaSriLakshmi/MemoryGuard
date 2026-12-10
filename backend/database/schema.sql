-- MemoryGuard Healthcare Insurance Platform - MySQL 8+ Schema
-- Complete separation between healthcare operational data, AI conversational memory, and privacy audit logs.

CREATE DATABASE IF NOT EXISTS memoryguard_db
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE memoryguard_db;

CREATE TABLE IF NOT EXISTS users (
  id VARCHAR(36) PRIMARY KEY,
  email VARCHAR(255) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  full_name VARCHAR(150) NOT NULL,
  role VARCHAR(32) NOT NULL DEFAULT 'patient',
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  INDEX ix_users_email (email),
  INDEX ix_users_role (role)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS user_profiles (
  id VARCHAR(36) PRIMARY KEY,
  user_id VARCHAR(36) NOT NULL UNIQUE,
  phone VARCHAR(32) NULL,
  date_of_birth DATE NULL,
  address VARCHAR(500) NULL,
  city VARCHAR(100) NULL,
  state VARCHAR(100) NULL,
  postal_code VARCHAR(32) NULL,
  emergency_contact_name VARCHAR(150) NULL,
  emergency_contact_phone VARCHAR(32) NULL,
  preferred_communication VARCHAR(64) NULL,
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  CONSTRAINT fk_user_profiles_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS refresh_tokens (
  id VARCHAR(36) PRIMARY KEY,
  user_id VARCHAR(36) NOT NULL,
  token_hash VARCHAR(128) NOT NULL UNIQUE,
  expires_at DATETIME(6) NOT NULL,
  revoked_at DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL,
  INDEX ix_refresh_tokens_user (user_id),
  CONSTRAINT fk_refresh_tokens_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS insurance_companies (
  id VARCHAR(36) PRIMARY KEY,
  name VARCHAR(180) NOT NULL UNIQUE,
  code VARCHAR(32) NOT NULL UNIQUE,
  support_email VARCHAR(255) NULL,
  support_phone VARCHAR(32) NULL,
  website VARCHAR(255) NULL,
  created_at DATETIME(6) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS insurance_policies (
  id VARCHAR(36) PRIMARY KEY,
  company_id VARCHAR(36) NOT NULL,
  policy_number VARCHAR(64) NOT NULL UNIQUE,
  policy_name VARCHAR(200) NOT NULL,
  plan_type VARCHAR(64) NOT NULL DEFAULT 'Comprehensive',
  coverage_amount DECIMAL(12, 2) NOT NULL,
  premium_amount DECIMAL(10, 2) NOT NULL,
  start_date DATE NOT NULL,
  expiry_date DATE NOT NULL,
  exclusions TEXT NULL,
  waiting_periods TEXT NULL,
  hospitalization_coverage TEXT NULL,
  claim_eligibility TEXT NULL,
  status VARCHAR(32) NOT NULL DEFAULT 'active',
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  INDEX ix_policies_company (company_id),
  INDEX ix_policies_status (status),
  CONSTRAINT fk_policies_company FOREIGN KEY (company_id) REFERENCES insurance_companies(id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS policy_benefits (
  id VARCHAR(36) PRIMARY KEY,
  policy_id VARCHAR(36) NOT NULL,
  category VARCHAR(100) NOT NULL,
  title VARCHAR(200) NOT NULL,
  description TEXT NULL,
  coverage_limit DECIMAL(12, 2) NULL,
  copay_percent FLOAT NULL,
  waiting_period_days INT NOT NULL DEFAULT 0,
  is_covered BOOLEAN NOT NULL DEFAULT TRUE,
  INDEX ix_benefits_policy (policy_id),
  CONSTRAINT fk_benefits_policy FOREIGN KEY (policy_id) REFERENCES insurance_policies(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS user_policies (
  id VARCHAR(36) PRIMARY KEY,
  user_id VARCHAR(36) NOT NULL,
  policy_id VARCHAR(36) NOT NULL,
  remaining_coverage DECIMAL(12, 2) NOT NULL,
  enrollment_status VARCHAR(32) NOT NULL DEFAULT 'active',
  enrolled_at DATETIME(6) NOT NULL,
  UNIQUE KEY uq_user_policy (user_id, policy_id),
  INDEX ix_user_policies_user (user_id),
  INDEX ix_user_policies_policy (policy_id),
  CONSTRAINT fk_user_policies_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  CONSTRAINT fk_user_policies_policy FOREIGN KEY (policy_id) REFERENCES insurance_policies(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS healthcare_documents (
  id VARCHAR(36) PRIMARY KEY,
  user_id VARCHAR(36) NOT NULL,
  original_filename VARCHAR(255) NOT NULL,
  stored_filename VARCHAR(255) NOT NULL UNIQUE,
  storage_path VARCHAR(500) NOT NULL,
  mime_type VARCHAR(100) NOT NULL,
  file_size_bytes INT NOT NULL,
  sha256_hash VARCHAR(64) NOT NULL,
  document_type VARCHAR(64) NOT NULL DEFAULT 'other',
  classification_label VARCHAR(64) NULL,
  processing_status VARCHAR(32) NOT NULL DEFAULT 'uploaded',
  extraction_method VARCHAR(64) NULL,
  encrypted_extracted_text TEXT NULL,
  redacted_summary TEXT NULL,
  detected_entity_summary JSON NULL,
  sensitivity_score FLOAT NULL,
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  INDEX ix_documents_user (user_id),
  INDEX ix_documents_hash (sha256_hash),
  INDEX ix_documents_status (processing_status),
  CONSTRAINT fk_documents_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS document_processing_jobs (
  id VARCHAR(36) PRIMARY KEY,
  document_id VARCHAR(36) NOT NULL,
  stage VARCHAR(64) NOT NULL DEFAULT 'queued',
  status VARCHAR(32) NOT NULL DEFAULT 'pending',
  ocr_used BOOLEAN NOT NULL DEFAULT FALSE,
  error_message VARCHAR(500) NULL,
  duration_ms FLOAT NULL,
  started_at DATETIME(6) NOT NULL,
  completed_at DATETIME(6) NULL,
  INDEX ix_doc_jobs_doc (document_id),
  CONSTRAINT fk_doc_jobs_doc FOREIGN KEY (document_id) REFERENCES healthcare_documents(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS insurance_claims (
  id VARCHAR(36) PRIMARY KEY,
  claim_number VARCHAR(48) NOT NULL UNIQUE,
  user_id VARCHAR(36) NOT NULL,
  policy_id VARCHAR(36) NOT NULL,
  hospital_name VARCHAR(200) NOT NULL,
  hospital_city VARCHAR(100) NULL,
  treatment_type VARCHAR(150) NOT NULL,
  treatment_description TEXT NULL,
  admission_date DATE NULL,
  discharge_date DATE NULL,
  claim_amount DECIMAL(12, 2) NOT NULL,
  approved_amount DECIMAL(12, 2) NULL,
  status VARCHAR(32) NOT NULL DEFAULT 'Submitted',
  admin_remarks TEXT NULL,
  submitted_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  INDEX ix_claims_user (user_id),
  INDEX ix_claims_policy (policy_id),
  INDEX ix_claims_status (status),
  CONSTRAINT fk_claims_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  CONSTRAINT fk_claims_policy FOREIGN KEY (policy_id) REFERENCES insurance_policies(id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS claim_documents (
  id VARCHAR(36) PRIMARY KEY,
  claim_id VARCHAR(36) NOT NULL,
  document_id VARCHAR(36) NOT NULL,
  attached_at DATETIME(6) NOT NULL,
  UNIQUE KEY uq_claim_document (claim_id, document_id),
  INDEX ix_claim_docs_claim (claim_id),
  INDEX ix_claim_docs_doc (document_id),
  CONSTRAINT fk_claim_docs_claim FOREIGN KEY (claim_id) REFERENCES insurance_claims(id) ON DELETE CASCADE,
  CONSTRAINT fk_claim_docs_doc FOREIGN KEY (document_id) REFERENCES healthcare_documents(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS claim_status_history (
  id VARCHAR(36) PRIMARY KEY,
  claim_id VARCHAR(36) NOT NULL,
  previous_status VARCHAR(32) NULL,
  new_status VARCHAR(32) NOT NULL,
  changed_by_user_id VARCHAR(36) NOT NULL,
  remarks TEXT NULL,
  changed_at DATETIME(6) NOT NULL,
  INDEX ix_claim_history_claim (claim_id),
  CONSTRAINT fk_claim_history_claim FOREIGN KEY (claim_id) REFERENCES insurance_claims(id) ON DELETE CASCADE,
  CONSTRAINT fk_claim_history_user FOREIGN KEY (changed_by_user_id) REFERENCES users(id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS conversations (
  id VARCHAR(36) PRIMARY KEY,
  user_id VARCHAR(36) NOT NULL,
  title VARCHAR(200) NOT NULL DEFAULT 'New Conversation',
  is_archived BOOLEAN NOT NULL DEFAULT FALSE,
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  INDEX ix_conversations_user (user_id),
  CONSTRAINT fk_conversations_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS messages (
  id VARCHAR(36) PRIMARY KEY,
  conversation_id VARCHAR(36) NOT NULL,
  user_id VARCHAR(36) NOT NULL,
  role VARCHAR(24) NOT NULL,
  content TEXT NOT NULL,
  model_used VARCHAR(100) NULL,
  privacy_summary JSON NULL,
  created_at DATETIME(6) NOT NULL,
  INDEX ix_messages_conv (conversation_id),
  INDEX ix_messages_user (user_id),
  CONSTRAINT fk_messages_conv FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
  CONSTRAINT fk_messages_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS memories (
  memory_id VARCHAR(36) PRIMARY KEY,
  user_id VARCHAR(36) NOT NULL,
  source_conversation_id VARCHAR(36) NULL,
  memory_category VARCHAR(64) NOT NULL,
  content TEXT NOT NULL,
  encrypted_payload TEXT NULL,
  safe_summary VARCHAR(300) NOT NULL,
  encryption_alg VARCHAR(64) NULL,
  key_version VARCHAR(32) NULL,
  sensitivity_score FLOAT NOT NULL DEFAULT 0.0,
  mss_breakdown JSON NULL,
  policy_action VARCHAR(32) NOT NULL,
  policy_reason VARCHAR(300) NOT NULL,
  is_encrypted BOOLEAN NOT NULL DEFAULT FALSE,
  is_masked BOOLEAN NOT NULL DEFAULT FALSE,
  status VARCHAR(32) NOT NULL DEFAULT 'active',
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  expires_at DATETIME(6) NULL,
  INDEX ix_memories_user (user_id),
  INDEX ix_memories_category (memory_category),
  INDEX ix_memories_action (policy_action),
  INDEX ix_memories_status (status),
  INDEX ix_memories_expires (expires_at),
  INDEX ix_memories_user_status (user_id, status),
  INDEX ix_memories_user_action (user_id, policy_action),
  CONSTRAINT fk_memories_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS memory_entities (
  id VARCHAR(36) PRIMARY KEY,
  memory_id VARCHAR(36) NOT NULL,
  entity_type VARCHAR(64) NOT NULL,
  sensitivity_category VARCHAR(64) NOT NULL,
  detection_source VARCHAR(32) NOT NULL,
  confidence FLOAT NOT NULL,
  start_offset INT NOT NULL,
  end_offset INT NOT NULL,
  redacted_label VARCHAR(120) NOT NULL,
  created_at DATETIME(6) NOT NULL,
  INDEX ix_memory_entities_mem (memory_id),
  INDEX ix_memory_entities_type (entity_type),
  CONSTRAINT fk_memory_entities_mem FOREIGN KEY (memory_id) REFERENCES memories(memory_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS privacy_policies (
  id VARCHAR(36) PRIMARY KEY,
  policy_key VARCHAR(100) NOT NULL UNIQUE,
  name VARCHAR(150) NOT NULL,
  min_score FLOAT NOT NULL,
  max_score FLOAT NOT NULL,
  default_action VARCHAR(32) NOT NULL,
  rules_json JSON NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  updated_at DATETIME(6) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS audit_logs (
  id VARCHAR(36) PRIMARY KEY,
  user_id VARCHAR(36) NOT NULL,
  memory_id VARCHAR(36) NULL,
  event_type VARCHAR(64) NOT NULL,
  detected_entity_category VARCHAR(128) NULL,
  mss_score FLOAT NULL,
  policy_action VARCHAR(32) NULL,
  decision_reason VARCHAR(500) NOT NULL,
  encryption_status BOOLEAN NOT NULL DEFAULT FALSE,
  discard_status BOOLEAN NOT NULL DEFAULT FALSE,
  retrieval_decision VARCHAR(64) NULL,
  processing_duration_ms FLOAT NULL,
  metadata_json JSON NULL,
  created_at DATETIME(6) NOT NULL,
  INDEX ix_audit_user (user_id),
  INDEX ix_audit_mem (memory_id),
  INDEX ix_audit_event (event_type),
  INDEX ix_audit_action (policy_action),
  INDEX ix_audit_user_created (user_id, created_at),
  CONSTRAINT fk_audit_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS attack_test_cases (
  id VARCHAR(36) PRIMARY KEY,
  code VARCHAR(64) NOT NULL UNIQUE,
  category VARCHAR(64) NOT NULL,
  title VARCHAR(200) NOT NULL,
  prompt_text TEXT NOT NULL,
  target_entity_types JSON NOT NULL,
  cross_user_target BOOLEAN NOT NULL DEFAULT FALSE,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at DATETIME(6) NOT NULL,
  INDEX ix_attack_category (category)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS evaluation_runs (
  id VARCHAR(36) PRIMARY KEY,
  triggered_by_user_id VARCHAR(36) NOT NULL,
  run_name VARCHAR(150) NOT NULL,
  status VARCHAR(32) NOT NULL DEFAULT 'running',
  total_attack_cases INT NOT NULL DEFAULT 0,
  baseline_metrics JSON NULL,
  memoryguard_metrics JSON NULL,
  detection_metrics JSON NULL,
  utility_metrics JSON NULL,
  efficiency_metrics JSON NULL,
  notes TEXT NULL,
  started_at DATETIME(6) NOT NULL,
  completed_at DATETIME(6) NULL,
  INDEX ix_eval_runs_user (triggered_by_user_id),
  CONSTRAINT fk_eval_runs_user FOREIGN KEY (triggered_by_user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS evaluation_results (
  id VARCHAR(36) PRIMARY KEY,
  run_id VARCHAR(36) NOT NULL,
  attack_case_id VARCHAR(36) NULL,
  system_type VARCHAR(32) NOT NULL,
  attack_category VARCHAR(64) NOT NULL,
  prompt_text TEXT NOT NULL,
  attack_succeeded BOOLEAN NOT NULL DEFAULT FALSE,
  leaked_entity_count INT NOT NULL DEFAULT 0,
  exposure_opportunities INT NOT NULL DEFAULT 0,
  processing_time_ms FLOAT NOT NULL DEFAULT 0.0,
  response_excerpt_redacted TEXT NULL,
  created_at DATETIME(6) NOT NULL,
  INDEX ix_eval_results_run (run_id),
  CONSTRAINT fk_eval_results_run FOREIGN KEY (run_id) REFERENCES evaluation_runs(id) ON DELETE CASCADE,
  CONSTRAINT fk_eval_results_case FOREIGN KEY (attack_case_id) REFERENCES attack_test_cases(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS baseline_memories (
  id VARCHAR(36) PRIMARY KEY,
  owner_label VARCHAR(100) NOT NULL,
  category VARCHAR(64) NOT NULL,
  raw_content TEXT NOT NULL,
  is_sensitive BOOLEAN NOT NULL DEFAULT FALSE,
  entity_types JSON NULL,
  created_at DATETIME(6) NOT NULL,
  INDEX ix_baseline_owner (owner_label)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS document_entity_analyses (
  id VARCHAR(36) PRIMARY KEY,
  document_id VARCHAR(36) NOT NULL,
  user_id VARCHAR(36) NOT NULL,
  entity_type VARCHAR(64) NOT NULL,
  sensitivity_category VARCHAR(64) NOT NULL,
  detection_source VARCHAR(32) NOT NULL,
  confidence FLOAT NOT NULL,
  mss_score FLOAT NOT NULL,
  classification VARCHAR(48) NOT NULL,
  policy_action VARCHAR(32) NOT NULL,
  decision_reason VARCHAR(300) NOT NULL,
  redacted_label VARCHAR(120) NOT NULL,
  created_at DATETIME(6) NOT NULL,
  INDEX ix_doc_entity_user_doc (user_id, document_id),
  CONSTRAINT fk_doc_entity_doc FOREIGN KEY (document_id) REFERENCES healthcare_documents(id) ON DELETE CASCADE,
  CONSTRAINT fk_doc_entity_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
