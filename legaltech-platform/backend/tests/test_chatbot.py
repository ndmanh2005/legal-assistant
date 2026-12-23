import json
import asyncio
import shutil
import sqlite3
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_generator
from app.core.answer_format import REFUSAL_ANSWER, repair_verbatim_citations, valid_answer, valid_refusal
from app.core.config import ROOT, settings
from app.main import app
from app.services.finetuned_generator import FineTunedGenerator, FineTunedModelUnavailable


class Generator:
    def __init__(self):
        self.calls = []
        self.invalid = False

    async def complete(self, messages):
        self.calls.append(messages)
        if self.invalid:
            return '### 1. Căn cứ\nBịa đặt [Nguồn: Điều 999, Không tồn tại]\n\n### 2. Giải thích\nKhông hợp lệ.\n\n### 3. Xử lý\nKhông hợp lệ.'
        source = json.loads(messages[1]['content'])['sources'][0]
        return f'### 1. Căn cứ\n{source["citation"]}\n{source["text"]}\n\n### 2. Giải thích\nChưa đủ căn cứ để diễn giải ngoài nội dung được trích.\n\n### 3. Xử lý\nChưa đủ căn cứ để hướng dẫn bước xử lý.'


@pytest.fixture
def chatbot(tmp_path):
    previous = settings.database_url, settings.embedding_mode, settings.llm_provider, settings.chat_store_history
    database = tmp_path / 'chat.db'
    shutil.copy2(ROOT / 'data/legal_seed.sqlite3', database)
    settings.database_url = f'sqlite+aiosqlite:///{database.as_posix()}'
    settings.embedding_mode, settings.llm_provider, settings.chat_store_history = 'mock', 'finetuned', False
    generator = Generator()

    async def override():
        yield generator

    app.dependency_overrides[get_generator] = override
    try:
        with TestClient(app) as client:
            yield client, generator, database
    finally:
        app.dependency_overrides.pop(get_generator, None)
        settings.database_url, settings.embedding_mode, settings.llm_provider, settings.chat_store_history = previous


def events(response):
    result = []
    for block in response.text.replace('\r', '').split('\n\n'):
        lines = block.splitlines()
        event = next((line[6:].strip() for line in lines if line.startswith('event:')), '')
        data = '\n'.join(line[5:].strip() for line in lines if line.startswith('data:'))
        if event and data:
            result.append((event, json.loads(data)))
    return result


def test_question_is_stripped_before_length_check(chatbot):
    client, _, _ = chatbot
    assert client.post('/api/v1/chat/stream', json={'question': '   '}).status_code == 422
    assert client.post('/api/v1/chat/stream', json={'question': 'abc', 'previous_questions': ['x']}).status_code == 422
    assert client.post('/api/v1/chat/stream', json={'question': 'abc', 'session_id': 'another-user'}).status_code == 422
    assert client.get('/api/v1/search', params={'q': '   '}).status_code == 422


def test_invalid_xml_in_draft_returns_validation_error_instead_of_server_failure(chatbot):
    client, _, _ = chatbot
    payload = {'name': 'Nguyễn Văn An', 'address': '12 Trần Phú, Hà Nội', 'recipient': 'Cơ quan giải quyết',
               'target': 'Quyết định số 123', 'reason': 'Nội dung có ký tự lỗi\x00 cần kiểm tra.',
               'request': 'Đề nghị xem xét lại quyết định.', 'place': 'Hà Nội', 'signed_date': '2026-10-13'}
    assert client.post('/api/v1/draft', json=payload).status_code == 422


def test_missing_incident_facts_are_clarified_without_inference(chatbot):
    client, generator, _ = chatbot
    result = events(client.post('/api/v1/chat/stream', json={'question': 'Chạy quá tốc độ 15km/h bị phạt bao nhiêu?'}))
    assert not generator.calls
    assert result[-1][1]['clarification_required'] is True
    assert 'loại phương tiện' in ''.join(data['text'] for event, data in result if event == 'token')


