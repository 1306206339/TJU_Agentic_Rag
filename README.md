# TJU_Agentic_Rag
服务于天津大学的校园知识检索


A production-minded starter project for an **enterprise Agentic RAG** system following this backbone:

**Data governance & eval → Task recognition & clarification → Query enhancement & stepwise retrieval → Evidence governance & reranking → Stateful Hybrid Planner → Permission control & guarded tool execution → Result verification & audit loop**

## Tech stack

- **FastAPI** for the API layer
- **LangGraph** for stateful workflow orchestration
- **Chroma** for local persistent vector retrieval
- **PostgreSQL / SQLite (dev fallback)** for metadata, session state, and audit logs
- **OPA (Open Policy Agent)** for authorization decisions
- **Redis (optional)** for short-term session cache
- **Docker Compose** for local infra

## What is included

- FastAPI app with `/api/v1/healthz`, `/api/v1/query`, `/api/v1/graph`
- LangGraph workflow with explicit task state
- Query rewriting + multi-query retrieval
- Evidence scoring based on relevance, freshness, authority, and permission fit
- LLM planner loop: retrieve -> rerank -> plan -> optional retrieve_more -> rerank -> final action
- Guarded tool execution with OPA + local fallback
- Audit logging to SQLAlchemy DB
- Demo ingestion and offline evaluation scripts
- OPA sample Rego policy
- Simple tests for router/rewriter logic

## Quick start

```bash
cp .env.example .env
docker compose up -d postgres opa
python -m venv .venv
source .venv/bin/activate
pip install -e .
python scripts/seed_demo_data.py
uvicorn app.main:app --reload
```

To enable LLM multi-query rewriting later, fill the following in `.env`:

```bash
ENABLE_LLM_MULTI_QUERY=true
OPENAI_API_KEY=your_api_key
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-5-mini
```

To enable local `bge-reranker-v2-m3` reranking later, fill the following in `.env`:

```bash
ENABLE_MODEL_RERANKER=true
RERANKER_MODEL_NAME=BAAI/bge-reranker-v2-m3
RERANKER_TOP_N=20
RERANKER_MAX_LENGTH=512
# RERANKER_DEVICE=cuda
RERANKER_MODEL_WEIGHT=0.65
```

To enable the campus MCP tools for public info, drafts, and service links:

```bash
ENABLE_CAMPUS_MCP_TOOLS=true
CAMPUS_MCP_TRANSPORT=stdio
CAMPUS_MCP_SERVER_SCRIPT=mcp_servers/campus_assistant_server.py
```

Open:

- API docs: `http://localhost:8000/docs`
- Chat console: `http://localhost:8000/api/v1/chat`
- Debug console: `http://localhost:8000/api/v1/debug`
- OPA playground: `http://localhost:8181`
- Chroma persistence path: `./.chroma`

## Example request

```bash
curl -X POST http://localhost:8000/api/v1/query   -H 'Content-Type: application/json'   -d '{
    "query": "比较最新差旅制度和去年的FAQ里关于酒店报销上限是否一致",
    "session_id": "demo-session",
    "user": {
      "user_id": "u_001",
      "role": "employee",
      "department": "finance"
    }
  }'
```

## Campus data and access

The repository includes the service catalog and evaluation fixtures. Generated Wiki
pages, chunks, local databases, Chroma indexes and credentials stay on the host.
To build the campus index from a fresh checkout, run these commands from the root
with the project installed and access to the public Wiki.

```bash
python scripts/discover_tjubot_urls.py
python scripts/crawl_tjubot_pages.py
python scripts/parse_tjubot_pages.py
python scripts/build_tjubot_chunks.py
python scripts/ingest_tjubot_chunks.py
```

Use `student` or `staff` with department `campus` for the campus corpus. The finance
example uses `employee` with department `finance`. Internal documents require both
role and department membership. Public documents are readable by all roles.
The demo API accepts user identity and role from the request body. Authenticate users
and inject verified identity attributes at a trusted gateway before external deployment.

Use the same embedding model for ingestion and query. For offline smoke tests,
set `EMBEDDING_MODEL_NAME=deterministic` and use a separate `CHROMA_PATH`.
These vectors cannot measure semantic quality. Check logs for model load failures.

## Confirmation and session storage

Call `POST /api/v1/query` with a request such as the following.

```json
{
  "query": "帮我生成报修草稿，宿舍空调坏了",
  "session_id": "repair-demo",
  "user": {"user_id": "s01", "role": "student", "department": "campus"}
}
```

After reviewing the preview, send the same `session_id` and `user` plus the returned
`confirmation_id` to `POST /api/v1/confirm`. A new query in the same user session
supersedes the previous preview. Confirmation consumes the ID before execution
and checks policy again. If execution fails, request a fresh preview before retrying.
Repair drafts are available to students, staff, employees and managers. Ticket
drafts require a manager. Neither draft submits a real ticket.

Redis is optional. SQL stores the durable conversation history. New databases
have a unique constraint on `task_sessions(session_id, user_id)`. For existing
databases, check for duplicates and resolve them before adding the index.

```sql
SELECT session_id, user_id, COUNT(*) FROM task_sessions
GROUP BY session_id, user_id HAVING COUNT(*) > 1;
CREATE UNIQUE INDEX IF NOT EXISTS uq_task_sessions_session_user
ON task_sessions(session_id, user_id);
```

Run isolated tests with `pip install -e '.[dev]'` and `python -m pytest -q`.
The test suite uses temporary storage and disables external model calls.

## Formal eval and public data sync

Run the formal evaluation suite:

```bash
python scripts/run_formal_eval.py
```

Refresh public campus contacts and library info from official pages:

```bash
python scripts/sync_campus_public_data.py
```
