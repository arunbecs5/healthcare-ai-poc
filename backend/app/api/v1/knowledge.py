from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import require_roles
from app.db.models import KnowledgeDocument, User
from app.db.session import get_db
from app.services.audit import write_audit
import os

from app.services.knowledge import delete_document, document_detail, index_document, indexing_status, save_upload, schedule_index

router = APIRouter()


def _summary(document: KnowledgeDocument) -> dict:
    return {
        "id": str(document.id),
        "title": document.title,
        "filename": document.filename,
        "content_type": document.content_type,
        "file_size": document.file_size,
        "status": document.status,
        "index_method": document.index_method,
        "error_detail": document.error_detail,
        "chunk_size": document.chunk_size,
        "chunk_overlap": document.chunk_overlap,
        "embedding_model": document.embedding_model,
        "collection_name": document.collection_name,
        "chunk_count": document.chunk_count,
        "indexed_at": document.indexed_at.isoformat() if document.indexed_at else None,
        "created_at": document.created_at.isoformat() if document.created_at else None,
        "updated_at": document.updated_at.isoformat() if document.updated_at else None,
    }


@router.get("/documents")
async def list_documents(
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    rows = (await session.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.created_at.desc()))).all()
    return [_summary(row) for row in rows]


@router.post("/documents")
async def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    chunk_size: int | None = Form(default=None),
    chunk_overlap: int | None = Form(default=None),
    external_processing_confirmed: str = Form(default="false"),
    user: User = Depends(require_roles("admin", "operator")),
    session: AsyncSession = Depends(get_db),
):
    content = await file.read()
    confirmed = external_processing_confirmed.strip().lower() in {"1", "true", "yes", "on"}
    try:
        document = await save_upload(
            session,
            filename=file.filename or "upload.txt",
            content=content,
            title=title,
            user_id=user.id,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            confirmed=confirmed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await write_audit(
        session,
        actor_id=user.id,
        action="knowledge.upload",
        entity_type="knowledge_document",
        entity_id=str(document.id),
        detail={"filename": document.filename, "fictional_confirmed": True},
    )
    await session.commit()
    await _index_now_or_later(document.id)
    return _summary(document)


@router.post("/documents/import-samples")
async def import_samples(
    user: User = Depends(require_roles("admin", "operator")),
    session: AsyncSession = Depends(get_db),
):
    from pathlib import Path

    directory = Path(get_settings().sample_data_dir)
    if not directory.exists():
        raise HTTPException(status_code=404, detail="Sample documents are not available on this server.")
    candidates = [path for path in sorted(directory.iterdir()) if path.suffix.lower() in {".md", ".txt", ".pdf", ".docx"}]
    richer_stems = {path.stem for path in candidates if path.suffix.lower() != ".md"}
    existing = set((await session.execute(select(KnowledgeDocument.filename))).scalars().all())
    created = []
    for path in candidates:
        if path.suffix.lower() == ".md" and path.stem in richer_stems:
            continue
        if path.name in existing:
            continue
        document = await save_upload(
            session,
            filename=path.name,
            content=path.read_bytes(),
            title=f"{path.stem.replace('-', ' ')} ({path.suffix.lower().lstrip('.')})",
            user_id=user.id,
            chunk_size=None,
            chunk_overlap=None,
            confirmed=True,
        )
        created.append(document)
    await session.commit()
    for document in created:
        await _index_now_or_later(document.id)
    return [_summary(document) for document in created]


@router.get("/documents/{document_id}")
async def get_document(
    document_id: UUID,
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    document = await document_detail(session, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document was not found.")
    payload = _summary(document)
    payload["chunks"] = [
        {
            "id": str(chunk.id),
            "chunk_index": chunk.chunk_index,
            "page_number": chunk.page_number,
            "char_count": chunk.char_count,
            "content": chunk.content,
            "qdrant_point_id": chunk.qdrant_point_id,
        }
        for chunk in document.chunks
    ]
    return payload


@router.delete("/documents/{document_id}")
async def remove_document(
    document_id: UUID,
    user: User = Depends(require_roles("admin", "operator")),
    session: AsyncSession = Depends(get_db),
):
    document = await session.get(KnowledgeDocument, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document was not found.")
    await write_audit(
        session,
        actor_id=user.id,
        action="knowledge.delete",
        entity_type="knowledge_document",
        entity_id=str(document.id),
        detail={"title": document.title},
    )
    await delete_document(session, document)
    await session.commit()
    return {"ok": True}


@router.post("/documents/{document_id}/reindex")
async def reindex_document(
    document_id: UUID,
    user: User = Depends(require_roles("admin", "operator")),
    session: AsyncSession = Depends(get_db),
):
    document = await session.get(KnowledgeDocument, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document was not found.")
    document.status = "processing"
    document.error_detail = None
    await write_audit(
        session,
        actor_id=user.id,
        action="knowledge.reindex",
        entity_type="knowledge_document",
        entity_id=str(document.id),
        detail={},
    )
    await session.commit()
    await _index_now_or_later(document.id)
    return _summary(document)


async def _index_now_or_later(document_id) -> None:
    if os.environ.get("INDEX_INLINE", "").lower() == "true":
        await index_document(document_id)
    else:
        schedule_index(document_id)


@router.get("/indexing-status")
async def status(
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    return await indexing_status(session)
