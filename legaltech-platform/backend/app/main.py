import logging
import json
import hashlib
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, func
from pathlib import Path
from app.core import database as db
from app.core.config import settings
from app.core.answer_format import CITATION_GATE_VERSION
from app.core.prompts import SYSTEM_PROMPT
from data.chunking import CHUNKING_VERSION
from app.services.retrieval import RETRIEVAL_VERSION
from app.services.finetuned_generator import get_default_generator
from app.models.document import LegalDocument
from app.api.v1.router import router
from app.core.database import get_session
from data.ingest import ingest_all

logging.basicConfig(level=logging.INFO)

@asynccontextmanager
async def lifespan(app):
    await db.connect()
    try:
        await db.migrate()
        async with db.session_factory() as session:
            empty = not await session.scalar(select(func.count()).select_from(LegalDocument))
        if empty or settings.auto_ingest_on_startup:
            await ingest_all()
        if settings.llm_provider == 'finetuned':
            generator = get_default_generator()
            if generator.ready:
                logging.info('Project LoRA artifacts and inference libraries are available; model loads on first request. RAG is retrieval only.')
            else:
                logging.warning('Project LoRA unavailable: %s', generator.unavailable_reason)
        else:
            logging.warning('Explicit DEMO generation mode enabled; this mode does not use a trained model.')
        yield
    finally:
        await db.engine.dispose()

app = FastAPI(title='Pháp Điển API',version='1.0.0',lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=settings.cors_origins,allow_methods=['GET','POST'],allow_headers=['Content-Type'])
app.include_router(router)

@app.get('/health')
async def health():
    generator = get_default_generator()
    evaluation = None
    report_path = Path(__file__).resolve().parents[1] / 'training' / 'evaluation' / 'results' / 'latest.json'
    try:
        report = json.loads(report_path.read_text(encoding='utf-8'))
        metrics = report['results']['finetuned_lora']['eval_cases']['metrics']
        evaluation = {
            'created_at_utc': report.get('created_at_utc'),
            'max_new_tokens': report.get('generation', {}).get('max_new_tokens'),
            'n': metrics.get('n'),
            'exact_supported_answer_accuracy': metrics.get('exact_supported_answer_accuracy'),
            'citation_gate_pass_rate': metrics.get('citation_gate_pass_rate'),
            'citation_gate_version': report.get('citation_gate_version'),
            'matches_current_gate': report.get('citation_gate_version') == CITATION_GATE_VERSION,
            'matches_current_runtime': (
                report.get('citation_gate_version') == CITATION_GATE_VERSION
                and report.get('chunking_version') == CHUNKING_VERSION
                and report.get('system_prompt_sha256') == hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()
                and report.get('training_manifest_sha256') == hashlib.sha256((generator.adapter_path.parent / 'training_manifest.json').read_bytes()).hexdigest()
            ),
        }
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {
        'status':'ok',
        'database':db.mode,
        'embedding_mode':settings.embedding_mode,
        'llm_provider':settings.llm_provider,
        'base_model':settings.finetuned_base_model,
        'fine_tuned_adapter_ready':generator.ready,
        'fine_tuned_base_cached':generator.base_cached,
        'fine_tuned_model_loaded':generator.loaded,
        'fine_tuned_unavailable_reason':generator.unavailable_reason,
        'fine_tuned_evaluation': evaluation,
        'chat_modes':['finetuned', 'sources'],
        'chat_store_history':settings.chat_store_history,
        'citation_gate_version':CITATION_GATE_VERSION,
        'chunking_version':CHUNKING_VERSION,
        'retrieval_version':RETRIEVAL_VERSION,
        'sample_data':True,
    }


@app.get('/ready')
async def readiness(session=Depends(get_session)):
    """Runtime resources only; never a claim about legal/model answer quality."""
    try:
        await session.execute(text('SELECT 1'))
        count = await session.scalar(select(func.count()).select_from(LegalDocument))
    except Exception:
        return JSONResponse({'status': 'not_ready', 'reason': 'database_unavailable'}, status_code=503)
    generator = get_default_generator()
    model_ready = settings.llm_provider == 'demo' or (generator.ready and generator.base_cached)
    ready = bool(count) and model_ready
    return JSONResponse({'status': 'ready' if ready else 'not_ready', 'documents': count,
                         'model_resources_available': model_ready,
                         'answer_quality_verified': False}, status_code=200 if ready else 503)
