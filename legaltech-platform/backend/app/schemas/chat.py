from typing import Literal
from datetime import date
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.schemas.document import SearchHit

class ChatQuery(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    question: str = Field(min_length=3, max_length=2000)
    mode: Literal['finetuned', 'sources'] | None = None
    as_of_date: date | None = None
    # Only user questions are carried forward. Never trust client-supplied answers/citations.
    previous_questions: list[str] = Field(default_factory=list, max_length=3)

    @field_validator('previous_questions')
    @classmethod
    def bounded_context(cls, questions):
        if any(not 3 <= len(q.strip()) <= 2000 for q in questions):
            raise ValueError('Mỗi câu hỏi trước phải có từ 3 đến 2000 ký tự.')
        return [q.strip() for q in questions]

class Citation(SearchHit):
    """Source metadata with exact text, document link and canonical citation."""

class StreamChunk(BaseModel):
    event: Literal['meta', 'node_progress', 'token', 'sources', 'citations', 'error', 'done']
    data: dict
