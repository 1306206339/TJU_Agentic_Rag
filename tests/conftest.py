"""Keep local credentials, live services and persistent indexes out of pytest."""
import os
from tempfile import TemporaryDirectory

_workspace = TemporaryDirectory(prefix="rag-tests-")
os.environ.update(
    OPENAI_API_KEY="",
    ENABLE_LLM_TASK_ROUTING="false",
    ENABLE_LLM_MULTI_QUERY="false",
    ENABLE_LLM_INTENT_RECOGNITION="false",
    ENABLE_MODEL_RERANKER="false",
    ENABLE_CAMPUS_MCP_TOOLS="true",
    EMBEDDING_MODEL_NAME="deterministic",
    CHROMA_PATH=f"{_workspace.name}/chroma",
    RETRIEVAL_CHUNKS_PATH=f"{_workspace.name}/chunks.jsonl",
    DATABASE_URL=f"sqlite:///{_workspace.name}/test.db",
    REDIS_URL="",
)
