from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import raiseload, selectinload
from app.api.deps import SessionDep
from app.models.document import LegalDocument, LegalChunk
from app.schemas.document import DocumentOut, DocumentDetail

router = APIRouter()

@router.get('/stats')
async def stats(session: SessionDep):
    return {'documents':await session.scalar(select(func.count()).select_from(LegalDocument)), 'chunks':await session.scalar(select(func.count()).select_from(LegalChunk))}

@router.get('/documents', response_model=list[DocumentOut])
async def documents(session: SessionDep, offset: int = Query(0,ge=0), limit: int = Query(30,ge=1,le=100)):
    return (await session.scalars(select(LegalDocument).options(raiseload(LegalDocument.chunks)).order_by(LegalDocument.number).offset(offset).limit(limit))).all()

@router.get('/documents/{document_id}', response_model=DocumentDetail)
async def document(document_id: str, session: SessionDep):
    row = await session.get(LegalDocument, document_id, options=[
        selectinload(LegalDocument.chunks).defer(LegalChunk.embedding).defer(LegalChunk.search_text).defer(LegalChunk.search_vector)
    ])
    if not row:
        raise HTTPException(404,'Không tìm thấy văn bản')
    result = DocumentDetail.model_validate(row)
    result.chunks.sort(key=lambda c: c.position)
    return result
