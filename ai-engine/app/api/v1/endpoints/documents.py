"""Document upload and persistent vector ingestion endpoints."""
import logging

logger = logging.getLogger(__name__)
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.rate_limit import rate_limit_user
from app.core.security import get_current_user
from app.models.auth import UserModel
from app.services.ingestion import ingest_document
from app.services.project_service import get_owned_project


router = APIRouter()
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
ALLOWED_EXTENSIONS = {".txt", ".md", ".pdf"}


@router.post(
    "/upload",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_user("upload", 10))],
)
async def upload_document(
    file: UploadFile = File(...),
    project_id: UUID = Form(...),
    db: AsyncSession = Depends(get_db),
    current_user: UserModel = Depends(get_current_user),
) -> dict:
    """Parse, deduplicate, embed, and persist a TXT, Markdown, or PDF document."""
    filename = file.filename or ""
    extension = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    try:
        if extension not in ALLOWED_EXTENSIONS:
            raise HTTPException(status_code=415, detail="Only .txt, .md, and .pdf uploads are supported")
        await get_owned_project(db, project_id, current_user.id)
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
