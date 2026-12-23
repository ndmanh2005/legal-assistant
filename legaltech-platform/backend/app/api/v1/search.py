from fastapi import APIRouter, Query, HTTPException
from datetime import date
from app.api.deps import SessionDep
from app.schemas.document import SearchResponse
from app.services.search_service import search

router = APIRouter()

@router.get('/search', response_model=SearchResponse)
async def search_documents(session: SessionDep, q: str = Query(min_length=2,max_length=500), limit: int = Query(8,ge=1,le=30), issuer: str | None = None, year: int | None = Query(None,ge=1900,le=2100), document_type: str | None = None, as_of_date: date | None = None):
    q = q.strip()
    if len(q) < 2:
        raise HTTPException(422, 'Từ khóa cần ít nhất 2 ký tự sau khi bỏ khoảng trắng.')
    return await search(session, q, limit, issuer, year, document_type, as_of_date)
