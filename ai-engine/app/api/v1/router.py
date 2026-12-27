"""Aggregate API v1 routers while preserving their existing URL prefixes."""

from fastapi import APIRouter

from app.api.v1 import auth, projects
from app.api.v1.endpoints import documents, gateway, llm_playground, rag


router = APIRouter()
router.include_router(auth.router, prefix="/auth", tags=["Auth"])
router.include_router(projects.router, prefix="/projects", tags=["Projects"])
router.include_router(documents.router, prefix="/documents", tags=["Documents"])
router.include_router(rag.router, prefix="/rag", tags=["RAG"])
router.include_router(llm_playground.router, prefix="/llm-playground", tags=["LLM Playground"])
router.include_router(llm_playground.execution_router, tags=["LLM Execution"])
router.include_router(gateway.router, tags=["AI Gateway"])
