from app.core.config import Settings
from app.domain.embeddings.base import EmbeddingProvider
from app.domain.embeddings.disabled import DisabledEmbeddingProvider
from app.domain.embeddings.google_genai import GoogleGenAiEmbeddingProvider


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    if settings.knowledge_embedding_provider == "google_genai":
        return GoogleGenAiEmbeddingProvider(settings)
    return DisabledEmbeddingProvider()
