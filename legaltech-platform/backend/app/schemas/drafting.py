from datetime import date
from pydantic import BaseModel, Field, ConfigDict, field_validator
import re

class DraftInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=150)
    address: str = Field(min_length=5, max_length=500)
    recipient: str = Field(min_length=3, max_length=250)
    target: str = Field(min_length=3, max_length=500)
    reason: str = Field(min_length=10, max_length=5000)
    request: str = Field(min_length=5, max_length=3000)
    place: str = Field(min_length=2, max_length=150)
    signed_date: date
    attachments: str = Field(default='', max_length=2000)

    @field_validator('*', mode='before')
    @classmethod
    def valid_document_text(cls, value):
        if isinstance(value, str) and re.search(r'[\x00-\x08\x0B\x0C\x0E-\x1F\uD800-\uDFFF\uFFFE\uFFFF]', value):
            raise ValueError('Nội dung chứa ký tự điều khiển không hợp lệ cho file Word.')
        return value
