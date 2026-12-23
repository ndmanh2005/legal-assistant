import asyncio
import copy
import json
import math
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select, text

from app.core import database as db
from app.core.config import settings
from app.models.document import LegalDocument
from app.services.embeddings import normalize_vectors
from app.services.legal_query import parse_references
from app.services.lexical import bm25_scores
from app.services.rag_service import conversation_query
from data.chunking import legal_chunks
from training.data_checks import accumulation_weights, validate_splits
from app.core.answer_format import REFUSAL_ANSWER


def test_point_d_and_d_stroke_are_distinct_and_unicode_is_composed():
    assert parse_references('điểm đ khoản 5 Điều 6').points == ('đ',)
    assert parse_references('điểm d khoản 5 Điều 6').points == ('d',)
    assert parse_references('ĐIỂM Đ KHOẢN 5 ĐIỀU 6').points == ('đ',)
    assert parse_references('Điều 94 và Điều 97').articles == ('94', '97')
    assert parse_references('Điều 9 của 28/VBHN-VPQH').numbers == ('28/vbhn-vpqh',)


def test_new_article_does_not_inherit_old_clause_or_point():
    context = 'Điểm đ khoản 5 Điều 6 Nghị định 168/2024/NĐ-CP\nThông tin/câu hỏi bổ sung: Còn Điều 7?'
    references = parse_references(context)
    assert references.articles == ('7',) and not references.clauses and not references.points
    assert references.numbers == ('168/2024/nđ-cp',)
    references = parse_references(context.rsplit(':', 1)[0] + ': Còn khoản 4?')
    assert references.articles == ('6',) and references.clauses == ('4',) and not references.points


def test_incident_dates_are_unambiguous_and_do_not_parse_document_numbers():
    from app.services.legal_query import incident_date
    from datetime import date
    assert incident_date('Vụ việc ngày 01/10/2020') == date(2020, 10, 1)
    assert incident_date('Nghị định 168/2024/NĐ-CP') is None
    assert incident_date('ngày 31/02/2026') is None
    assert incident_date('từ 01/01/2020 đến 02/01/2020') is None


def test_followup_keeps_root_and_new_topic_can_reset_context():
    history = ['Chạy quá tốc độ 15km/h bị phạt bao nhiêu?', 'Xe máy ngày 01/10/2026']
    assert '15km/h' in conversation_query('Còn phải chuẩn bị gì?', history)
    assert conversation_query('Thủ tục ly hôn đơn phương thế nào?', history) == 'Thủ tục ly hôn đơn phương thế nào?'


def test_multiline_parent_conditions_survive_chunking():
    content = 'Điều 1. Phạm vi\nChỉ áp dụng khi có điều kiện A.\n1. Quy định cho các hành vi:\ntrừ trường hợp có ngoại lệ B:\na) Hành vi thứ nhất.\nb) Hành vi thứ hai.\n2. Nội dung khác.'
    chunks = legal_chunks(content)
    for point in ('a', 'b'):
        chunk = next(row for row in chunks if row['point'] == point)
        assert 'điều kiện A' in chunk['content'] and 'ngoại lệ B' in chunk['content']
        assert chunk['clause_number'] == '1'
    second = next(row for row in chunks if row['clause_number'] == '2')
    assert 'điều kiện A' in second['content'] and 'ngoại lệ B' not in second['content']


def test_bm25_rewards_specific_short_matches_and_handles_empty_input():
    corpus = [['luong', 'cham'], ['luong'] * 200 + ['khac'] * 300, ['bao', 'hiem']]
    scores = bm25_scores(corpus, ['luong', 'cham'])
    assert scores[0] > scores[1] > scores[2]
    assert scores == bm25_scores(corpus, ['luong', 'cham', 'luong'])
    assert bm25_scores([], ['luong']) == []


