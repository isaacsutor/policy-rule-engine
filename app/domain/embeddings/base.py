from typing import Protocol


class EmbeddingProvider(Protocol):
    name: str
    model_name: str | None
    dimensions: int

    async def embed_documents(self, texts: list[str]) -> list[list[float] | None]:
        ...

    async def embed_query(self, text: str) -> list[float] | None:
        ...
