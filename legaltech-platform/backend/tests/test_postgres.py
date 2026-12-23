"""Opt-in integration test against an isolated PostgreSQL database, never the app DB."""
import os
from uuid import uuid4
import pytest
from sqlalchemy import delete, select, text
from app.core import database as db
from app.core.config import settings
from app.models.document import LegalDocument
from app.services.search_service import search
from data.ingest import ingest_file, RAW
import json

@pytest.mark.skipif(not os.getenv('TEST_POSTGRES_URL'), reason='Requires isolated PostgreSQL + pgvector')
async def test_real_postgres_vector_and_fts(tmp_path):
    old_url, old_fallback = settings.database_url, settings.allow_sqlite_fallback
    settings.database_url = os.environ['TEST_POSTGRES_URL']
    settings.allow_sqlite_fallback = False
    source = json.loads((RAW/'bo_luat_lao_dong_2019.json').read_text(encoding='utf-8'))
    source['number'] = 'TEST-' + str(uuid4())
    source['issuer'] = source['number']
    path = tmp_path/'test.json'
    path.write_text(json.dumps(source),encoding='utf-8')
    await db.connect()
    try:
        await db.migrate()
        await ingest_file(path)
        async with db.session_factory() as session:
            result=await search(session,'trả lương đúng hạn',issuer=source['issuer'])
            assert result.results and all(h.document.number==source['number'] for h in result.results)
            assert await session.scalar(text("SELECT count(*) FROM pg_indexes WHERE indexname IN ('ix_chunks_fts','ix_chunks_embedding')"))==2
            await session.execute(delete(LegalDocument).where(LegalDocument.number==source['number']))
            await session.commit()
    finally:
        await db.engine.dispose()
        settings.database_url, settings.allow_sqlite_fallback = old_url, old_fallback
