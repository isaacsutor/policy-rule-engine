import re
from collections.abc import Callable
from typing import Any

from app.integrations.google_adk.schemas import SemanticEvaluationPacket

_TOKEN_RE = re.compile(r"[A-Za-z0-9_\-]+")


def _tokens(value: str) -> set[str]:
    return {token.casefold() for token in _TOKEN_RE.findall(value) if len(token) > 2}


class EvaluationToolset:
    """Builds invocation-scoped, read-only ADK function tools."""

    def __init__(self, packet: SemanticEvaluationPacket) -> None:
        self.packet = packet
        self._source_index = {
            (chunk.source_id, chunk.chunk_id): chunk for chunk in packet.source_chunks
        }

    @property
    def allowed_tool_names(self) -> set[str]:
        return {
            "list_related_sections",
            "search_authoritative_sources",
            "get_source_chunk",
            "get_document_facts",
            "get_prior_rule_results",
        }

    def functions(self) -> list[Callable[..., dict[str, Any]]]:
        packet = self.packet
        source_index = self._source_index
        precedence = {
            authority: rank for rank, authority in enumerate(packet.authority.precedence)
        }

        def list_related_sections(
            section_type_key: str | None = None,
            max_results: int = 20,
        ) -> dict[str, Any]:
            """List related document sections available to this evaluation.

            Args:
                section_type_key: Optional exact section type filter.
                max_results: Maximum number of sections to return, from 1 to 50.
            """
            limit = max(1, min(max_results, 50))
            sections = [
                section
                for section in packet.related_sections
                if section_type_key is None
                or section.section_type_key == section_type_key
            ][:limit]
            return {
                "sections": [section.model_dump(mode="json") for section in sections],
                "count": len(sections),
            }

        def search_authoritative_sources(
            query: str,
            authority_classes: list[str] | None = None,
            max_results: int = 5,
        ) -> dict[str, Any]:
            """Search the pre-approved source chunks supplied for this evaluation.

            Args:
                query: Terms describing the claim or obligation to support.
                authority_classes: Optional exact authority classes to include.
                max_results: Maximum results to return, from 1 to 20.
            """
            query_tokens = _tokens(query)
            allowed_classes = set(authority_classes or [])
            scored: list[tuple[int, int, str, str, Any]] = []
            for chunk in packet.source_chunks:
                if allowed_classes and chunk.authority_class not in allowed_classes:
                    continue
                searchable = " ".join(
                    value
                    for value in (chunk.title or "", chunk.text)
                    if value
                )
                overlap = len(query_tokens & _tokens(searchable))
                authority_rank = precedence.get(
                    chunk.authority_class or "",
                    len(precedence) + 1,
                )
                scored.append(
                    (
                        -overlap,
                        authority_rank,
                        chunk.source_id,
                        chunk.chunk_id,
                        chunk,
                    )
                )
            scored.sort(key=lambda item: item[:4])
            limit = max(1, min(max_results, 20))
            selected = [item[-1] for item in scored[:limit] if -item[0] > 0]
            if not selected:
                selected = [item[-1] for item in scored[:limit]]
            return {
                "query": query,
                "results": [
                    {
                        "source_id": chunk.source_id,
                        "chunk_id": chunk.chunk_id,
                        "title": chunk.title,
                        "authority_class": chunk.authority_class,
                        "location": chunk.location,
                        "excerpt": chunk.text[:4000],
                    }
                    for chunk in selected
                ],
            }

        def get_source_chunk(source_id: str, chunk_id: str) -> dict[str, Any]:
            """Retrieve one exact source chunk by source and chunk identifier."""
            chunk = source_index.get((source_id, chunk_id))
            if chunk is None:
                return {
                    "found": False,
                    "source_id": source_id,
                    "chunk_id": chunk_id,
                }
            return {"found": True, "chunk": chunk.model_dump(mode="json")}

        def get_document_facts(keys: list[str] | None = None) -> dict[str, Any]:
            """Retrieve normalized document facts prepared by deterministic extractors."""
            if not keys:
                return {"facts": packet.document_facts}
            return {
                "facts": {
                    key: packet.document_facts[key]
                    for key in keys
                    if key in packet.document_facts
                }
            }

        def get_prior_rule_results(rule_keys: list[str] | None = None) -> dict[str, Any]:
            """Retrieve prior checklist results supplied to this evaluation."""
            results = packet.prior_rule_results
            if rule_keys:
                allowed = set(rule_keys)
                results = [item for item in results if item.get("rule_key") in allowed]
            return {"results": results[:100]}

        return [
            list_related_sections,
            search_authoritative_sources,
            get_source_chunk,
            get_document_facts,
            get_prior_rule_results,
        ]
