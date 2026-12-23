"""Inspect local project consistency without generating answers or exposing secrets.

Usage: python -m app.diagnostics --mode sources
"""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from sqlalchemy import func, select, text

from app.core import database as db
from app.core.answer_format import CITATION_GATE_VERSION
from app.core.config import ROOT, settings
from app.core.prompts import SYSTEM_PROMPT
from app.models.document import LegalChunk, LegalDocument
from app.services.embeddings import model_id
from app.services.finetuned_generator import get_default_generator
from data.chunking import CHUNKING_VERSION
from data.ingest import RAW, source_digest
from training.data_checks import validate_splits


async def inspect(mode='configured', data_dir=None):
    errors, warnings = [], []
    selected = ('sources' if settings.llm_provider == 'demo' else 'finetuned') if mode == 'configured' else mode
    result = {'mode': selected, 'chunking_version': CHUNKING_VERSION, 'citation_gate_version': CITATION_GATE_VERSION,
              'embedding_model': model_id(), 'errors': errors, 'warnings': warnings}
    try:
        await db.connect()
        async with db.session_factory() as session:
            await session.execute(text('SELECT 1'))
            documents = (await session.execute(select(LegalDocument.number, LegalDocument.content_hash))).all()
            actual = dict(documents)
            result['database'] = db.mode
            result['documents'] = len(actual)
            result['chunks'] = await session.scalar(select(func.count()).select_from(LegalChunk))
            result['embedding_counts'] = dict((await session.execute(select(LegalChunk.embedding_model, func.count()).group_by(LegalChunk.embedding_model))).all())
            if not actual or not result['chunks']:
                errors.append('Database has no searchable corpus. Run python -m data.ingest.')
            for path in sorted(RAW.glob('*.json')):
                source = json.loads(path.read_text(encoding='utf-8'))
                if actual.get(source['number']) != source_digest(source, model_id()):
                    errors.append(f'{path.name}: missing/stale ingestion for the configured chunking and embedding model.')
            if db.mode == 'sqlite' and result['chunks'] > 10000:
                warnings.append('SQLite search is capped at 10000 chunks; use PostgreSQL for the full corpus.')
            if settings.embedding_mode != 'mock' and result['embedding_counts'].get(model_id(), 0) != result['chunks']:
                warnings.append('Some corpus vectors use another model; semantic retrieval is partial. Re-ingest.')
    except Exception as exc:
        errors.append(f'Database/corpus inspection failed ({type(exc).__name__}); check configuration and migrations.')
    finally:
        if db.engine is not None:
            await db.engine.dispose()

    generator = get_default_generator()
    result['adapter_resources_available'] = generator.ready
    result['base_cached'] = generator.base_cached
    result['model_loaded'] = generator.loaded
    result['answer_quality_verified'] = False
    if selected == 'finetuned':
        if not generator.ready:
            errors.append(generator.unavailable_reason)
        if not generator.base_cached:
            errors.append('Pinned base model is not cached. Run python -m training.prepare_runtime.')
    try:
        manifest = json.loads((generator.adapter_path.parent / 'training_manifest.json').read_text(encoding='utf-8'))
        current_prompt = hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()
        if manifest.get('system_prompt_sha256') != current_prompt or manifest.get('chunking_version') != CHUNKING_VERSION:
            warnings.append('Current adapter was trained with older/unrecorded prompt or chunking. Model answer quality remains unverified.')
    except (OSError, ValueError, TypeError):
        warnings.append('No readable training manifest is available.')

    data_dir = data_dir or ROOT / 'training/data/prepared-v5'
    try:
        report = json.loads((data_dir / 'dataset_report.json').read_text(encoding='utf-8'))
        rows = {}
        for name in ('train', 'validation'):
            raw = (data_dir / f'{name}.jsonl').read_bytes()
            if report.get(f'{name}_sha256') != hashlib.sha256(raw).hexdigest():
                raise ValueError(f'{name}: dataset hash mismatch')
            rows[name] = [json.loads(line) for line in raw.decode('utf-8').splitlines() if line.strip()]
        if (report.get('chunking_version') != CHUNKING_VERSION or report.get('citation_gate_version') != CITATION_GATE_VERSION
                or report.get('system_prompt_sha256') != hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()):
            raise ValueError('Prepared dataset is stale for current runtime')
        result['training_split'] = {**validate_splits(rows['train'], rows['validation']),
                                    'train_examples': len(rows['train']), 'validation_examples': len(rows['validation'])}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        errors.append(f'Prepared training data is missing/inconsistent ({type(exc).__name__}). Run prepare_sft --output-dir training/data/prepared-v5.')
    result['status'] = 'ok' if not errors else 'needs_attention'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('configured', 'sources', 'finetuned'), default='configured')
    parser.add_argument('--data-dir', type=Path)
    args = parser.parse_args()
    result = asyncio.run(inspect(args.mode, args.data_dir))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if not result['errors'] else 1)


if __name__ == '__main__':
    main()
