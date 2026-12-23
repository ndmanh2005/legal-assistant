import logging
import math
from collections import defaultdict
from sqlalchemy import select, func, or_
from sqlalchemy.orm import selectinload, raiseload, defer
from app.core import database as db
from app.models.document import LegalDocument, LegalChunk
from app.schemas.document import SearchHit, ChunkOut, DocumentOut, SearchResponse
from app.services.embeddings import normalize, embed, model_id
from app.services.lexical import bm25_scores
from app.services.legal_query import parse_references

logger = logging.getLogger(__name__)
STOPWORDS = set('la va cua co cho thi cac nhung mot duoc trong voi ve bi phai lam gi bao nhieu toi nay khong dieu'.split())

def citation_label(chunk, document):
    location = chunk.article_number if chunk.article_number.startswith('Đoạn') else f'Điều {chunk.article_number}' if chunk.article_number else 'Trích đoạn'
    if chunk.clause_number:
        location += f', Khoản {chunk.clause_number}'
    if chunk.point:
        location += f', Điểm {chunk.point}'
    return f'[Nguồn: {location}, {document.title}]'

def rrf(rankings: list[list[str]], k=60):
    scores = defaultdict(float)
    for ranking in rankings:
        for rank, key in enumerate(ranking, 1):
            scores[key] += 1 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))

async def search(session, query: str, limit=8, issuer=None, year=None, document_type=None, as_of_date=None):
    normalized = normalize(query)
    terms = [t for t in normalized.split() if t not in STOPWORDS]
    if not terms:
        return SearchResponse(query=query, results=[], mode=db.mode)
    predicates = []
    if issuer:
        predicates.append(LegalDocument.issuer == issuer)
    if year:
        predicates.append(func.extract('year', LegalDocument.effective_date) == year)
    if document_type:
        predicates.append(LegalDocument.document_type == document_type)
    references = parse_references(query)
    cutoff = as_of_date or references.as_of_date
    if cutoff:
        predicates.append(LegalDocument.effective_date <= cutoff)
    for values, column in ((references.articles, LegalChunk.article_number),
                           (references.clauses, LegalChunk.clause_number),
                           (references.points, LegalChunk.point)):
        if values:
            predicates.append(column.in_(values))
    if references.numbers:
        normalized_number = func.lower(func.replace(func.replace(LegalDocument.number, 'Đ', 'D'), 'đ', 'd'))
        predicates.append(or_(*(normalized_number == number.replace('đ', 'd') for number in references.numbers)))
    base = select(LegalChunk).join(LegalDocument).options(
        selectinload(LegalChunk.document).options(raiseload(LegalDocument.chunks))
    ).where(*predicates)
    if model_id().startswith('mock'):
        base = base.options(defer(LegalChunk.embedding))
    warning = None
    vector = None
    try:
        # Hash fingerprints provide no semantic evidence; do not double-count BM25.
        if not model_id().startswith('mock'):
            vector = (await embed([query]))[0]
    except Exception as exc:
        logger.warning('Embedding unavailable (%s): lexical retrieval only', type(exc).__name__)
        warning = 'Embedding không khả dụng; đang tìm bằng từ khóa.'
    candidates = {}
    if db.mode == 'postgresql':
        tsq = func.to_tsquery('simple', ' | '.join(terms))
        lexical = list((await session.scalars(base.where(LegalChunk.search_vector.op('@@')(tsq)).order_by(func.ts_rank_cd(LegalChunk.search_vector, tsq).desc(), LegalChunk.id).limit(50))).all())
        semantic = []
        if vector:
            distance = LegalChunk.embedding.cosine_distance(vector)
            semantic = list((await session.scalars(base.where(LegalChunk.embedding_model == model_id(), distance < 0.85).order_by(distance, LegalChunk.id).limit(50))).all())
    else:
        # This adapter is intentionally limited to a local demonstration corpus.
        rows = list((await session.scalars(base.order_by(LegalChunk.id).limit(10001))).all())
        if len(rows) > 10000:
            rows = rows[:10000]
            warning = 'SQLite demo chỉ tìm trong 10.000 trích đoạn đầu; cần PostgreSQL để tìm đầy đủ kho lớn.'
        tokens = [row.search_text.split() for row in rows]
        scores = bm25_scores(tokens, terms)
        lexical = [row for _, row in sorted(
            ((score, row) for score, row in zip(scores, rows) if score > 0),
            key=lambda item: (-item[0], item[1].id))[:50]]
        semantic = []
        if vector:
            def cosine(row):
                if len(row.embedding) != len(vector):
                    return 0
                norm = math.sqrt(sum(value * value for value in row.embedding))
                return sum(a * b for a, b in zip(row.embedding, vector)) / norm if norm else 0
            semantic = sorted([row for row in rows if row.embedding_model == model_id() and cosine(row) > .15],
                              key=lambda row: (-cosine(row), row.id))[:50]
    # Require multiple meaningful tokens for lexical evidence, not a lone common word.
    minimum_overlap = min(2, len(set(terms)))
    lexical = [r for r in lexical if len(set(terms) & set(r.search_text.split())) >= minimum_overlap]
    for row in lexical + semantic:
        candidates[row.id] = row
    results = []
    rankings = [[row.id for row in branch] for branch in (lexical, semantic) if branch]
    maximum_rrf = len(rankings) / 61 if rankings else 1
    for key, score in rrf(rankings)[:limit]:
        row = candidates[key]
        results.append(SearchHit(chunk=ChunkOut.model_validate(row), document=DocumentOut.model_validate(row.document), score=score / maximum_rrf, citation=citation_label(row, row.document), document_hash=row.document.content_hash))
    lexical_mode = 'bm25' if db.mode == 'sqlite' else 'fts'
    return SearchResponse(query=query, results=results, mode=f'{db.mode}/{lexical_mode}{"+vector/rrf" if vector else ""}/{model_id()}', warning=warning, as_of_date=cutoff)
