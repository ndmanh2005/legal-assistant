"""Answer format shared by training data generation, evaluation and the runtime citation gate.

Pure Python (no DB / torch imports) so that training scripts on Colab can import it.
"""
import json
import re

CITATION_GATE_VERSION = 2
SAFE_UNCITED_PARAGRAPHS = {
    'Chưa đủ căn cứ để kết luận.',
    'Chưa đủ căn cứ để diễn giải ngoài nội dung được trích.',
    'Chưa đủ căn cứ để hướng dẫn bước xử lý.',
}

SECTION_TITLES = (
    '### 1. Căn cứ pháp lý trực tiếp',
    '### 2. Giải thích hành vi & xác định mức phạt / quyền lợi',
    '### 3. Lời khuyên hoặc các bước tố tụng cần làm',
)

ABSTENTION_MARKERS = ('chưa tìm thấy căn cứ', 'chưa đủ căn cứ', 'không có nguồn phù hợp', 'không tìm thấy nguồn')

REFUSAL_ANSWER = (
    f'{SECTION_TITLES[0]}\n'
    'Chưa tìm thấy căn cứ phù hợp trong các trích đoạn được cung cấp.\n\n'
    f'{SECTION_TITLES[1]}\n'
    'Chưa đủ căn cứ để kết luận về hành vi, mức phạt hoặc quyền lợi.\n\n'
    f'{SECTION_TITLES[2]}\n'
    'Cần bổ sung văn bản đang có hiệu lực hoặc dữ kiện cụ thể (thời điểm, đối tượng, loại phương tiện); '
    'hiện chưa đủ căn cứ để hướng dẫn bước xử lý.'
)

CITATION_RE = re.compile(r'\[Nguồn:[^\]]+\]')


def build_user_message(question: str, sources: list[dict]) -> str:
    """Exact user-turn payload used at training time AND at inference time (rag_service)."""
    return json.dumps({'question': question, 'sources': sources}, ensure_ascii=False)


def source_payload(citation: str, text: str, status: str, note: str) -> dict:
    return {'citation': citation, 'text': text, 'status': status, 'note': note}


def _has_three_sections(answer: str) -> bool:
    # Numbered clauses inside quoted statutes are not answer headings.
    return re.findall(r'(?:^|\n)###\s+(\d+)\.\s', answer) == ['1', '2', '3']


def is_refusal(answer: str) -> bool:
    """True when section 1 (the legal basis) says no basis was found. A leading status warning is ignored."""
    match = re.search(r'(?:^|\n)(?:###\s*)?1\.', answer)
    section1 = answer[match.start():] if match else answer
    section1 = re.split(r'(?:^|\n)(?:###\s*)?2\.', section1, maxsplit=1)[0].lower()
    return any(marker in section1 for marker in ABSTENTION_MARKERS)


def valid_refusal(answer: str) -> bool:
    """Only the reviewed, fixed refusal can be released without citations."""
    # Never release arbitrary legal claims just because section 1 contains a refusal.
    return ' '.join(answer.split()).casefold() == ' '.join(REFUSAL_ANSWER.split()).casefold()


def valid_answer(answer: str, allowed_citations) -> bool:
    """Structural citation gate: 3 sections, only known citations, every paragraph cited or abstaining."""
    allowed = set(allowed_citations)
    labels = CITATION_RE.findall(answer)
    if not (labels and all(label in allowed for label in labels) and _has_three_sections(answer)):
        return False
    sections = re.split(r'(?:^|\n)###\s+[123]\.\s+[^\n]*(?:\n|$)', answer)[1:]
    if len(sections) != 3 or any(not CITATION_RE.sub('', section).strip() for section in sections):
        return False
    for paragraph in re.split(r'\n\s*\n', answer):
        content = re.sub(r'^###\s+[123]\.\s*[^\n]+(?:\n|$)', '', paragraph.strip()).strip()
        if content and not CITATION_RE.search(content) and content not in SAFE_UNCITED_PARAGRAPHS:
            return False
    return True


def repair_verbatim_citations(answer: str, sources: list[dict]) -> tuple[str, int]:
    """Attach a source ONLY to an uncited paragraph quoting an entire passage.

    This never repairs paraphrases, invented claims, unknown citations or malformed
    sections. The resulting answer must still pass valid_answer. All prose stays
    exactly as generated; only a demonstrably supported citation is appended.
    """
    if not _has_three_sections(answer):
        return answer, 0
    paragraphs = re.split(r'\n\s*\n', answer)
    repaired = 0
    for index, paragraph in enumerate(paragraphs):
        content = re.sub(r'^(?:###\s*)?[123]\.\s*[^\n]+(?:\n|$)', '', paragraph.strip()).strip()
        if not content or CITATION_RE.search(content) or content in SAFE_UNCITED_PARAGRAPHS:
            continue
        normalized = ' '.join(content.split())
        if len(normalized) < 40:
            continue
        for source in sources:
            # Accept the whole passage, optionally without its article heading.
            # Do not accept arbitrary substrings: they could omit a qualification.
            complete = ' '.join(source['text'].split())
            body = re.sub(r'^Điều\s+[^\n]+\n', '', source['text'], count=1)
            if normalized in (complete, ' '.join(body.split())):
                paragraphs[index] = paragraph.rstrip() + ' ' + source['citation']
                repaired += 1
                break
    return '\n\n'.join(paragraphs), repaired
