# Roamy Vibes - Backend (FastAPI)

Layers: `api -> schemas -> services -> repositories -> database`
AI flow: `api -> services -> ai/agents -> ai/rag -> ai/vector_store -> ai/llm`

## Run

    python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env
    uvicorn app.main:app --reload --port 8000

- API docs: http://localhost:8000/docs
- Tables are created automatically on startup. No seed files.
- First Super Admin = `SUPERADMIN_EMAIL` / `SUPERADMIN_PASSWORD` from `.env`.
- Tests: `pytest`

## Folders

| Folder | Purpose |
|---|---|
| app/config | settings, logging |
| app/api | routes (v1), dependencies (auth + permission checks) |
| app/schemas | request/response validation (Pydantic) |
| app/services | business logic (pricing, wizard, leads, bookings) |
| app/repositories | all database queries |
| app/models | SQLAlchemy tables |
| app/database | engine, session, auto table creation |
| app/exceptions | error classes and handlers |
| ai/agents | travel agent (chat), voice agent later |
| ai/rag | ingestion, retriever, FAQ knowledge base |
| ai/embeddings, ai/vector_store, ai/llm | pluggable AI components (mock by default) |
| ai/prompts | prompt templates and guardrails |
