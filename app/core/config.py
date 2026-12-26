from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = Field(default="Enterprise Agentic RAG", alias="APP_NAME")
    env: str = Field(default="dev", alias="ENV")
    api_v1_prefix: str = Field(default="/api/v1", alias="API_V1_PREFIX")
    database_url: str = Field(default="sqlite:///./agentic_rag.db", alias="DATABASE_URL")

    chroma_path: str = Field(default="./.chroma", alias="CHROMA_PATH")
    chroma_collection: str = Field(default="enterprise_kb", alias="CHROMA_COLLECTION")
    embedding_dim: int = Field(default=1024, alias="EMBEDDING_DIM")
    embedding_model_name: str = Field(default="BAAI/bge-m3", alias="EMBEDDING_MODEL_NAME")
    retrieval_chunks_path: str = Field(
        default="data/wiki_tjubot/chunks/chunks.jsonl",
        alias="RETRIEVAL_CHUNKS_PATH",
    )
    hybrid_dense_weight: float = Field(default=0.6, alias="HYBRID_DENSE_WEIGHT")
    hybrid_sparse_weight: float = Field(default=0.4, alias="HYBRID_SPARSE_WEIGHT")
    hybrid_candidate_limit: int = Field(default=20, alias="HYBRID_CANDIDATE_LIMIT")
    hybrid_rrf_k: int = Field(default=60, alias="HYBRID_RRF_K")
    enable_llm_task_routing: bool = Field(default=False, alias="ENABLE_LLM_TASK_ROUTING")
    llm_task_router_timeout_seconds: float = Field(default=8.0, alias="LLM_TASK_ROUTER_TIMEOUT_SECONDS")
    llm_task_router_confidence_threshold: float = Field(
        default=0.7,
        alias="LLM_TASK_ROUTER_CONFIDENCE_THRESHOLD",
    )
    enable_llm_intent_recognition: bool = Field(default=False, alias="ENABLE_LLM_INTENT_RECOGNITION")
    llm_intent_timeout_seconds: float = Field(default=8.0, alias="LLM_INTENT_TIMEOUT_SECONDS")
    llm_intent_confidence_threshold: float = Field(default=0.7, alias="LLM_INTENT_CONFIDENCE_THRESHOLD")
    enable_llm_multi_query: bool = Field(default=False, alias="ENABLE_LLM_MULTI_QUERY")
    market_admin_id: str = Field(default="", alias="MARKET_ADMIN_ID")
    openai_model: str = Field(default="gpt-5-mini", alias="OPENAI_MODEL")
    llm_planner_timeout_seconds: float = Field(default=20.0, alias="LLM_PLANNER_TIMEOUT_SECONDS")
    llm_multi_query_max_queries: int = Field(default=3, alias="LLM_MULTI_QUERY_MAX_QUERIES")
    llm_multi_query_timeout_seconds: float = Field(default=10.0, alias="LLM_MULTI_QUERY_TIMEOUT_SECONDS")
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    openai_base_url: str = Field(default="https://api.openai.com/v1", alias="OPENAI_BASE_URL")
    enable_model_reranker: bool = Field(default=False, alias="ENABLE_MODEL_RERANKER")
    reranker_model_name: str = Field(default="BAAI/bge-reranker-v2-m3", alias="RERANKER_MODEL_NAME")
    reranker_top_n: int = Field(default=20, alias="RERANKER_TOP_N")
    reranker_max_length: int = Field(default=512, alias="RERANKER_MAX_LENGTH")
    reranker_device: str | None = Field(default=None, alias="RERANKER_DEVICE")
    reranker_model_weight: float = Field(default=0.65, alias="RERANKER_MODEL_WEIGHT")
    enable_campus_mcp_tools: bool = Field(default=True, alias="ENABLE_CAMPUS_MCP_TOOLS")
    campus_mcp_transport: str = Field(default="stdio", alias="CAMPUS_MCP_TRANSPORT")
    campus_mcp_server_script: str = Field(
        default="mcp_servers/campus_assistant_server.py",
        alias="CAMPUS_MCP_SERVER_SCRIPT",
    )

    opa_url: str = Field(default="http://localhost:8181", alias="OPA_URL")
    opa_policy_path: str = Field(default="/v1/data/agent/authz/allow", alias="OPA_POLICY_PATH")

    default_top_k: int = Field(default=8, alias="DEFAULT_TOP_K")
    enable_write_tools: bool = Field(default=False, alias="ENABLE_WRITE_TOOLS")
    default_approval_role: str = Field(default="manager", alias="DEFAULT_APPROVAL_ROLE")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    redis_url: str | None = Field(default=None, alias="REDIS_URL")
    redis_session_ttl_seconds: int = Field(default=86400, alias="REDIS_SESSION_TTL_SECONDS")
    short_term_memory_window: int = Field(default=10, alias="SHORT_TERM_MEMORY_WINDOW")
    long_term_memory_window: int = Field(default=50, alias="LONG_TERM_MEMORY_WINDOW")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
