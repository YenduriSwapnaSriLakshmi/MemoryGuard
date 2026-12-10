# MemoryGuard: A Privacy-Aware Memory Framework for AI Agents in Healthcare Insurance Systems

MemoryGuard Healthcare is a full-stack healthcare insurance management platform featuring an integrated conversational AI assistant protected by an independent **MemoryGuard Privacy Layer** between the AI agent and persistent conversational memory.

> **Research & Regulatory Disclaimer**: Memory Sensitivity Score (MSS) is a research scoring mechanism proposed for this MemoryGuard project and is not an existing industry standard. Furthermore, implementing technical controls (Argon2, JWT, Fernet encryption, redaction, and audit logging) does **not** by itself constitute HIPAA certification or regulatory compliance; production healthcare deployment additionally requires legal governance, Business Associate Agreements (BAAs), KMS-backed key rotation, TLS termination, and organizational security audits.

---

## 1. System Architecture

```text
USER
  ↓
HEALTHCARE INSURANCE INTERFACE (React + Vite + TypeScript + Tailwind)
  ↓
AI AGENT (backend/agent/*)
  ↓  [Never accesses raw memory tables directly]
MEMORYGUARD PRIVACY LAYER
  ├── Memory Analyzer               (backend/memory/analyzer.py)
  ├── Regex-Based Detection         (backend/detection/regex_detector.py)
  ├── spaCy NER + Presidio          (backend/detection/ner_detector.py)
  ├── Hybrid Detection Engine       (backend/detection/detector.py)
  ├── Memory Sensitivity Score      (backend/privacy/mss.py)
  ├── Configurable Policy Engine    (backend/privacy/policy_engine.py + backend/config/privacy_policies.json)
  ├── Authenticated Encryption      (backend/privacy/encryption.py - Fernet)
  ├── Memory Lifecycle Manager      (backend/memory/lifecycle.py)
  ├── Privacy-Aware Retrieval       (backend/memory/retrieval_manager.py)
  └── Sanitized Audit Logger        (backend/audit/audit_logger.py)
  ↓
MYSQL 8+ DATABASE (Operational Healthcare Tables | Conversational Memory | Sanitized Audit Logs)
```

Key architectural guarantees:
- **Strict Separation**: Healthcare operational data (`insurance_policies`, `insurance_claims`, `healthcare_documents`), AI conversational memory (`memories`), and audit logs (`audit_logs`) are stored in separate normalized tables.
- **No Auto-PHI Memory Pollution**: OCR-extracted document text is encrypted in `healthcare_documents` and is never automatically written to long-term conversational memory.
- **Zero Raw-Secret Logging**: Audit logs and API responses never expose plaintext passwords, API keys, raw encrypted payloads, or unredacted PHI.

---

## 2. Prerequisites

- **Python**: 3.11+ (tested on Python 3.12.3)
- **Node.js**: 18+ / 20+ and npm
- **MySQL**: 8.0+
- **Tesseract OCR** (required for JPG/PNG and scanned PDF OCR):
  - Windows: Install from [UB-Mannheim Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) and set `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` in `.env` (or add to `PATH`).
  - Ubuntu/Debian: `sudo apt-get install tesseract-ocr`
  - macOS: `brew install tesseract`

---

## 3. Environment & Key Configuration

1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
2. Generate strong secrets (never commit `.env` or hardcode keys):
   - **JWT Secret**:
     ```bash
     python -c "import secrets; print(secrets.token_urlsafe(48))"
     ```
   - **Fernet Encryption Key**:
     ```bash
     python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
     ```
3. Set `JWT_SECRET_KEY` and `MEMORYGUARD_ENCRYPTION_KEY` in `.env`.

---

## 4. MySQL Configuration & Database Initialization

1. Create the MySQL database and user (MySQL 8+):
   ```sql
   CREATE DATABASE IF NOT EXISTS memoryguard_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   CREATE USER IF NOT EXISTS 'memoryguard_user'@'localhost' IDENTIFIED BY 'YOUR_STRONG_DB_PASSWORD';
   GRANT ALL PRIVILEGES ON memoryguard_db.* TO 'memoryguard_user'@'localhost';
   FLUSH PRIVILEGES;
   ```
