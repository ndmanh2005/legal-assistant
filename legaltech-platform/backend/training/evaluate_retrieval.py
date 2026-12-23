"""Measure retrieval independently of generation on the hand-authored checklist.

No model is loaded, no corpus is changed, and no training artifact is overwritten.
Run: python -m training.evaluate_retrieval
"""
import argparse
import asyncio
import json
import hashlib
from datetime import datetime, timezone
from pathlib import Path

from app.core import database as db
from app.core.config import ROOT, settings
from app.services.retrieval import RETRIEVAL_VERSION, retrieve_evidence
from app.models.document import LegalDocument
from sqlalchemy import select
from data.chunking import CHUNKING_VERSION


def matches(hit, case):
    return all((
        hit.document.number == case['source_number'],
        hit.chunk.article_number == case['source_article'],
        not case.get('source_clause') or hit.chunk.clause_number == case['source_clause'],
        not case.get('source_point') or hit.chunk.point == case['source_point'],
    ))


async def evaluate(cases_path, output, limit=4, database_url=None):
    settings.database_url = database_url or f'sqlite+aiosqlite:///{(ROOT / "data/legal_seed.sqlite3").as_posix()}'
    settings.allow_sqlite_fallback = False
    await db.connect()
    try:
        cases = json.loads(cases_path.read_text(encoding='utf-8'))['cases']
        rows = []
        async with db.session_factory() as session:
            corpus = (await session.execute(select(LegalDocument.number, LegalDocument.content_hash).order_by(LegalDocument.number))).all()
            for case in cases:
                evidence = await retrieve_evidence(session, case['question'], limit=limit)
                hits = evidence.hits
                rank = next((i for i, hit in enumerate(hits, 1) if case['answerable'] and matches(hit, case)), None)
                rows.append({
                    'id': case['id'], 'answerable': case['answerable'], 'expected_source_rank': rank,
                    'retrieved_count': len(hits),
                    'citations': [hit.citation for hit in hits],
                })
        supported = [row for row in rows if row['answerable']]
        unsupported = [row for row in rows if not row['answerable']]
        report = {
            'created_at_utc': datetime.now(timezone.utc).isoformat(),
            'method': 'Shared runtime retrieval, query rewrite, grading and reranking (12 candidates); no gold passages supplied.',
            'limitations': 'Small hand-authored checklist, not an expert legal review or a representative benchmark.',
            'database': db.mode, 'embedding_mode': settings.embedding_mode, 'k': limit,
            'retrieval_version': RETRIEVAL_VERSION, 'chunking_version': CHUNKING_VERSION,
            'corpus_fingerprint': hashlib.sha256(json.dumps([list(row) for row in corpus], ensure_ascii=False).encode()).hexdigest(),
            'metrics': {
                'n': len(rows), 'n_answerable': len(supported),
                'hit_at_k': sum(row['expected_source_rank'] is not None for row in supported) / len(supported) if supported else None,
                'mrr_at_k': sum(1 / row['expected_source_rank'] for row in supported if row['expected_source_rank']) / len(supported) if supported else None,
                'no_evidence_accuracy': sum(row['retrieved_count'] == 0 for row in unsupported) / len(unsupported) if unsupported else None,
            },
            'cases': rows,
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({'report': str(output), 'metrics': report['metrics']}, ensure_ascii=True))
        return report
    finally:
        await db.engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=Path, default=ROOT / 'training/data/eval_cases.json')
    parser.add_argument('--output', type=Path, default=ROOT / 'training/evaluation/results/retrieval-latest.json')
    parser.add_argument('--limit', type=int, choices=range(1, 13), default=4)
    parser.add_argument('--database-url', default=None)
    args = parser.parse_args()
    asyncio.run(evaluate(args.cases, args.output, args.limit, args.database_url))
