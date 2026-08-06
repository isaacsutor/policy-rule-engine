from datetime import date
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class KnowledgeSourceCreate(BaseModel):
    collection_key: str = Field(min_length=1, max_length=120)
    source_key: str = Field(min_length=1, max_length=250)
    version: str = Field(default="1", min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=500)
    source_kind: str = Field(default="authoritative_document", max_length=100)
    authority_class: str = Field(min_length=1, max_length=120)
    status: str = Field(default="active", max_length=50)
    effective_date: date | None = None
    expiration_date: date | None = None
    raw_format: Literal["markdown", "text"] = "markdown"
    content: str = Field(min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)
    supersedes_source_id: UUID | None = None
    extract_definitions: bool = True
    generate_embeddings: bool = True


class KnowledgeChunkRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    chunk_key: str
    ordinal: int
    heading_path: list[str]
    location: dict[str, Any]
    text: str
    embedding_model: str | None = None


class KnowledgeSourceRead(BaseModel):
    id: UUID
    collection_key: str
    source_key: str
    version: str
    title: str
    source_kind: str
    authority_class: str
    status: str
    effective_date: date | None
    expiration_date: date | None
    checksum: str
    metadata: dict[str, Any]
    chunk_count: int
    definition_count: int


class SourceRelationshipCreate(BaseModel):
    related_source_id: UUID
    relationship_type: Literal[
        "supersedes",
        "implements",
        "references",
        "derived_from",
        "related_to",
        "conflicts_with",
        "parent_of",
    ]
    metadata: dict[str, Any] = Field(default_factory=dict)


class SearchFilters(BaseModel):
    collection_keys: list[str] = Field(default_factory=list)
    source_ids: list[UUID] = Field(default_factory=list)
    source_kinds: list[str] = Field(default_factory=list)
    authority_classes: list[str] = Field(default_factory=list)
    statuses: list[str] = Field(default_factory=lambda: ["active"])
    document_type_keys: list[str] = Field(default_factory=list)
    include_superseded: bool = False
    effective_on: date | None = None


class DraftKnowledgeSearchRequest(BaseModel):
    """Searches only the knowledge sources registered to a stored draft."""

    query: str = Field(min_length=1)
    source_kinds: list[str] = Field(default_factory=list)
    authority_classes: list[str] = Field(default_factory=list)
    max_results: int = Field(default=10, ge=1, le=100)
    use_semantic: bool = True
    include_related_sources: bool = True


class DraftDefinitionSearchRequest(BaseModel):
    """Searches authoritative definitions available to a stored draft."""

    query: str = Field(min_length=1)
    exact_term: bool = False
    max_results: int = Field(default=10, ge=1, le=50)
    include_conflicting: bool = True


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=1)
    document_type_key: str
    document_level: str
    filters: SearchFilters = Field(default_factory=SearchFilters)
    max_results: int = Field(default=10, ge=1, le=100)
    use_semantic: bool = True
    include_related_sources: bool = True
    lexical_weight: float | None = Field(default=None, ge=0)
    semantic_weight: float | None = Field(default=None, ge=0)
    authority_weight: float | None = Field(default=None, ge=0)


class KnowledgeSearchHit(BaseModel):
    source_id: UUID
    chunk_id: UUID
    source_key: str
    source_version: str
    title: str
    source_kind: str
    authority_class: str
    authority_rank: int
    status: str
    heading_path: list[str] = Field(default_factory=list)
    location: dict[str, Any] = Field(default_factory=dict)
    text: str
    lexical_score: float = 0
    semantic_score: float = 0
    authority_score: float = 0
    combined_score: float = 0
    relationship_boost: float = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


class KnowledgeSearchResponse(BaseModel):
    query: str
    authority_config_key: str
    hits: list[KnowledgeSearchHit]
    warnings: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DefinitionSearchRequest(BaseModel):
    query: str = Field(min_length=1)
    source_ids: list[UUID] = Field(default_factory=list)
    document_type_key: str
    document_level: str
    collection_keys: list[str] = Field(default_factory=list)
    exact_term: bool = False
    max_results: int = Field(default=10, ge=1, le=50)
    include_conflicting: bool = True


class DefinitionCandidate(BaseModel):
    id: UUID
    term: str
    normalized_term: str
    aliases: list[str] = Field(default_factory=list)
    definition: str
    source_id: UUID
    source_key: str
    source_version: str
    source_title: str
    chunk_id: UUID | None
    authority_class: str
    authority_rank: int
    status: str
    effective_date: date | None
    preferred: bool = False
    conflict_group: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class DefinitionSearchResponse(BaseModel):
    query: str
    authority_config_key: str
    candidates: list[DefinitionCandidate]
    has_conflicts: bool = False
    warnings: list[str] = Field(default_factory=list)


class RelatedSourceRead(BaseModel):
    source_id: UUID
    direction: Literal["outgoing", "incoming"]
    related_source_id: UUID
    relationship_type: str
    related_source_key: str
    related_title: str
    related_authority_class: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class TransientMaterial(BaseModel):
    material_id: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1)
    raw_format: Literal["markdown", "text"] = "markdown"
    material_kind: Literal[
        "brain_dump",
        "requirements",
        "prior_draft",
        "reference",
        "notes",
    ] = "reference"
    authority_class: str = "user_provided_material"
    metadata: dict[str, Any] = Field(default_factory=dict)


class KnowledgeIngestResponse(BaseModel):
    source: KnowledgeSourceRead
    extracted_definition_terms: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