2. Update `DATABASE_URL` in `.env`:
   ```env
   DATABASE_URL=mysql+pymysql://memoryguard_user:YOUR_STRONG_DB_PASSWORD@localhost:3306/memoryguard_db
   ```
3. Run Alembic migrations (or apply `backend/database/schema.sql`):
   ```bash
   alembic upgrade head
   ```
4. Seed synthetic policies, privacy rules, attack fixtures, and synthetic dev sample accounts:
   ```bash
   python -m backend.database.init_db
   ```
   Synthetic sample accounts created in development mode (`APP_ENV != production`):
   - **Patient**: `patient.demo@memoryguard-synthetic.example` (default dev password via `SEED_PATIENT_PASSWORD` or `Patient@12345`)
   - **Admin**: `admin.demo@memoryguard-synthetic.example` (default dev password via `SEED_ADMIN_PASSWORD` or `Admin@12345`)

---

## 5. Backend Setup & Startup

```bash
cd memoryguard
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
python -m spacy download en_core_web_sm

uvicorn backend.app:app --reload --host 0.0.0.0 --port 8000
```

Interactive OpenAPI documentation is available at:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

---

## 6. LLM Provider Configuration

Configure any OpenAI-compatible provider in `.env`:
```env
LLM_PROVIDER=openai_compatible
LLM_API_KEY=your_api_key_here
LLM_MODEL=gpt-4o-mini
LLM_BASE_URL=https://api.openai.com/v1
LLM_DEV_MODE=false
```
- If `LLM_API_KEY` is not set and `LLM_DEV_MODE=false`, `/api/chat` returns HTTP `503` with a clear configuration error.
- For offline UI testing without an external LLM key, set `LLM_DEV_MODE=true`; responses are explicitly labeled as grounded development-mode summaries (never presented as real LLM output).
- For local Ollama: set `LLM_PROVIDER=ollama`, `LLM_BASE_URL=http://localhost:11434/v1`, and `LLM_MODEL=llama3.1`.

---

## 7. Frontend Setup & Startup

```bash
cd memoryguard/frontend
npm install
npm run dev
```
The React + Vite app runs on `http://localhost:5173` and proxies `/api/*` requests to `http://127.0.0.1:8000`.

---

## 8. Running Tests, Attack Simulation & Evaluation

Run the automated backend pytest suite (includes Stage 1–7 unit, integration, and end-to-end tests):
```bash
cd memoryguard
.\.venv\Scripts\python.exe -m pytest tests -v
```

Run frontend TypeScript & Vite production build verification:
```bash
cd memoryguard/frontend
npm run build
```

Run live Attack Simulation & Baseline vs. MemoryGuard Evaluation:
- Via UI: Navigate to **Evaluation** (`/evaluation`) and click **Run Evaluation Benchmark**.
- Via API:
  ```bash
  POST /api/evaluation/run
  GET  /api/evaluation/results
  GET  /api/evaluation/results/{id}
  ```

---

## 9. REST API Reference Summary

- **Auth**: `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/refresh`, `POST /api/auth/logout`, `GET /api/auth/me`, `PUT /api/auth/profile`
- **Healthcare**: `GET /api/dashboard`, `GET /api/companies`, `GET /api/policies`, `GET /api/policies/{id}`, `POST /api/admin/policies`, `PUT /api/admin/policies/{id}`
- **Documents**: `POST /api/documents/upload`, `GET /api/documents`, `GET /api/documents/{id}`, `GET /api/documents/{id}/preview`, `DELETE /api/documents/{id}`
- **Claims**: `POST /api/claims`, `GET /api/claims`, `GET /api/claims/{id}`, `PUT /api/admin/claims/{id}/status`
- **AI & Conversations**: `POST /api/conversations`, `GET /api/conversations`, `GET /api/conversations/{id}`, `DELETE /api/conversations/{id}`, `POST /api/chat`, `POST /api/chat/{conversation_id}/regenerate`
- **Memory & Privacy**: `POST /api/memory/analyze`, `GET /api/memories`, `GET /api/memories/{id}`, `DELETE /api/memories/{id}`, `GET /api/privacy/dashboard`, `GET /api/audit-logs`, `POST /api/admin/maintenance/cleanup-expired`
- **Evaluation**: `POST /api/evaluation/run`, `GET /api/evaluation/results`, `GET /api/evaluation/results/{id}`
