"""Document upload and persistent vector ingestion endpoints."""
import logging

logger = logging.getLogger(__name__)
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import rate_limit_ip
from app.core.security import get_current_user
from app.models.auth import UserModel
from app.models.chunk import ChunkModel
from app.services.ingestion import ingest_document
from app.services.project_service import get_owned_project, get_project


router = APIRouter()
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
ALLOWED_EXTENSIONS = {".txt", ".md", ".pdf"}


@router.post(
    "/upload",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_ip("upload", 10))],
    summary="Upload a document to an existing project",
    description="Send multipart form data with a TXT, Markdown, or PDF file and the project_id from GET /api/v1/projects/.",
    responses={
        404: {"description": "The supplied project_id does not exist."},
        413: {"description": "The file is larger than 25 MiB."},
        415: {"description": "Only TXT, Markdown, and PDF files are accepted."},
        422: {"description": "A required form field is missing or the file is empty/invalid."},
        503: {"description": "The document ingestion or embedding service is unavailable."},
    },
)
async def upload_document(
    file: UploadFile = File(..., description="TXT, Markdown, or PDF file; maximum 25 MiB."),
    project_id: UUID = Form(..., description="Existing project UUID from GET /api/v1/projects/."),
    db: AsyncSession = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
) -> dict:
    """Parse, deduplicate, embed, and persist a TXT, Markdown, or PDF document."""
    filename = file.filename or ""
    extension = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    try:
        if extension not in ALLOWED_EXTENSIONS:
            raise HTTPException(status_code=415, detail="Only .txt, .md, and .pdf uploads are supported")
        if settings.AUTH_REQUIRED:
            await get_owned_project(db, project_id, current_user.id)
        else:
            await get_project(db, project_id)
        content = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Maximum document size is 25 MiB")
        if not content:
            raise HTTPException(status_code=422, detail="Uploaded document is empty")
        result = await ingest_document(db, project_id, filename, content)
        return {"project_id": str(project_id), "filename": filename, **result}
    except HTTPException:
        raise
    except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"Could not parse document: {exc}") from exc
    except Exception as exc:
        logger.error(f"Unexpected error occurred: {exc}")
        raise HTTPException(status_code=503, detail="Document ingestion service is unavailable") from exc
    finally:
        await file.close()

@router.get("/", summary="List the documents stored in a project")
async def list_documents(
    project_id: UUID = Query(..., alias="projectId"),
    db: AsyncSession = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
) -> list[dict]:
    if settings.AUTH_REQUIRED:
        await get_owned_project(db, project_id, current_user.id)
    else:
        await get_project(db, project_id)
    result = await db.execute(
        select(ChunkModel.metadata_json, ChunkModel.is_poisoned, ChunkModel.created_at)
        .where(ChunkModel.project_id == project_id)
    )
    documents: dict[str, dict] = {}
    for metadata, is_poisoned, created_at in result.all():
        metadata = metadata or {}
        # Identical text is stored once but can belong to several documents.
        refs = metadata.get("document_refs") or {
            metadata.get("document_id"): metadata.get("source_filename")
        }
        for document_id, filename in refs.items():
            item = documents.setdefault(
                str(document_id),
                {"documentId": document_id, "filename": filename or "unknown",
                 "chunks": 0, "flaggedChunks": 0, "updatedAt": created_at},
            )
            item["chunks"] += 1
            item["flaggedChunks"] += int(bool(is_poisoned))
            item["updatedAt"] = max(item["updatedAt"], created_at)
    return sorted(documents.values(), key=lambda item: item["filename"].casefold())

