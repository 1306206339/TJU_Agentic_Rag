import hashlib
import logging
from math import sqrt

from app.core.config import get_settings

logger = logging.getLogger(__name__)

try:
    from sentence_transformers import SentenceTransformer
except ImportError:  # pragma: no cover - optional dependency fallback
    SentenceTransformer = None


class DeterministicEmbedder:
    """
    A deterministic placeholder embedder.

    Replace this with your production embedding service.
    """

    def __init__(self, dim: int | None = None) -> None:
        self.dim = dim or get_settings().embedding_dim

    def embed(self, text: str) -> list[float]:
        values = [0.0] * self.dim
        normalized = text.strip().lower().encode("utf-8")
        digest = hashlib.sha256(normalized).digest()
        for idx in range(self.dim):
            byte = digest[idx % len(digest)]
            values[idx] = ((byte / 255.0) * 2.0) - 1.0
        norm = sqrt(sum(v * v for v in values)) or 1.0
        return [v / norm for v in values]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(text) for text in texts]


class BgeM3Embedder:
    """Use BGE-M3 when available, with deterministic fallback for local dev."""

    def __init__(self) -> None:
        settings = get_settings()
        self.dim = settings.embedding_dim
        self.model_name = settings.embedding_model_name
        self._fallback = DeterministicEmbedder(dim=self.dim)
        self._model = None

        if SentenceTransformer is None:
            logger.warning("sentence-transformers is not installed; falling back to DeterministicEmbedder")
            return

        try:
            self._model = SentenceTransformer(self.model_name, trust_remote_code=True)
        except Exception as exc:  # pragma: no cover - runtime environment dependent
            logger.warning("Failed to load %s, using fallback embedder: %s", self.model_name, exc)
            self._model = None

    def embed(self, text: str) -> list[float]:
        if self._model is None:
            return self._fallback.embed(text)
        vector = self._model.encode(
            text,
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        return vector.tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if self._model is None:
            return self._fallback.embed_documents(texts)
        vectors = self._model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            batch_size=32,
            show_progress_bar=False,
        )
        return vectors.tolist()
