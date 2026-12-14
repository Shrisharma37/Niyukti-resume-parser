"""API router for resume parsing, persistence, and retrieval."""
import logging
from fastapi import APIRouter, UploadFile, File, HTTPException, status
from app.schemas.resume_schema import (
    ParseOnlyResponse,
    SaveResumeRequest,
    SaveResumeResponse,
)
from app.services.resume_service import ResumeService
from app.services.text_extractor import TextExtractionError
from app.services.ai_extractor import AIExtractionError
from app.repositories.resume_repository import ResumeRepositoryError
from app.core.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/resumes", tags=["Resumes"])
resume_service = ResumeService()


@router.post("/parse", response_model=ParseOnlyResponse, status_code=status.HTTP_200_OK)
async def parse_resume(file: UploadFile = File(...)):
    """Upload a PDF or DOCX resume and parse it into the fixed target JSON structure.

    Does NOT persist the parsed JSON to MongoDB. Persistence occurs only when
    the client explicitly calls POST /api/resumes/save (on View JSON click).
    """
    if not file or not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No file uploaded or filename is missing.",
        )

    try:
        file_bytes = await file.read()
    except Exception as e:
        logger.error(f"Failed to read uploaded file: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not read uploaded file.",
        )

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(file_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum upload size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )

    try:
        return resume_service.parse_resume(
            filename=file.filename,
            file_bytes=file_bytes,
        )
    except TextExtractionError as te:
        logger.warning(f"File validation or extraction failure: {str(te)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(te),
        )
    except AIExtractionError as ae:
        logger.error(f"AI extraction failure for projects/experience: {str(ae)}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI extraction failed: {str(ae)}",
        )
    except Exception as e:
        logger.error(f"Unexpected parsing failure: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"An error occurred while processing the resume: {str(e)}",
        )


@router.post("/save", response_model=SaveResumeResponse, status_code=status.HTTP_200_OK)
async def save_resume(payload: SaveResumeRequest):
    """Validate and persist an already-parsed resume JSON document to MongoDB.

    Idempotent on parse_id: repeated clicks on View JSON resolve to the same
    MongoDB document without creating duplicates or re-running the parser.
    """
    try:
        return resume_service.save_parsed_resume(
            parse_id=payload.parse_id,
            data=payload.data,
            filename=payload.filename,
        )
    except ResumeRepositoryError as re:
        logger.error(f"Database persistence error: {str(re)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save parsed JSON to MongoDB.",
        )
    except Exception as e:
        logger.error(f"Unexpected save failure: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while saving the resume.",
        )


@router.get("", status_code=status.HTTP_200_OK)
async def list_resumes():
    """List previously saved resume records, newest first."""
    items = resume_service.repository.list_resumes(limit=50)
    return {"resumes": items, "count": len(items)}


@router.get("/{document_id}")
async def get_resume_by_id(document_id: str):
    """Retrieve a saved resume document by MongoDB ID."""
    doc = resume_service.repository.get_resume_by_id(document_id)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume document not found.",
        )
    return doc


@router.delete("/{document_id}", status_code=status.HTTP_200_OK)
async def delete_resume_by_id(document_id: str):
    """Delete a saved resume document by MongoDB ID."""
    deleted = resume_service.repository.delete_resume(document_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume document not found or could not be deleted.",
        )
    return {"success": True, "message": "Resume record deleted successfully."}
