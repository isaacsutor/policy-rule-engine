from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DefinitionEntry, KnowledgeChunk, KnowledgeSource
from app.domain.embeddings import EmbeddingProvider
from app.domain.markdown import parse_markdown
from app.domain.schemas.knowledge import (
    KnowledgeIngestResponse,
    KnowledgeSourceCreate,
    KnowledgeSourceRead,
)

_DEFINITION_HEADING = re.compile(r"\b(definitions?|glossary|terminology)\b", re.IGNORECASE)
_INLINE_DEFINITION = re.compile(
    r"^\s*(?:[-*+]\s+)?(?:\*\*|__)?(?P<term>[A-Za-z][A-Za-z0-9 /_&()'\-]{1,100}?)(?:\*\*|__)?\s*(?::|—|–)\s+(?P<definition>.+?)\s*$"
)


@dataclass(frozen=True, slots=True)
class PreparedChunk:
    chunk_key: str
    ordinal: int
    heading_path: list[str]
    location: dict
    text: str
    metadata: dict


def _split_long_text(text: str, max_chars: int = 6000) -> list[str]:
    if len(text) <= max_chars:
        return [text.strip()] if text.strip() else []
    paragraphs = re.split(r"\n\s*\n", text)
    chunks: list[str] = []
    current: list[str] = []
    length = 0
    for paragraph in paragraphs:
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if current and length + len(paragraph) + 2 > max_chars:
            chunks.append("\n\n".join(current))
            current = []
            length = 0
        if len(paragraph) > max_chars:
            for start in range(0, len(paragraph), max_chars):
                part = paragraph[start : start + max_chars]
                if current:
                    chunks.append("\n\n".join(current))
                    current = []
                    length = 0
                chunks.append(part)
        else:
            current.append(paragraph)
            length += len(paragraph) + 2
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def prepare_chunks(content: str, raw_format: str) -> list[PreparedChunk]:
    prepared: list[PreparedChunk] = []
    ordinal = 0
    if raw_format == "markdown":
        parsed = parse_markdown(content, [])
        if parsed.preamble_markdown:
            for part_index, part in enumerate(_split_long_text(parsed.preamble_markdown), 1):
                prepared.append(
                    PreparedChunk(
                        chunk_key=f"preamble-{part_index}",
                        ordinal=ordinal,
                        heading_path=[],
                        location={"kind": "preamble"},
                        text=part,
                        metadata={},
                    )
                )
                ordinal += 1
        for section in parsed.sections:
            rendered = f"{section.heading_markdown}\n\n{section.body_markdown}".strip()
            for part_index, part in enumerate(_split_long_text(rendered), 1):
                prepared.append(
                    PreparedChunk(
                        chunk_key=f"{section.internal_id}-{part_index}",
                        ordinal=ordinal,
                        heading_path=section.heading_path,
                        location={
                            "heading_path": section.heading_path,
                            "start_line": section.start_line,
                            "end_line": section.end_line,
                            "part": part_index,
                        },
                        text=part,
                        metadata={"heading": section.heading},
                    )
                )
                ordinal += 1
    else:
        for part_index, part in enumerate(_split_long_text(content), 1):
            prepared.append(
                PreparedChunk(
                    chunk_key=f"text-{part_index}",
                    ordinal=ordinal,
                    heading_path=[],
                    location={"part": part_index},
                    text=part,
                    metadata={},
                )
            )
            ordinal += 1
    if not prepared and content.strip():
        prepared.append(
            PreparedChunk(
                chunk_key="content-1",
                ordinal=0,
                heading_path=[],
                location={},
                text=content.strip(),
                metadata={},
            )
        )
    return prepared