def test_outside_corpus_does_not_call_model(chatbot):
    client, generator, _ = chatbot
    result = events(client.post('/api/v1/chat/stream', json={'question': 'Thủ tục ly hôn đơn phương gồm những bước nào?'}))
    assert result[-1][0] == 'done' and not generator.calls
    assert next(data['citations'] for event, data in result if event == 'citations') == []


def test_source_mode_is_explicit_and_never_invokes_model(chatbot):
    client, generator, _ = chatbot
    result = events(client.post('/api/v1/chat/stream', json={'question': 'Điều 97 Bộ luật Lao động', 'mode': 'sources'}))
    answer = ''.join(data['text'] for event, data in result if event == 'token')
    sources = next(data['citations'] for event, data in result if event == 'citations')
    assert not generator.calls and sources
    assert 'không sử dụng mô hình AI' in answer
    assert all(hit['citation'] in answer for hit in sources)


def test_valid_output_and_optional_history(chatbot):
    client, generator, database = chatbot
    query = {'question': 'Theo Điều 97 Bộ luật Lao động, kỳ hạn trả lương được nêu thế nào?'}
    result = events(client.post('/api/v1/chat/stream', json=query))
    assert result[-1][0] == 'done' and generator.calls
    with sqlite3.connect(database) as connection:
        before = connection.execute('SELECT count(*) FROM chat_messages').fetchone()[0]
    settings.chat_store_history = True
    result = events(client.post('/api/v1/chat/stream', json=query))
    assert result[-1][0] == 'done'
    with sqlite3.connect(database) as connection:
        assert connection.execute('SELECT count(*) FROM chat_messages').fetchone()[0] == before + 2


def test_invalid_output_never_releases_tokens_or_stores_orphan(chatbot):
    client, generator, database = chatbot
    generator.invalid = True
    settings.chat_store_history = True
    with sqlite3.connect(database) as connection:
        before = connection.execute('SELECT count(*) FROM chat_sessions').fetchone()[0]
    result = events(client.post('/api/v1/chat/stream', json={'question': 'Điều 97 Bộ luật Lao động'}))
    assert result[-1][0] == 'error'
    assert not any(event == 'token' for event, _ in result)
    assert any(event == 'sources' for event, _ in result)
    with sqlite3.connect(database) as connection:
        assert connection.execute('SELECT count(*) FROM chat_sessions').fetchone()[0] == before


def test_followup_context_is_bounded_and_no_client_answers_accepted(chatbot):
    client, generator, _ = chatbot
    result = events(client.post('/api/v1/chat/stream', json={
        'question': 'Còn khoản 4 thì sao?', 'previous_questions': ['Điều 97 Bộ luật Lao động quy định gì?'],
    }))
    assert result[-1][0] == 'done'
    payload = json.loads(generator.calls[-1][1]['content'])
    assert 'Điều 97' in payload['question'] and 'khoản 4' in payload['question']


def test_explicit_document_number_works_with_vietnamese_uppercase(chatbot):
    client, _, _ = chatbot
    for number in ('168/2024/NĐ-CP', '168/2024/nđ-cp', '168/2024/nd-cp'):
        result = client.get('/api/v1/search', params={'q': f'Điều 6 {number}'}).json()['results']
        assert result and all(hit['document']['number'] == '168/2024/NĐ-CP' and hit['chunk']['article_number'] == '6' for hit in result)


def test_point_d_stroke_is_filtered_without_becoming_d(chatbot):
    client, _, _ = chatbot
    result = client.get('/api/v1/search', params={'q': 'điểm đ khoản 5 Điều 6 Nghị định 168/2024/NĐ-CP'}).json()['results']
    assert result and all(hit['chunk']['point'] == 'đ' for hit in result)
    assert all(len(hit['chunk_hash']) == 64 and hit['document_hash'] for hit in result)


def test_future_effective_sources_are_excluded_for_a_dated_query(chatbot):
    client, _, _ = chatbot
    result = client.get('/api/v1/search', params={'q': 'tốc độ Nghị định 168/2024/NĐ-CP', 'as_of_date': '2020-10-01'}).json()
    assert result['results'] == [] and result['as_of_date'] == '2020-10-01'
    result = client.get('/api/v1/search', params={'q': 'tốc độ ngày 01/10/2020'}).json()
    assert all(hit['document']['effective_date'] <= '2020-10-01' for hit in result['results'])


