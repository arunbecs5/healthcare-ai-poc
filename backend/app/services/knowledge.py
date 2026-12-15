from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.encryption import redact
from app.db.models import KnowledgeChunk, KnowledgeDocument, utcnow
from app.db.session import get_session_factory
from app.services.gateway import AIGateway
from app.services.settings_store import get_setting, set_setting
from app.services.text_processing import chunk_pages, extract_pages, keyword_score, validate_upload
from app.services.vectors import VectorStore

_tasks: set[asyncio.Task] = set()
_gateway = AIGateway()


def schedule_index(document_id: uuid.UUID) -> None:
    task = asyncio.create_task(index_document(document_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def index_document(document_id: uuid.UUID) -> None:
    factory = get_session_factory()
    async with factory() as session:
        await index_document_in_session(session, document_id)
        await session.commit()


async def index_document_in_session(session: AsyncSession, document_id: uuid.UUID) -> None:
    document = await session.get(KnowledgeDocument, document_id)
    if document is None:
        return
    document.status = "processing"
    document.error_detail = None
    try:
        pages = extract_pages(Path(document.storage_path))
        chunks = chunk_pages(pages, document.chunk_size, document.chunk_overlap)
        await session.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_id == document.id))
        stored: list[KnowledgeChunk] = []
        for chunk in chunks:
            row = KnowledgeChunk(
                document_id=document.id,
                chunk_index=chunk.index,
                content=chunk.text,
                page_number=chunk.page_number,
                char_count=chunk.char_count,
            )
            session.add(row)
            stored.append(row)
        await session.flush()
        embedded = await _embed_chunks(session, document, stored)
        document.chunk_count = len(stored)
        document.indexed_at = utcnow()
        document.updated_at = utcnow()
        if embedded:
            document.status = "indexed"
            document.index_method = "vector"
        else:
            document.status = "indexed"
            document.index_method = "keyword"
            document.collection_name = None
            document.embedding_model = None
            document.embedding_provider_id = None
    except Exception as exc:
        document.status = "failed"
        document.error_detail = redact(str(exc))
        document.updated_at = utcnow()


async def _embed_chunks(session: AsyncSession, document: KnowledgeDocument, chunks: list[KnowledgeChunk]) -> bool:
    gateway = _gateway
    try:
        primary, _, _ = await gateway.resolve(session, "embedding")
    except Exception:
        primary = None
    if primary is None:
        return False
    settings = get_settings()
    store = VectorStore(settings.qdrant_url)
    if document.collection_name:
        try:
            await store.delete_document(document.collection_name, str(document.id))
        except Exception:
            pass
    batch_size = 16
    vector_size: int | None = None
    collection: str | None = None
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        call = await gateway.embed(session, document.created_by, [item.content for item in batch], operation="index")
        vectors = call.result.vectors
        if not vectors:
            raise RuntimeError("The embedding provider returned no vectors.")
        vector_size = len(vectors[0])
        collection = f"healthcare_knowledge_{vector_size}"
        await store.ensure_collection(collection, vector_size)
        points = []
        for chunk, vector in zip(batch, vectors, strict=True):
            if len(vector) != vector_size:
                raise RuntimeError("The embedding provider returned mixed vector dimensions.")
            point_id = str(chunk.id)
            chunk.qdrant_point_id = point_id
            points.append(
                {
                    "id": point_id,
                    "vector": vector,
                    "payload": {
                        "document_id": str(document.id),
                        "chunk_id": point_id,
                        "title": document.title,
                        "page_number": chunk.page_number,
                    },
                }
            )
        await store.upsert(collection, points)
    if collection is None or vector_size is None:
        return False
    previous = await get_setting(session, "active_collection")
    if previous and previous != collection:
        stale = (
            await session.scalars(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.collection_name == previous,
                    KnowledgeDocument.id != document.id,
                    KnowledgeDocument.status == "indexed",
                )
            )
        ).all()
        for item in stale:
            item.status = "needs_reindex"
            item.error_detail = "The active embedding dimension changed. Re-index this document before relying on it in vector search."
    await set_setting(session, "active_collection", collection)
    await set_setting(session, "active_vector_size", vector_size)
    document.collection_name = collection
    document.embedding_model = primary.model
    document.embedding_provider_id = uuid.UUID(primary.provider_id)
    return True


async def retrieve(
    session: AsyncSession,
    question: str,
    *,
    top_k: int,
    document_ids: list[uuid.UUID] | None = None,
) -> tuple[list[dict], str, str | None]:
    primary, _, _ = await _gateway.resolve(session, "embedding")
    collection = await get_setting(session, "active_collection")
    if primary is not None and collection:
        sources = await _vector_retrieve(session, primary, str(collection), question, top_k, document_ids)
        notice = None
        if not sources:
            keyword_only = await session.scalar(
                select(func.count()).select_from(KnowledgeDocument).where(
                    KnowledgeDocument.status == "indexed",
                    KnowledgeDocument.index_method == "keyword",
                )
            )
            if keyword_only:
                notice = (
                    "Vector search found no excerpts. Some documents are still in the keyword index. "
                    "Re-index them to embed them. Keyword matches were not mixed into this result."
                )
        return sources, "vector", notice
    sources = await _keyword_retrieve(session, question, top_k, document_ids)
    if not sources:
        return [], None, None
    notice = None
    if primary is None:
        notice = "No embedding provider with an API key is selected. Matching used keyword overlap, not vector similarity."
    return sources, "keyword", notice


