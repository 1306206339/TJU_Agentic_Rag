from __future__ import annotations

from typing import Any

import chromadb

from app.core.config import get_settings
from app.retrieval.embeddings import BgeM3Embedder
from app.retrieval.metadata import build_chroma_metadata, decode_json_field, normalize_document


class ChromaStore:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.client = chromadb.PersistentClient(path=self.settings.chroma_path)
        self.embedder = BgeM3Embedder()
        self._collection: Any | None = None

    def get_collection(self) -> Any:
        if self._collection is None:
            self._collection = self.client.get_or_create_collection(
                name=self.settings.chroma_collection,
                metadata={"hnsw:space": "cosine"},
            )
        return self._collection

    def upsert_documents(self, documents: list[dict[str, Any]]) -> None:
        collection = self.get_collection()
        max_batch_size = int(self.client.get_max_batch_size())
        ids: list[str] = []
        documents_text: list[str] = []
        metadatas: list[dict[str, Any]] = []

        for doc in documents:
            normalized = normalize_document(doc)
            ids.append(str(normalized["id"]))
            documents_text.append(normalized["text"])
            metadatas.append(build_chroma_metadata(normalized))

        for start in range(0, len(ids), max_batch_size):
            end = start + max_batch_size
            batch_texts = documents_text[start:end]
            collection.upsert(
                ids=ids[start:end],
                documents=batch_texts,
                embeddings=self.embedder.embed_documents(batch_texts),
                metadatas=metadatas[start:end],
            )

    def search(
        self,
        query: str,
        limit: int,
        department: str | None = None,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        collection = self.get_collection()
        where = self._build_where_clause(department=department, filters=filters or {})
        results = collection.query(
            query_embeddings=[self.embedder.embed(query)],
            n_results=limit,
            where=where,
            include=["documents", "metadatas", "distances"],
        )

        ids = results.get("ids", [[]])[0]
        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]

        formatted: list[dict[str, Any]] = []
        for doc_id, text, metadata, distance in zip(ids, documents, metadatas, distances):
            payload = metadata or {}
            score = max(0.0, 1.0 - float(distance))
            nested_metadata = decode_json_field(payload.get("metadata_json"), default={})
            if not isinstance(nested_metadata, dict):
                nested_metadata = {}
            nested_metadata = {
                **nested_metadata,
                "tags": decode_json_field(payload.get("tags_json"), default=[]),
                "images": decode_json_field(payload.get("images_json"), default=[]),
                "allowed_roles": decode_json_field(payload.get("allowed_roles_json"), default=[]),
                "allowed_departments": decode_json_field(payload.get("allowed_departments_json"), default=[]),
                "entity_names": decode_json_field(payload.get("entity_names_json"), default=[]),
                "campuses": decode_json_field(payload.get("campuses_json"), default=[]),
            }
            formatted.append(
                {
                    "doc_id": str(doc_id),
                    "title": payload.get("title", str(doc_id)),
                    "snippet": (text or "")[:300],
                    "source": payload.get("source", "unknown"),
                    "score": score,
                    "authority": int(payload.get("authority", 1)),
                    "freshness_days": int(payload.get("freshness_days", 9999)),
                    "metadata": {
                        **payload,
                        "metadata": nested_metadata,
                    },
                }
            )
        return formatted

    def _build_where_clause(self, *, department: str | None, filters: dict[str, Any]) -> dict[str, Any] | None:
        conditions: list[dict[str, Any]] = []
        if department:
            conditions.append({"department": department})

        if filters.get("topic"):
            conditions.append({"topic": str(filters["topic"])})
        if filters.get("category"):
            conditions.append({"category": str(filters["category"])})
        if filters.get("doc_type"):
            conditions.append({"doc_type": str(filters["doc_type"])})
        if filters.get("campus"):
            campus_alias = {"北洋园": "peiyang", "卫津路": "weijin", "六里台": "liulitai"}.get(
                str(filters["campus"]),
                str(filters["campus"]),
            )
            conditions.append({"primary_campus": campus_alias})

        if not conditions:
            return None
        if len(conditions) == 1:
            return conditions[0]
        return {"$and": conditions}
