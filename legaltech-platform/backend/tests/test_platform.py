import json
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient
from docx import Document
from sqlalchemy import select, func
from sqlalchemy.dialects import postgresql
from app.core.config import settings
from app.core import database as db
from app.models.document import LegalDocument, LegalChunk
from app.services.embeddings import mock_embedding, normalize
from app.services.search_service import rrf
from app.services.rag_service import valid_answer
from data.chunking import legal_chunks
from data.ingest import ingest_all, ingest_file, RAW

@pytest.fixture
def client(tmp_path, monkeypatch):
    old_url, old_key, old_mode = settings.database_url, settings.openai_api_key, settings.embedding_mode
    settings.database_url = f'sqlite+aiosqlite:///{(tmp_path / "test.db").as_posix()}'
    settings.openai_api_key = ''
    settings.embedding_mode = 'mock'
    from app.services.finetuned_generator import FineTunedGenerator
    generator = FineTunedGenerator()
    generator.adapter_path = tmp_path / 'missing-adapter'
    monkeypatch.setattr('app.services.finetuned_generator._default_generator', generator)
    from app.main import app
    with TestClient(app) as client:
        yield client
    settings.database_url, settings.openai_api_key, settings.embedding_mode = old_url, old_key, old_mode

def test_hierarchy_preserves_parent_context():
    chunks = legal_chunks('Chương II\nĐiều 5. Vi phạm\n5. Phạt từ 3 đến 5 triệu:\na) Chạy quá tốc độ;\nb) Vượt đèn đỏ.\nĐiều 6. Quyền\n1. Được giải trình.')
    point = next(c for c in chunks if c['point']=='b')
    assert point['article_number']=='5' and point['clause_number']=='5'
    assert 'Phạt từ 3 đến 5 triệu' in point['content']
    assert 'Chạy quá tốc độ' not in point['content']
    assert chunks[-1]['article_number']=='6' and chunks[-1]['clause_number']=='1'

def test_case_not_given_fictitious_article():
    chunks = legal_chunks('[2] Nội dung án lệ không có điều khoản.')
    assert chunks[0]['article_number']=='Đoạn 2'

def test_embeddings_deterministic_normalized():
    vector = mock_embedding('trả lương đúng hạn')
    assert len(vector)==1536 and vector==mock_embedding('trả lương đúng hạn')
    assert abs(sum(x*x for x in vector)-1)<1e-8
    assert normalize('Đúng HẠN')=='dung han'

def test_rrf_combines_rankings():
    result=rrf([['a','b'],['b','c']])
    assert result[0][0]=='b'

def test_postgresql_vector_sql():
    stmt=select(LegalChunk.id).order_by(LegalChunk.embedding.cosine_distance([.1]*1536))
    assert '<=>' in str(stmt.compile(dialect=postgresql.dialect()))

def test_endpoints_and_filters(client):
    assert client.get('/health').json()['database']=='sqlite'
    assert client.get('/api/v1/stats').json()['documents']==len(list(RAW.glob('*.json')))
    result=client.get('/api/v1/search',params={'q':'trả lương','document_type':'Bộ luật'}).json()
    assert result['results']
    assert all(h['document']['number']=='45/2019/QH14' for h in result['results'])
    first=result['results'][0]
    detail=client.get('/api/v1/documents/'+first['document']['id']).json()
    assert first['chunk']['id'] in [c['id'] for c in detail['chunks']]
    assert 'embedding' not in detail['chunks'][0]
    assert client.get('/api/v1/documents/missing').status_code==404
    assert client.get('/api/v1/search',params={'q':'x'}).status_code==422
    assert client.get('/api/v1/search',params={'q':'trả lương','year':1999}).json()['results']==[]

def _events(text):
    events=[]
    for block in text.replace('\r\n','\n').split('\n\n'):
        lines=block.splitlines()
        if len(lines)>1 and lines[0].startswith('event:'):
            events.append((lines[0][7:],json.loads(lines[1][6:])))
    return events

def test_stream_citations_and_no_source(client):
    old=settings.llm_provider
    settings.llm_provider='demo'
    try:
        response=client.post('/api/v1/chat/stream',json={'question':'trả lương đúng hạn'})
        assert response.status_code==200 and 'text/event-stream' in response.headers['content-type']
        events=_events(response.text)
        answer=''.join(d['text'] for e,d in events if e=='token')
        citations=next(d['citations'] for e,d in events if e=='citations')
        assert citations and all(c['citation'] in answer for c in citations)
        assert events[-1][0]=='done'
        unknown=client.post('/api/v1/chat/stream',json={'question':'xyzabcqwertyunknown'})
        unknown_answer=''.join(d['text'] for e,d in _events(unknown.text) if e=='token')
        assert 'Chưa tìm thấy nguồn' in unknown_answer
    finally:
        settings.llm_provider=old

