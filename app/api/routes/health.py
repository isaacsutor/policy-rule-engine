"""Runtime health and evaluator diagnostics."""

from typing import Any

from fastapi import APIRouter

from app.domain.evaluators import registry
from app.domain.semantic import get_semantic_provider

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    summary="Check API health",
    description="Reports service availability, the configured semantic provider, and registered rule evaluator handlers.",
)
async def health() -> dict[str, Any]:
    """Return lightweight diagnostics without accessing draft content."""

    return {
        "status": "ok",
        "semantic_provider": get_semantic_provider().name,
        "registered_evaluators": registry.keys(),
    }
