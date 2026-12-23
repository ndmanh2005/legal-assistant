from datetime import date
from datetime import datetime, timezone
from hashlib import sha256
from pydantic import BaseModel, ConfigDict, Field, computed_field

class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    document_id: str
    position: int
    chapter: str
    article_number: str
    article_title: str
    clause_number: str
    point: str
    content: str

class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    number: str
    title: str
    issuer: str
    effective_date: date
    effective_status: str
    document_type: str
    source_url: str
    note: str

class DocumentDetail(DocumentOut):
    chunks: list[ChunkOut]

class SearchHit(BaseModel):
    chunk: ChunkOut
    document: DocumentOut
    score: float
    citation: str
    document_hash: str = ''
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @computed_field
    @property
    def chunk_hash(self) -> str:
        return sha256(self.chunk.content.encode('utf-8')).hexdigest()

class SearchResponse(BaseModel):
    query: str
    results: list[SearchHit]
    mode: str
    warning: str | None = None
    as_of_date: date | None = None
