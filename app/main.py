from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.router import api_router
from app.core.config import get_settings
from app.domain.evaluators import registry
from app.domain.semantic import configure_semantic_provider, reset_semantic_provider

settings = get_settings()

OPENAPI_TAGS = [
    {
        "name": "drafts",
        "description": "Create drafts, save Markdown revisions, and register reusable sources and working materials.",
    },
    {
        "name": "draft-checklists",
        "description": "Run business-rule reviews using context stored against a draft.",
    },
    {
        "name": "draft-writing",
        "description": "Create grounded full drafts or minimal-change revisions for stored drafts.",
    },
    {
        "name": "draft-assistance",
        "description": "Rule-compliant autocomplete and remediation using backend-resolved draft context.",
    },
    {
        "name": "draft-knowledge",
        "description": "Search only the source and definition context registered to a draft.",
    },
    {
        "name": "knowledge-administration",
        "description": "Ingest and govern the shared knowledge repository and source relationship graph.",
    },
    {
        "name": "rules",
        "description": "Administer versioned business rules and document/section applicability mappings.",
    },
    {
        "name": "catalog",
        "description": "Administer document types and recognized Markdown section types.",
    },
    {"name": "health", "description": "Runtime health and evaluator registration diagnostics."},
]


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if not registry.keys():
        raise RuntimeError("No rule evaluators were registered")

    if settings.semantic_provider == "google_adk":
        from app.integrations.google_adk.provider import GoogleAdkSemanticEvaluationProvider

        configure_semantic_provider(GoogleAdkSemanticEvaluationProvider(settings))
    else:
        reset_semantic_provider()

    yield


app = FastAPI(
    title=settings.app_name,
    version="0.6.0",
    debug=settings.app_debug,
    lifespan=lifespan,
    openapi_tags=OPENAPI_TAGS,
    description=(
        "A draft-centric policy writing and review API. Operational endpoints accept a draft ID "
        "and action-specific information; document classification, Markdown, rules, grounding "
        "sources, definitions, authority hierarchy, and prior runs are resolved from PostgreSQL."
    ),
)
app.include_router(api_router, prefix=settings.api_v1_prefix)