def test_readiness_tracks_resources_separately_from_answer_quality(chatbot, monkeypatch, tmp_path):
    client, _, _ = chatbot
    settings.llm_provider = 'demo'
    result = client.get('/ready')
    assert result.status_code == 200 and result.json()['answer_quality_verified'] is False
    settings.llm_provider = 'finetuned'
    missing = FineTunedGenerator()
    missing.adapter_path = tmp_path / 'missing-model'
    monkeypatch.setattr('app.services.finetuned_generator._default_generator', missing)
    assert client.get('/ready').status_code == 503


def test_verbatim_repair_preserves_claims_and_rejects_paraphrases():
    source = {'citation': '[Nguồn: Điều 1, Văn bản mẫu]', 'text': 'Điều kiện áp dụng phải được giữ nguyên cùng toàn bộ ngoại lệ của đoạn nguồn.'}
    answer = f'### 1. Căn cứ\n{source["text"]}\n\n### 2. Giải thích\nChưa đủ căn cứ để kết luận.\n\n### 3. Xử lý\nChưa đủ căn cứ để hướng dẫn bước xử lý.'
    aligned, count = repair_verbatim_citations(answer, [source])
    assert count == 1 and valid_answer(aligned, {source['citation']})
    changed = answer.replace('phải được giữ nguyên', 'không cần giữ nguyên')
    aligned, count = repair_verbatim_citations(changed, [source])
    assert count == 0 and not valid_answer(aligned, {source['citation']})


def test_gate_rejects_refusal_with_claims_and_reordered_sections():
    assert valid_refusal(REFUSAL_ANSWER)
    assert not valid_refusal(REFUSAL_ANSWER + '\nBạn chắc chắn được bồi thường.')
    assert not valid_refusal(REFUSAL_ANSWER.replace('### 2.', '### 4.'))
    assert not valid_answer('### 1. Nguồn\n[Nguồn: A]\n\n### 3. Xử lý\nChưa đủ căn cứ để kết luận.\n\n### 2. Giải thích\nChưa đủ căn cứ để kết luận.', {'[Nguồn: A]'})
    assert not valid_answer('### 1. Nguồn\nMột đoạn có nguồn. [Nguồn: A]\n\n### 2. Giải thích\nSai. [Nguồn: chưa đóng\n\n### 3. Xử lý\nChưa đủ căn cứ để kết luận.', {'[Nguồn: A]'})


def test_adapter_config_alone_is_not_ready(tmp_path):
    generator = FineTunedGenerator()
    generator.adapter_path = tmp_path / 'adapter'
    generator.adapter_path.mkdir()
    (generator.adapter_path / 'adapter_config.json').write_text('{}')
    (tmp_path / 'training_manifest.json').write_text('{}')
    assert not generator.ready


async def test_cancel_stops_generation_and_does_not_queue_another_request():
    started, finished = threading.Event(), threading.Event()

    class SlowGenerator(FineTunedGenerator):
        def _generate(self, messages, cancelled):
            started.set()
            cancelled.wait(3)
            finished.set()
            return 'stopped'

    generator = SlowGenerator()
    task = asyncio.create_task(generator.complete([]))
    try:
        assert await asyncio.to_thread(started.wait, 2)
        with pytest.raises(FineTunedModelUnavailable, match='yêu cầu khác'):
            await generator.complete([])
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert await asyncio.to_thread(finished.wait, 2)
    finally:
        task.cancel()


def test_training_negative_examples_exclude_evaluation_questions():
    from training.prepare_sft import OUT_OF_CORPUS_QUESTIONS, out_of_corpus_records
    assert not any('lương tối thiểu' in question or 'nồng độ cồn' in question for question in OUT_OF_CORPUS_QUESTIONS)
    held = 'Thủ tục ly hôn đơn phương gồm những bước nào?'
    rows = out_of_corpus_records([], {}, 42, [held])
    assert all(row['question'] != held for row in rows)
