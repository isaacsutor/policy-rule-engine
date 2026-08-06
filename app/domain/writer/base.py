from dataclasses import dataclass
from typing import Any, Protocol

from app.core.authority import AuthorityConfig
from app.domain.schemas.document import DocumentContent
from app.domain.schemas.writer import WriterAgentOutput, WriterRequest
from app.domain.services.knowledge_search import KnowledgeSearchService


@dataclass(slots=True)
class WriterExecutionContext:
    authority_config: AuthorityConfig
    authority_config_key: str
    rule_contract: list[dict[str, Any]]
    prior_document: DocumentContent | None
    knowledge_search: KnowledgeSearchService


class WriterProvider(Protocol):
    name: str

    async def generate(
        self,
        request: WriterRequest,
        context: WriterExecutionContext,
    ) -> WriterAgentOutput:
        ...
