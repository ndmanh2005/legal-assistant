"""Initial legal documents, chunks, history and retrieval indexes."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TSVECTOR
from pgvector.sqlalchemy import Vector

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    connection = op.get_bind()
    if connection.dialect.name == 'postgresql':
        connection.execute(sa.text('CREATE EXTENSION IF NOT EXISTS vector'))
    # Frozen v1 schema: future model changes must be separate migrations.
    metadata = sa.MetaData()
    sa.Table('legal_documents', metadata,
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('number',sa.String(150),nullable=False,unique=True),
        sa.Column('title',sa.Text,nullable=False),
        sa.Column('issuer',sa.String(200),nullable=False),
        sa.Column('effective_date',sa.Date,nullable=False),
        sa.Column('effective_status',sa.String(200),nullable=False),
        sa.Column('document_type',sa.String(50),nullable=False),
        sa.Column('source_url',sa.Text,nullable=False),
        sa.Column('note',sa.Text,nullable=False),
        sa.Column('content_hash',sa.String(64),nullable=False))
    sa.Table('legal_chunks', metadata,
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('document_id',sa.String(36),sa.ForeignKey('legal_documents.id',ondelete='CASCADE'),nullable=False,index=True),
        sa.Column('position',sa.Integer,nullable=False),
        sa.Column('chapter',sa.Text,nullable=False),
        sa.Column('article_number',sa.String(100),nullable=False),
        sa.Column('article_title',sa.Text,nullable=False),
        sa.Column('clause_number',sa.String(20),nullable=False),
        sa.Column('point',sa.String(20),nullable=False),
        sa.Column('content',sa.Text,nullable=False),
        sa.Column('search_text',sa.Text,nullable=False),
        sa.Column('search_vector',sa.Text().with_variant(TSVECTOR(),'postgresql')),
        sa.Column('embedding',Vector(1536).with_variant(sa.JSON(),'sqlite'),nullable=False),
        sa.Column('embedding_model',sa.String(100),nullable=False),
        sa.UniqueConstraint('document_id','position'))
    sa.Table('chat_sessions',metadata,
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    sa.Table('chat_messages',metadata,
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('session_id',sa.String(36),sa.ForeignKey('chat_sessions.id',ondelete='CASCADE'),nullable=False,index=True),
        sa.Column('role',sa.String(20),nullable=False),
        sa.Column('content',sa.Text,nullable=False),
        sa.Column('citations',sa.JSON,nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    metadata.create_all(connection,checkfirst=True)
    if connection.dialect.name == 'postgresql':
        connection.execute(sa.text('CREATE INDEX IF NOT EXISTS ix_chunks_fts ON legal_chunks USING gin(search_vector)'))
        connection.execute(sa.text('CREATE INDEX IF NOT EXISTS ix_chunks_embedding ON legal_chunks USING hnsw (embedding vector_cosine_ops)'))

def downgrade():
    raise RuntimeError('Destructive downgrade disabled. Restore a verified backup instead.')
