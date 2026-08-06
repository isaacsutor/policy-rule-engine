"""Top-level API composition."""

from fastapi import APIRouter

from app.api.routes import assistance, catalog, checklists, drafts, health, knowledge, rules, writer

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(catalog.router)
api_router.include_router(rules.router)
api_router.include_router(drafts.router)
api_router.include_router(checklists.router)
api_router.include_router(knowledge.admin_router)
api_router.include_router(knowledge.draft_router)
api_router.include_router(assistance.router)
api_router.include_router(writer.router)
