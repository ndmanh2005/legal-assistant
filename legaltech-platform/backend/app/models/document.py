from datetime import date
from sqlalchemy import JSON, Date, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector

class Base(DeclarativeBase):
    """Shared metadata for migrations and both database adapters."""

class LegalDocument(Base):
    __tablename__ = 'legal_documents'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    number: Mapped[str] = mapped_column(String(150), unique=True)
    title: Mapped[str] = mapped_column(Text)
    issuer: Mapped[str] = mapped_column(String(200))
    effective_date: Mapped[date] = mapped_column(Date)
    effective_status: Mapped[str] = mapped_column(String(200))
    document_type: Mapped[str] = mapped_column(String(50))
    source_url: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text, default='')
    content_hash: Mapped[str] = mapped_column(String(64))
    chunks: Mapped[list['LegalChunk']] = relationship(back_populates='document', cascade='all, delete-orphan', lazy='selectin')

class LegalChunk(Base):
    __tablename__ = 'legal_chunks'
    __table_args__ = (UniqueConstraint('document_id', 'position'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey('legal_documents.id', ondelete='CASCADE'), index=True)
    position: Mapped[int]
    chapter: Mapped[str] = mapped_column(Text, default='')
    article_number: Mapped[str] = mapped_column(String(100), default='')
    article_title: Mapped[str] = mapped_column(Text, default='')
    clause_number: Mapped[str] = mapped_column(String(20), default='')
    point: Mapped[str] = mapped_column(String(20), default='')
    content: Mapped[str] = mapped_column(Text)
    search_text: Mapped[str] = mapped_column(Text)
    search_vector: Mapped[str | None] = mapped_column(Text().with_variant(TSVECTOR(), 'postgresql'), nullable=True)
    embedding: Mapped[list[float]] = mapped_column(Vector(1536).with_variant(JSON(), 'sqlite'))
    embedding_model: Mapped[str] = mapped_column(String(100))
    document: Mapped[LegalDocument] = relationship(back_populates='chunks')
