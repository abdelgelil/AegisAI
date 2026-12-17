# AegisAI

AegisAI is a FastAPI service for guarded LLM execution and document-backed RAG, with a React frontend, Neon Postgres, Redis, and Ollama.

## First-time setup

1. Install Docker Desktop and Ollama.
2. Copy `.env.example` to `ai-engine/.env` if that file does not already exist. Set `DATABASE_URL` to your Neon connection string. Keep the password private and do not commit `ai-engine/.env`.
3. Generate a private `AUTH_JWT_SECRET_KEY` of at least 32 characters and set it in `ai-engine/.env`. Keep `AUTH_COOKIE_SECURE=false` only for local HTTP development; set it to `true` behind HTTPS.
4. Review migration preconditions before changing Neon. Migration `001` changes the vector dimension and requires `document_chunks` to be empty; it is already applied on the Neon branch named `DB V1`, so do not rerun it there. For any other database, follow its safety notes and stop if the table contains data. Apply `002_gateway_audit_logs.sql` and `003_users_and_projects.sql` only if their tables do not already exist. The sample config disables startup DDL for the shared database.
5. Pull the local models used by the defaults:

   ```powershell
   ollama pull llama3.2
   ollama pull nomic-embed-text
   ollama pull qwen2.5:3b
   ```

6. Start the API and Redis:

   ```powershell
   docker compose up --build
   ```

7. Check `http://localhost:8000/health`, then open `http://localhost:8000/docs`.

On a new database, call `POST /api/v1/auth/bootstrap` once from a trusted local network to create the initial administrator. After that, users can sign up; auditor and administrator role requests remain pending until an administrator approves them at `/api/v1/auth/users/pending`.

For the React app's real auth mode, set `VITE_API_URL=http://localhost:8000/api/v1` in `frontend/.env.local`. The frontend sends requests with credentials so the browser includes the HTTP-only session cookie. The API also accepts a bearer token for notebook and command-line clients.

Docker Compose starts the Celery worker alongside the API. It connects to Ollama on the host through `host.docker.internal`. The frontend development server is expected at `http://localhost:5173`.

## Run the API without Docker

From `ai-engine/`, create and activate a virtual environment, install the service requirements, then start Uvicorn:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Run Redis, Neon Postgres, and Ollama separately for this mode. Set `REDIS_URL` to the local Redis instance and set `OLLAMA_BASE_URL` to the Ollama server. Apply the database migrations before using document or RAG endpoints.

## Main API routes

- `GET /health` checks that the API process is responding.
- `GET /healthz` checks Postgres, pgvector, and Redis.
- `POST /api/v1/llm/execute` runs guarded local or BYOK completion.
- `POST /api/v1/llm/validate-key` checks a provider key.
- `POST /api/v1/documents/upload` ingests a TXT, Markdown, or PDF file.
- `POST /api/v1/rag/query` retrieves project chunks and returns an answer with security and hallucination telemetry.

## Evaluation

The evaluation notebook and frozen baseline are under `evaluation/`. See [evaluation/README.md](evaluation/README.md) for the evaluation workflow.