def normalize_term(term: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", term.casefold()).split())


def _table_definitions(text: str) -> list[tuple[str, str]]:
    rows = [line.strip() for line in text.splitlines() if line.strip().startswith("|")]
    if len(rows) < 3:
        return []
    headers = [cell.strip().casefold() for cell in rows[0].strip("|").split("|")]
    try:
        term_index = next(i for i, value in enumerate(headers) if value in {"term", "word", "name"})
        definition_index = next(i for i, value in enumerate(headers) if "definition" in value or value == "meaning")
    except StopIteration:
        return []
    results: list[tuple[str, str]] = []
    for row in rows[2:]:
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        if len(cells) <= max(term_index, definition_index):
            continue
        term, definition = cells[term_index], cells[definition_index]
        if term and definition:
            results.append((term, definition))
    return results


def extract_definitions(chunk: PreparedChunk) -> list[tuple[str, str]]:
    is_definition_section = any(_DEFINITION_HEADING.search(part) for part in chunk.heading_path)
    candidates = _table_definitions(chunk.text)
    for line in chunk.text.splitlines():
        match = _INLINE_DEFINITION.match(line)
        if not match:
            continue
        term = match.group("term").strip(" *_")
        definition = match.group("definition").strip()
        # Outside a glossary, only accept strongly formatted definition-like lines.
        if is_definition_section or line.lstrip().startswith(("-", "*", "+", "**", "__")):
            candidates.append((term, definition))
    deduped: dict[tuple[str, str], tuple[str, str]] = {}
    for term, definition in candidates:
        normalized = normalize_term(term)
        if normalized and len(definition) >= 8:
            deduped[(normalized, definition.casefold())] = (term, definition)
    return list(deduped.values())


def vector_literal(values: list[float] | None) -> str | None:
    if values is None:
        return None
    return "[" + ",".join(f"{value:.9g}" for value in values) + "]"


class KnowledgeIngestionService:
    def __init__(self, session: AsyncSession, embedding_provider: EmbeddingProvider) -> None:
        self.session = session
        self.embedding_provider = embedding_provider

    async def ingest(self, payload: KnowledgeSourceCreate) -> KnowledgeIngestResponse:
        checksum = hashlib.sha256(payload.content.encode("utf-8")).hexdigest()
        existing = await self.session.scalar(
            select(KnowledgeSource).where(
                KnowledgeSource.collection_key == payload.collection_key,
                KnowledgeSource.source_key == payload.source_key,
                KnowledgeSource.version == payload.version,
            )
        )
        if existing is not None:
            await self.session.execute(
                delete(DefinitionEntry).where(DefinitionEntry.source_id == existing.id)
            )
            await self.session.execute(
                delete(KnowledgeChunk).where(KnowledgeChunk.source_id == existing.id)
            )
            source = existing
            source.title = payload.title
            source.source_kind = payload.source_kind
            source.authority_class = payload.authority_class
            source.status = payload.status
            source.effective_date = payload.effective_date
            source.expiration_date = payload.expiration_date
            source.raw_format = payload.raw_format
            source.raw_text = payload.content
            source.checksum = checksum
            source.metadata_json = payload.metadata
            source.supersedes_source_id = payload.supersedes_source_id
        else:
            source = KnowledgeSource(
                collection_key=payload.collection_key,
                source_key=payload.source_key,
                version=payload.version,
                title=payload.title,
                source_kind=payload.source_kind,
                authority_class=payload.authority_class,
                status=payload.status,
                effective_date=payload.effective_date,
                expiration_date=payload.expiration_date,
                raw_format=payload.raw_format,
                raw_text=payload.content,
                checksum=checksum,
                metadata_json=payload.metadata,
                supersedes_source_id=payload.supersedes_source_id,
            )
            self.session.add(source)
            await self.session.flush()

        if payload.supersedes_source_id is not None:
            superseded = await self.session.get(
                KnowledgeSource,
                payload.supersedes_source_id,
            )
            if superseded is not None and superseded.id != source.id:
                superseded.status = "superseded"

        prepared = prepare_chunks(payload.content, payload.raw_format)
        embeddings: list[list[float] | None]
        warnings: list[str] = []
        if payload.generate_embeddings:
            try:
                embeddings = await self.embedding_provider.embed_documents(
                    [chunk.text for chunk in prepared]
                )
            except Exception as exc:
                embeddings = [None for _ in prepared]
                warnings.append(f"Embeddings were not generated: {exc}")
        else:
            embeddings = [None for _ in prepared]

        chunks: list[KnowledgeChunk] = []
        for item, embedding in zip(prepared, embeddings, strict=True):
            chunk = KnowledgeChunk(
                source_id=source.id,
                chunk_key=item.chunk_key,
                ordinal=item.ordinal,
                heading_path_json=item.heading_path,
                location_json=item.location,
                text=item.text,
                token_count=max(1, len(item.text) // 4),
                metadata_json=item.metadata,
                embedding=vector_literal(embedding),
                embedding_model=(
                    self.embedding_provider.model_name if embedding is not None else None
                ),
            )
            self.session.add(chunk)
            chunks.append(chunk)
        await self.session.flush()

        extracted_terms: list[str] = []
        if payload.extract_definitions:
            for prepared_chunk, db_chunk in zip(prepared, chunks, strict=True):
                for term, definition in extract_definitions(prepared_chunk):
                    self.session.add(
                        DefinitionEntry(
                            term=term,
                            normalized_term=normalize_term(term),
                            aliases_json=[],
                            definition=definition,
                            source_id=source.id,
                            chunk_id=db_chunk.id,
                            authority_class=source.authority_class,
                            status=source.status,
                            effective_date=source.effective_date,
                            metadata_json={"extraction": "deterministic_v1"},
                        )
                    )
                    extracted_terms.append(term)
        await self.session.commit()
        return KnowledgeIngestResponse(
            source=KnowledgeSourceRead(
                id=source.id,
                collection_key=source.collection_key,
                source_key=source.source_key,
                version=source.version,
                title=source.title,
                source_kind=source.source_kind,
                authority_class=source.authority_class,
                status=source.status,
                effective_date=source.effective_date,
                expiration_date=source.expiration_date,
                checksum=source.checksum,
                metadata=source.metadata_json,
                chunk_count=len(chunks),
                definition_count=len(extracted_terms),
            ),
            extracted_definition_terms=sorted(set(extracted_terms), key=str.casefold),
            warnings=warnings,
        )
