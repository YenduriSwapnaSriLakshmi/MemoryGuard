"""Healthcare document upload, privacy analysis, preview, metadata, and deletion endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from sqlalchemy.orm import Session

from backend.database.db import get_db
from backend.database.models import User
from backend.dependencies import get_current_user
from backend.healthcare.document_analysis_service import DocumentAnalysisService
from backend.healthcare.document_service import DocumentService

router = APIRouter(prefix="/api/documents", tags=["Healthcare Documents"])


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    document_type: str = Form(default="other"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    service = DocumentService()
    doc = await service.upload_and_process(db, user=current_user, file=file, document_type=document_type)
    return DocumentService.serialize_metadata(doc)


@router.post("/{document_id}/analyze")
def analyze_document_privacy(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    analyzer = DocumentAnalysisService()
    return analyzer.analyze_document_privacy(db, user=current_user, document_id=document_id)


@router.get("/{document_id}/analysis")
def get_document_analysis(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return DocumentService.get_document_analysis_report(db, current_user, document_id)


@router.get("")
def list_documents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    docs = DocumentService.list_documents(db, current_user)
    return [DocumentService.serialize_metadata(d) for d in docs]


@router.get("/{document_id}")
def get_document_metadata(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    doc = DocumentService.get_authorized_document(db, current_user, document_id)
    return DocumentService.serialize_metadata(doc)


@router.get("/{document_id}/preview")
def preview_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    doc = DocumentService.get_authorized_document(db, current_user, document_id)
    file_bytes = DocumentService.read_authorized_file_bytes(doc)
    return Response(
        content=file_bytes,
        media_type=doc.mime_type,
        headers={"Content-Disposition": f'inline; filename="{doc.original_filename}"'},
    )


@router.delete("/{document_id}")
def delete_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    DocumentService.delete_document(db, current_user, document_id)
    return {"message": "Document deleted."}
