import asyncio
from typing import Any

from app.core.config import Settings


class GoogleGenAiEmbeddingProvider:
    name = "google_genai"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.model_name = settings.knowledge_embedding_model
        self.dimensions = settings.knowledge_embedding_dimensions

    @staticmethod
    def _load_client() -> Any:
        try:
            from google import genai
        except ImportError as exc:
            raise RuntimeError(
                "google-genai is unavailable. Install the project with the ADK extra."
            ) from exc
        return genai.Client()

    def _embed_one(self, text: str, *, query: bool) -> list[float]:
        client = self._load_client()
        instruction = (
            "Retrieve authoritative policy and guidance passages relevant to this query:\n"
            if query
            else "Represent this authoritative document passage for retrieval:\n"
        )
        result = client.models.embed_content(
            model=self.model_name,
            contents=f"{instruction}{text}",
            config={"output_dimensionality": self.dimensions},
        )
        embeddings = getattr(result, "embeddings", None) or []
        if not embeddings:
            raise RuntimeError("Embedding provider returned no embedding")
        return list(embeddings[0].values)

    async def embed_documents(self, texts: list[str]) -> list[list[float] | None]:
        results: list[list[float] | None] = []
        for text in texts:
            results.append(await asyncio.to_thread(self._embed_one, text, query=False))
        return results

    async def embed_query(self, text: str) -> list[float] | None:
        return await asyncio.to_thread(self._embed_one, text, query=True)