@pytest.mark.parametrize('vectors', [[[float('nan')]], [[float('inf')]], [[0., 0.]], [[True]], [[1.] * 1537], []])
def test_invalid_external_vectors_are_rejected(vectors):
    with pytest.raises(ValueError):
        normalize_vectors(vectors, 1)


def test_vectors_have_unit_length_and_preserve_cosine():
    a, b = normalize_vectors([[3., 4.], [0., 7.]], 2)
    assert len(a) == 1536 and sum(x * x for x in a) == pytest.approx(1)
    assert sum(x * y for x, y in zip(a, b)) == pytest.approx(.8)


def test_token_weighted_accumulation_matches_full_window_gradients():
    import torch
    groups = [[{'labels': [-100, 1, 1, 1]}], [{'labels': [-100, 1]}], [{'labels': [-100, 1, 1]}]]
    weights = accumulation_weights(groups, 2)
    assert weights == [.75, .25, 1.]
    parameter = torch.tensor(2., requires_grad=True)
    target_groups = [torch.tensor([1., 2., 4.]), torch.tensor([5.])]
    for weight, targets in zip(weights, target_groups):
        (((parameter - targets) ** 2).mean() * weight).backward()
    expected = 2 * (2. - torch.cat(target_groups)).mean()
    assert parameter.grad.item() == pytest.approx(expected.item())


def test_split_validation_rejects_article_leakage():
    def row(identifier, group):
        return {'id': identifier, 'group_id': group, 'kind': 'abstain', 'completion': REFUSAL_ANSWER,
                'user_prompt': json.dumps({'question': 'Nguồn nào phù hợp?', 'sources': []})}
    with pytest.raises(ValueError, match='overlap'):
        validate_splits([row('train', 'document:1')], [row('val', 'document:1')])
    assert validate_splits([row('train', 'document:1')], [row('val', 'document:2')])['train_groups'] == 1


def test_small_distractor_pool_cannot_loop_forever():
    import random
    from training.prepare_sft import pick_distractors
    item = {'group_id': 'a'}
    assert pick_distractors(random.Random(42), item, [item], {'a': [item]}, 3, 100) == []


def test_backup_is_independent_and_never_overwrites_source(tmp_path):
    import sqlite3
    from data.backup import backup
    source, target = tmp_path / 'source.db', tmp_path / 'backup.db'
    with sqlite3.connect(source) as connection:
        connection.execute('CREATE TABLE sample(value TEXT)')
        connection.execute("INSERT INTO sample VALUES ('original')")
    backup(source, target)
    with sqlite3.connect(target) as connection:
        connection.execute("UPDATE sample SET value='copy'")
    with sqlite3.connect(source) as connection:
        assert connection.execute('SELECT value FROM sample').fetchone()[0] == 'original'
    with pytest.raises(ValueError):
        backup(source, source)
    with pytest.raises(ValueError):
        backup(source, target)


async def test_fk_enabled_on_first_pooled_connection_and_partial_ingest_is_atomic(tmp_path, monkeypatch):
    from data.ingest import RAW, ingest_file
    old_url = settings.database_url
    settings.database_url = f'sqlite+aiosqlite:///{(tmp_path / "atomic.db").as_posix()}'
    await db.connect()
    try:
        await db.migrate()
        async with db.session_factory() as session:
            assert await session.scalar(text('PRAGMA foreign_keys')) == 1
        source = json.loads((RAW / 'bo_luat_lao_dong_2019.json').read_text(encoding='utf-8'))
        source['number'] = 'TEST-INCOMPLETE'
        path = tmp_path / 'source.json'
        path.write_text(json.dumps(source), encoding='utf-8')
        monkeypatch.setattr('data.ingest.embed', AsyncMock(return_value=[]))
        with pytest.raises(ValueError, match='incomplete embedding batch'):
            await ingest_file(path)
        async with db.session_factory() as session:
            assert await session.scalar(select(func.count()).select_from(LegalDocument)) == 0
    finally:
        await db.engine.dispose()
        settings.database_url = old_url
