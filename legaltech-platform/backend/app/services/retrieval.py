"""Query expansion, relevance filtering and reranking shared by chat and evaluation."""
from dataclasses import dataclass
from app.schemas.document import SearchHit, SearchResponse
from app.services.embeddings import normalize
from app.services.search_service import STOPWORDS, search

RETRIEVAL_VERSION = 'bm25-rrf-v2'

# Query concepts must occur together in a passage; two unrelated common words
# (e.g. "thủ tục" and "đơn phương") are not evidence for a divorce question.
TOPIC_PHRASES = (
    'ly hon', 'ket hon', 'thua ke', 'dat dai', 'so do', 'thue thu nhap',
    'xay dung', 'bao hiem y te', 'huu tri', 'that nghiep', 'khieu nai',
    'toc do', 'luong toi thieu',
)

SPECIALISTS = (
    ("traffic", "Trợ lý giao thông", ("giao thông", "tốc độ", "vượt tốc độ", "xe máy", "ô tô", "phạt nguội")),
    ("labor", "Trợ lý lao động", ("lao động", "tiền lương", "trả lương", "công ty", "người sử dụng lao động")),
    ("unemployment", "Trợ lý việc làm", ("thất nghiệp", "trợ cấp", "bảo hiểm thất nghiệp")),
    ("complaint", "Trợ lý khiếu nại", ("khiếu nại", "quyết định xử phạt", "đơn khiếu nại", "tố cáo")),
)


def route_specialist(question: str) -> tuple[str, str]:
    normalized = normalize(question)
    matches = []
    for role, label, markers in SPECIALISTS:
        score = max((len(normalize(marker)) for marker in markers if normalize(marker) in normalized), default=0)
        if score:
            matches.append((score, role, label))
    if matches:
        _, role, label = max(matches, key=lambda item: item[0])
        return role, label
    return "general", "Trợ lý tra cứu pháp luật"


def parse_legal_query(question: str) -> str:
    """Expand common legal intents with retrieval terms, without adding legal facts."""
    normalized = normalize(question)
    additions = []
    if "toc do" in normalized or "vuot toc do" in normalized:
        additions.extend(("xe oto", "xe may", "muc phat", "chay qua toc do", "nghi dinh 168"))
    if "that nghiep" in normalized or "tro cap" in normalized:
        additions.extend(("bao hiem that nghiep", "dieu kien", "ho so", "thoi han", "muc huong"))
    if "khieu nai" in normalized or "quyet dinh xu phat" in normalized:
        additions.extend(("thoi hieu", "thoi han", "nguoi giai quyet", "thu tuc", "quyet dinh hanh chinh"))
    if "tien luong" in normalized or "tra luong" in normalized:
        additions.extend(("ngay tra luong", "tra cham", "muc luong toi thieu", "boi thuong"))
    if not additions:
        return question
    return question + " " + " ".join(additions)


def rerank_hits(question, hits, limit=4):
    """Lightweight deterministic rerank; it complements RRF and calls no model/API."""
    query_terms = set(normalize(question).split()) - STOPWORDS
    focus = question.rsplit('Thông tin/câu hỏi bổ sung:', 1)[-1]
    normalized_question = normalize(focus)
    concepts = [phrase for phrase in TOPIC_PHRASES if phrase in normalized_question]
    if not concepts:
        concepts = [phrase for phrase in TOPIC_PHRASES if phrase in normalize(question)]
    rescored = []
    for hit in hits:
        text = normalize(" ".join((hit.chunk.content, hit.document.title, hit.chunk.article_title))).split()
        body_terms = set(text)
        if concepts and not all(phrase in ' '.join(text) for phrase in concepts):
            continue
        overlap = len(query_terms & body_terms)
        coverage = overlap / max(1, len(query_terms))
        if overlap < min(2, len(query_terms)):
            continue
        score = float(hit.score) * 0.55 + coverage * 0.45
        rescored.append((score, hit))
    rescored.sort(key=lambda pair: (-pair[0], pair[1].chunk.id))
    return [hit for _, hit in rescored[:limit]]



@dataclass
class RetrievedEvidence:
    result: SearchResponse
    hits: list[SearchHit]
    rewritten: bool = False


async def retrieve_evidence(session, question, limit=4, candidate_limit=12, as_of_date=None):
    result = await search(session, question, limit=candidate_limit, as_of_date=as_of_date)
    hits = rerank_hits(question, result.results, limit=limit)
    expanded = parse_legal_query(question)
    rewritten = False
    if not hits and expanded != question:
        rewritten = True
        result = await search(session, expanded, limit=candidate_limit, as_of_date=as_of_date)
        hits = rerank_hits(question, result.results, limit=limit)
    return RetrievedEvidence(result, hits, rewritten)