def test_draft_docx_and_validation(client):
    payload=dict(name='Nguyễn Văn An',address='12 Trần Phú, Hà Nội',recipient='Cơ quan giải quyết',target='Quyết định số 123',reason='Quyết định có nội dung cần xem xét lại.',request='Đề nghị xem xét lại quyết định.',place='Hà Nội',signed_date='2026-10-13',attachments='Bản sao quyết định')
    response=client.post('/api/v1/draft',json=payload)
    assert response.status_code==200
    doc=Document(BytesIO(response.content))
    text='\n'.join(p.text for p in doc.paragraphs)
    assert 'ĐƠN KHIẾU NẠI' in text and payload['name'] in text and payload['reason'] in text
    assert client.post('/api/v1/draft',json={}).status_code==422

async def test_ingestion_idempotent_and_atomic(tmp_path):
    old_url=settings.database_url
    settings.database_url=f'sqlite+aiosqlite:///{(tmp_path / "ingest.db").as_posix()}'
    await db.connect()
    try:
        await db.migrate()
        first=await ingest_all()
        second=await ingest_all()
        assert all(x['status']=='unchanged' for x in second)
        async with db.session_factory() as session:
            before=await session.scalar(select(func.count()).select_from(LegalChunk))
        assert before==sum(x['chunks'] for x in first)
        source=json.loads((RAW/'bo_luat_lao_dong_2019.json').read_text(encoding='utf-8'))
        source['note']='Changed metadata'
        changed=tmp_path/'changed.json'
        changed.write_text(json.dumps(source),encoding='utf-8')
        with patch('data.ingest.embed',new=AsyncMock(side_effect=RuntimeError('provider failed'))):
            with pytest.raises(RuntimeError):
                await ingest_file(changed)
        async with db.session_factory() as session:
            assert await session.scalar(select(func.count()).select_from(LegalChunk))==before
            doc=await session.scalar(select(LegalDocument).where(LegalDocument.number==source['number']))
            assert doc.note!='Changed metadata'
        await ingest_file(changed)
        async with db.session_factory() as session:
            assert await session.scalar(select(func.count()).select_from(LegalChunk))==before
    finally:
        await db.engine.dispose()
        settings.database_url=old_url

def test_reject_invented_citations():
    assert not valid_answer('1. Test\n2. Test\n3. Test\n[Nguồn: Điều 999, Bịa đặt]',[])

class FakeGenerator:
    """Stands in for the LoRA generator; receives exactly the runtime messages."""
    def __init__(self, behaviour):
        self.behaviour=behaviour
        self.messages=None
    async def complete(self, messages):
        self.messages=messages
        if self.behaviour=='fail':
            raise RuntimeError('simulated model failure')
        sources=json.loads(messages[1]['content'])['sources']
        label=sources[0]['citation']
        if self.behaviour=='invented':
            return '### 1. Căn cứ\nBịa. [Nguồn: Điều 999, Văn bản bịa]\n\n### 2. Giải thích\nx [Nguồn: Điều 999, Văn bản bịa]\n\n### 3. Lời khuyên\nchưa đủ căn cứ.'
        if self.behaviour=='refuse':
            from app.core.answer_format import REFUSAL_ANSWER
            return REFUSAL_ANSWER
        return f'### 1. Căn cứ pháp lý trực tiếp\nNguồn đã truy xuất.\n{label}\n\n### 2. Giải thích hành vi\nCần đối chiếu nội dung nguồn. {label}\n\n### 3. Lời khuyên\nChưa đủ căn cứ để hướng dẫn bước xử lý.'

@pytest.mark.parametrize('behaviour,expected_event,expected_text',[
    ('ok','done','Nguồn đã truy xuất'),
    ('refuse','done','Chưa tìm thấy căn cứ phù hợp'),
    ('invented','error','chưa đạt kiểm tra trích dẫn'),
    ('fail','error','Không thể tạo câu trả lời từ mô hình local'),
])
def test_finetuned_generator_gate(client,behaviour,expected_event,expected_text):
    from app.main import app
    from app.api.deps import get_generator
    fake=FakeGenerator(behaviour)
    async def override():
        yield fake
    app.dependency_overrides[get_generator]=override
    try:
        response=client.post('/api/v1/chat/stream',json={'question':'trả lương đúng hạn'})
        events=_events(response.text)
        assert events[-1][0]==expected_event
        assert expected_text in response.text
        payload=json.loads(fake.messages[1]['content'])
        assert set(payload)=={'question','sources'} and payload['sources']
        assert set(payload['sources'][0])=={'citation','text','status','note'}
    finally:
        app.dependency_overrides.clear()

def test_missing_adapter_fails_closed(client):
    response=client.post('/api/v1/chat/stream',json={'question':'trả lương đúng hạn'})
    assert _events(response.text)[-1][0]=='error'
    assert client.get('/health').json()['fine_tuned_adapter_ready'] is False

def test_sft_dataset_matches_runtime_gate(tmp_path):
    from training.prepare_sft import load_corpus, build_answer, REFUSAL_ANSWER
    from app.core.answer_format import valid_answer as gate, valid_refusal, is_refusal
    items=load_corpus(RAW)
    for item in items:
        answer=build_answer(item['doc'],item['chunk'],item['citation'])
        assert gate(answer,{item['citation']}) and not is_refusal(answer)
        assert item['chunk']['content'] in answer
    assert valid_refusal(REFUSAL_ANSWER) and not gate(REFUSAL_ANSWER,set())
