# AegisAI

AegisAI is a FastAPI service for guarded LLM execution and document-backed RAG, with a React frontend, Neon Postgres, Redis, and Ollama.

## First-time setup

1. Install Docker Desktop and Ollama.
2. Copy `.env.example` to `backend/.env` if that file does not already exist. Set `DATABASE_URL` to your Neon connection string. Keep the password private and do not commit `backend/.env`.
3. Generate a private `AUTH_JWT_SECRET_KEY` of at least 32 characters and set it in `backend/.env`. Keep `AUTH_COOKIE_SECURE=false` only for local HTTP development; set it to `true` behind HTTPS.
4. Review migration preconditions before changing Neon. Migration `001` changes the vector dimension and requires `document_chunks` to be empty; it is already applied on the Neon branch named `DB V1`, so do not rerun it there. For any other database, follow its safety notes and stop if the table contains data. For an empty database, run `000_base_document_chunks.sql` first, then `001` to `003`. Apply `002_gateway_audit_logs.sql` and `003_users_and_projects.sql` only if their tables do not already exist. The sample config disables startup DDL for the shared database.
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

7. Check `http://localhost:5000/health`, then open `http://localhost:5000/docs`.

Call `POST /api/v1/auth/bootstrap` once to create the initial administrator. `AUTH_REQUIRED` defaults to `false`: API routes are public, and the bootstrap administrator is used as the shared owner for project creation. Signup still derives roles from the selected position, but admin approval endpoints are public in this mode. Set `AUTH_REQUIRED=true` and configure `AUTH_JWT_SECRET_KEY` to require signed sessions and role checks.

Set `VITE_API_URL=http://localhost:5000/api/v1` in `frontend/.env.local` to connect the React app to the backend. In public mode, no session cookie is required. When `AUTH_REQUIRED=true`, the frontend uses the HTTP-only session cookie; notebook and command-line clients can send a bearer token.

Docker Compose starts the Celery worker alongside the API. It connects to Ollama on the host through `host.docker.internal`. The frontend development server is expected at `http://localhost:5173`.

## Run the API without Docker

From `backend/`, create and activate a virtual environment, install the service requirements, then start Uvicorn:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
uvicorn app.main:app --reload --port 5000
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
