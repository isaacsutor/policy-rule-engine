class DisabledEmbeddingProvider:
    name = "disabled"
    model_name = None
    dimensions = 768

    async def embed_documents(self, texts: list[str]) -> list[list[float] | None]:
        return [None for _ in texts]

    async def embed_query(self, text: str) -> list[float] | None:
        return None