async def _vector_retrieve(session, primary, collection: str, question: str, top_k: int, document_ids):
    call = await _gateway.embed(session, None, [question], operation="query")
    vector = call.result.vectors[0]
    store = VectorStore(get_settings().qdrant_url)
    hits = await store.search(
        collection,
        vector,
        top_k,
        [str(item) for item in document_ids] if document_ids else None,
    )
    sources = []
    for hit in hits:
        payload = hit.payload or {}
        chunk_id = payload.get("chunk_id")
        chunk = None
        if chunk_id:
            try:
                chunk = await session.get(KnowledgeChunk, uuid.UUID(str(chunk_id)))
            except ValueError:
                chunk = None
        if chunk is None:
            continue
        document = await session.get(KnowledgeDocument, chunk.document_id)
        if document is None:
            continue
        sources.append(
            {
                "document_id": str(document.id),
                "document_title": document.title,
                "chunk_id": str(chunk.id),
                "page_number": chunk.page_number,
                "score": round(float(hit.score), 4) if getattr(hit, "score", None) is not None else None,
                "score_label": "qdrant_cosine",
                "text": chunk.content,
                "retrieval_mode": "vector",
            }
        )
    return sources


async def _keyword_retrieve(session: AsyncSession, question: str, top_k: int, document_ids) -> list[dict]:
    stmt = select(KnowledgeChunk, KnowledgeDocument).join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
    stmt = stmt.where(KnowledgeDocument.status == "indexed")
    if document_ids:
        stmt = stmt.where(KnowledgeDocument.id.in_(document_ids))
    rows = (await session.execute(stmt.limit(5000))).all()
    ranked = []
    for chunk, document in rows:
        score = keyword_score(question, chunk.content)
        if score <= 0:
            continue
        ranked.append((score, chunk, document))
    ranked.sort(key=lambda item: item[0], reverse=True)
    sources = []
    for score, chunk, document in ranked[:top_k]:
        sources.append(
            {
                "document_id": str(document.id),
                "document_title": document.title,
                "chunk_id": str(chunk.id),
                "page_number": chunk.page_number,
                "score": round(score, 4),
                "score_label": "keyword_overlap",
                "text": chunk.content,
                "retrieval_mode": "keyword",
            }
        )
    return sources


async def save_upload(
    session: AsyncSession,
    *,
    filename: str,
    content: bytes,
    title: str | None,
    user_id: uuid.UUID,
    chunk_size: int | None,
    chunk_overlap: int | None,
    confirmed: bool,
) -> KnowledgeDocument:
    if not confirmed:
        raise ValueError(
            "Confirm that this file is fictional or approved for external processing. Do not upload real patient information."
        )
    settings = get_settings()
    suffix = validate_upload(filename, content, settings.max_upload_mb * 1024 * 1024)
    size = chunk_size if chunk_size is not None else int(await get_setting(session, "chunk_size", 1000))
    overlap = chunk_overlap if chunk_overlap is not None else int(await get_setting(session, "chunk_overlap", 150))
    if overlap >= size:
        raise ValueError("Chunk overlap must be smaller than the chunk size.")
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    document_id = uuid.uuid4()
    path = upload_dir / f"{document_id}{suffix}"
    path.write_bytes(content)
    document = KnowledgeDocument(
        id=document_id,
        title=(title or Path(filename).stem).strip()[:300] or "Untitled document",
        filename=Path(filename).name[:300],
        content_type=suffix,
        file_size=len(content),
        storage_path=str(path),
        status="processing",
        chunk_size=size,
        chunk_overlap=overlap,
        fictional_confirmed=True,
        created_by=user_id,
    )
    session.add(document)
    await session.flush()
    return document


async def delete_document(session: AsyncSession, document: KnowledgeDocument) -> None:
    if document.collection_name:
        try:
            await VectorStore(get_settings().qdrant_url).delete_document(document.collection_name, str(document.id))
        except Exception:
            pass
    path = Path(document.storage_path)
    if path.exists():
        path.unlink()
    await session.delete(document)


async def indexing_status(session: AsyncSession) -> dict:
    rows = (await session.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.updated_at.desc()))).all()
    counts = {"uploaded": 0, "processing": 0, "indexed": 0, "failed": 0, "needs_reindex": 0}
    documents = []
    for row in rows:
        counts[row.status] = counts.get(row.status, 0) + 1
        documents.append(
            {
                "id": str(row.id),
                "title": row.title,
                "status": row.status,
                "index_method": row.index_method,
                "chunk_count": row.chunk_count,
                "error_detail": row.error_detail,
                "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            }
        )
    collection_name = await get_setting(session, "active_collection")
    summary = await VectorStore(get_settings().qdrant_url).collection_summary(
        str(collection_name) if collection_name else None
    )
    summary["vector_size"] = await get_setting(session, "active_vector_size")
    return {"counts": counts, "documents": documents, "collection": summary}


async def document_detail(session: AsyncSession, document_id: uuid.UUID) -> KnowledgeDocument | None:
    stmt = select(KnowledgeDocument).options(selectinload(KnowledgeDocument.chunks)).where(KnowledgeDocument.id == document_id)
    return await session.scalar(stmt)


def count_documents_query():
    return select(func.count()).select_from(KnowledgeDocument)
