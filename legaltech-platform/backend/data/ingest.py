import argparse
import asyncio
import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from urllib.parse import urlparse
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import delete, select, text, func
from sqlalchemy.orm import raiseload
from app.core import database as db
from app.models.document import LegalDocument, LegalChunk
from app.services.embeddings import embed, model_id, normalize
from data.chunking import CHUNKING_VERSION, legal_chunks

RAW = Path(__file__).parent / 'raw'


def source_digest(data, embedding_model):
    return hashlib.sha256((json.dumps(data, sort_keys=True, ensure_ascii=False) + embedding_model + CHUNKING_VERSION).encode()).hexdigest()

async def ingest_file(path: Path) -> dict:
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    required = ['number', 'title', 'issuer', 'effective_date', 'effective_status', 'document_type', 'source_url', 'content']
    if any(not isinstance(data.get(k), str) or not data[k].strip() for k in required):
        raise ValueError(f'{path.name}: missing or invalid metadata')
    effective_date = date.fromisoformat(data['effective_date'])
    source_url = urlparse(data['source_url'])
    if source_url.scheme not in ('http', 'https') or not source_url.hostname:
        raise ValueError(f'{path.name}: source_url must be an absolute HTTP(S) URL')
    digest = source_digest(data, model_id())
    doc_id = str(uuid5(NAMESPACE_URL, data['number']))
    async with db.session_factory() as session:
        existing = await session.get(LegalDocument, doc_id, options=[raiseload(LegalDocument.chunks)])
        if existing and existing.content_hash == digest:
            count = await session.scalar(select(func.count()).select_from(LegalChunk).where(LegalChunk.document_id == doc_id))
            return {'file': path.name, 'status': 'unchanged', 'chunks': count}
    chunks = legal_chunks(data['content'])
    search_texts = [normalize(data['title'] + ' ' + data['number'] + ' ' + c['content']) for c in chunks]
    vectors = []
    for start in range(0, len(chunks), 32):
        batch = chunks[start:start+32]
        embedded = await embed([data['title'] + '\n' + c['content'] for c in batch])
        if len(embedded) != len(batch) or any(len(vector) != 1536 for vector in embedded):
            raise ValueError(f'{path.name}: incomplete embedding batch; document was not modified')
        vectors.extend(embedded)
    async with db.session_factory() as session, session.begin():
        if db.mode == 'postgresql':
            await session.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': int.from_bytes(hashlib.sha256(doc_id.encode()).digest()[:8], 'big', signed=True)})
        existing = await session.get(LegalDocument, doc_id, options=[raiseload(LegalDocument.chunks)])
        metadata = {k: data[k] for k in required if k not in ('content', 'effective_date')}
        metadata.update(effective_date=effective_date, note=data.get('note', ''), content_hash=digest)
        if existing:
            for key, value in metadata.items():
                setattr(existing, key, value)
            await session.execute(delete(LegalChunk).where(LegalChunk.document_id == doc_id))
        else:
            session.add(LegalDocument(id=doc_id, **metadata))
            await session.flush()
        for chunk, vector, search_text in zip(chunks, vectors, search_texts):
            chunk_id = str(uuid5(NAMESPACE_URL, doc_id + ':' + str(chunk['position']) + ':' + chunk['content']))
            session.add(LegalChunk(id=chunk_id, document_id=doc_id, **chunk, embedding=vector, embedding_model=model_id(), search_text=search_text))
        await session.flush()
        if db.mode == 'postgresql':
            await session.execute(text("UPDATE legal_chunks SET search_vector = to_tsvector('simple', search_text) WHERE document_id=:id"), {'id': doc_id})
    return {'file': path.name, 'status': 'ingested', 'chunks': len(chunks)}

async def ingest_all(directory: Path = RAW):
    results = []
    for path in sorted(directory.glob('*.json')):
        results.append(await ingest_file(path))
    if not results:
        raise ValueError(f'No JSON files in {directory}')
    return results

async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--directory', type=Path, default=RAW)
    args = parser.parse_args()
    await db.connect()
    try:
        await db.migrate()
        print(json.dumps(await ingest_all(args.directory), ensure_ascii=True, indent=2))
    finally:
        await db.engine.dispose()

if __name__ == '__main__':
    asyncio.run(main())
