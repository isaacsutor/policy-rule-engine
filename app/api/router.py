from fastapi import APIRouter

from app.api.routes import authoring, catalog, checklists, documents, health, rules

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(catalog.router)
api_router.include_router(rules.router)
api_router.include_router(documents.router)
api_router.include_router(checklists.router)
api_router.include_router(authoring.router)
