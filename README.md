# Enterprise Agentic RAG Starter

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

- FastAPI app with `/healthz`, `/api/v1/query`, `/api/v1/graph`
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
OPENAI_BASE_URL=https://chatapi.zjt66.top/v1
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

## Suggested next steps

1. Replace the deterministic demo embedder with your production embedding model.
2. Replace demo document loaders with connectors to Confluence/SharePoint/Jira/DB.
3. Add Redis checkpoints and LangGraph persistence for long-running tasks.
4. Add a stronger reranker (cross-encoder or LLM judge) and richer eval datasets.
5. Expand OPA policies and approval workflows for high-risk tools.

## Formal eval and public data sync

Run the formal evaluation suite:

```bash
python scripts/run_formal_eval.py
```

Refresh public campus contacts and library info from official pages:

```bash
python scripts/sync_campus_public_data.py
```

When a tool requires confirmation, first call `/api/v1/query`, then call `/api/v1/confirm` with the returned `confirmation_id`.
