"""Build a traceable, source-grounded SFT set for the Pháp Điển LoRA (v2).

Design goals
------------
* **Train/inference parity**: every user turn is exactly the JSON payload that
  ``app.services.rag_service`` sends at runtime: ``{"question": ..., "sources": [...]}``
  with up to 4 retrieved passages ({citation, text, status, note}).
* **Grounded, extractive answers**: the three-section answer only quotes text that
  is present in the gold passage and only cites the gold citation. Nothing is
  invented; general advice paragraphs always carry the phrase "chưa đủ căn cứ".
* **Learn to select**: the gold passage is mixed with distractor passages
  (sibling clauses of the same article + random passages), in random order.
* **Learn to abstain**: some examples contain no relevant passage (only
  distractors, or no sources at all); the target is the fixed refusal.
* **Honest split**: split by (document, article). Groups used by the hand-written
  ``eval_cases.json`` are forced into validation so the final evaluation is held out.
* Every generated answer is checked with the same citation gate used by the API.
"""
import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(BACKEND))
from app.core.answer_format import (  # noqa: E402
    CITATION_GATE_VERSION, REFUSAL_ANSWER, SECTION_TITLES, build_user_message, source_payload, valid_answer, valid_refusal,
)
from app.core.prompts import SYSTEM_PROMPT
from data.chunking import CHUNKING_VERSION, legal_chunks  # noqa: E402

DEFAULT_RAW = BACKEND / 'data' / 'raw'
DEFAULT_OUT = HERE / 'data' / 'prepared'
DEFAULT_EVAL = HERE / 'data' / 'eval_cases.json'
WARN_STATUS = ('mẫu', 'lịch sử', 'chưa xác minh')
PENALTY_PREFIX = ('phạt tiền', 'phạt cảnh cáo', 'trừ điểm', 'tước quyền', 'tịch thu', 'phạt ')

# Questions whose answer is not in this corpus (used for no-source refusals).
OUT_OF_CORPUS_QUESTIONS = [
    'Thủ tục ly hôn đơn phương gồm những bước nào?',
    'Thuế thu nhập cá nhân đối với tiền lương được tính như thế nào?',
    'Điều kiện để thành lập công ty trách nhiệm hữu hạn một thành viên là gì?',
    'Mức phạt khi xây nhà không có giấy phép xây dựng là bao nhiêu?',
    'Người thừa kế theo pháp luật hàng thứ nhất gồm những ai?',
    'Thời hiệu khởi kiện tranh chấp hợp đồng mua bán là bao lâu?',
    'Thủ tục sang tên sổ đỏ khi mua bán đất cần giấy tờ gì?',
    'Mức đóng bảo hiểm y tế hộ gia đình năm nay là bao nhiêu?',
    'Có được đơn phương chấm dứt hợp đồng thuê nhà trước hạn không?',
    'Thủ tục đăng ký kết hôn với người nước ngoài như thế nào?',
    'Hàng xóm lấn chiếm đất thì tôi phải làm gì?',
    'Bị công ty sa thải trái luật thì được bồi thường thế nào?',
    'Điều kiện hưởng lương hưu là gì?',
    'Người nước ngoài có được mua nhà ở tại Việt Nam không?',
    'Thủ tục đổi giấy phép lái xe quốc tế ra sao?',
    'Quy định về thời gian thử việc tối đa là bao lâu?',
    'Bị lừa đảo chuyển tiền qua mạng thì trình báo ở đâu?',
    'Thủ tục khai sinh cho con cần những giấy tờ gì?',
]


def short_name(title: str) -> str:
    return title.split(' về ', 1)[0].strip()


def citation_for(doc: dict, chunk: dict) -> str:
    location = chunk['article_number']
    if not location.startswith('Đoạn'):
        location = f"Điều {location}" if location else 'Trích đoạn'
    if chunk['clause_number']:
        location += f", Khoản {chunk['clause_number']}"
    if chunk['point']:
        location += f", Điểm {chunk['point']}"
    return f"[Nguồn: {location}, {doc['title']}]"


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:] if text else text


def _clean(text: str) -> str:
    return text.strip().rstrip(';.,:').strip()


def chunk_parts(chunk: dict) -> dict:
    """Split a chunk into the header (Điều line), clause lead-in and own body, all verbatim."""
    lines = chunk['content'].split('\n')
    header = lines[0] if lines and lines[0].startswith('Điều ') else ''
    rest = lines[1:] if header else lines
    intro = ''
    if chunk['point'] and len(rest) >= 2 and re.match(r'^\d+\.\s', rest[0]):
        intro, body_lines = rest[0], rest[1:]
    else:
        body_lines = rest
    body = '\n'.join(body_lines).strip()
    core = re.sub(r'^(?:[a-zđ]\)|\d+\.)\s*', '', body_lines[0]).strip() if body_lines else ''
    return {'header': header, 'intro': intro, 'body': body, 'core': _clean(core)}


def location_phrase(chunk: dict) -> str:
    art = chunk['article_number']
    if art.startswith('Đoạn'):
        return _lower_first(art)
    parts = []
    if chunk['point']:
        parts.append(f"điểm {chunk['point']}")
    if chunk['clause_number']:
        parts.append(f"khoản {chunk['clause_number']}")
    if art:
        parts.append(f'Điều {art}')
    return ' '.join(parts)


def questions_for(doc: dict, chunk: dict, parts: dict) -> list[str]:
    name = short_name(doc['title'])
    loc = location_phrase(chunk)
    core = parts['core']
    core_lc = _lower_first(core)
    title_lc = _lower_first(chunk['article_title'] or '')
    words = core.split()
    snippet = core if len(words) <= 16 else ' '.join(words[:14]) + '…'
    intro_lc = re.sub(r'^\d+\.\s*', '', parts['intro']).lower()
    out: list[str] = []
    if chunk['article_number'].startswith('Đoạn'):
        out += [f'{chunk["article_number"]} của {name} nhận định gì?',
                f'Theo {name}, Tòa án nhận định thế nào ở {loc}?',
                f'Tóm tắt nội dung {loc} trong {doc["title"]}.']
        return out
    if not chunk['article_number']:
        out += [f'Căn cứ ban hành {name} gồm những văn bản nào?',
                f'Phần mở đầu của {name} nêu những gì?']
        return out
    if loc:
        out.append(f'Theo {loc} {name}, quy định cụ thể là gì?')
        out.append(f'{loc[:1].upper() + loc[1:]} {name} quy định thế nào?')
    if chunk['point'] and core:
        if intro_lc.startswith(PENALTY_PREFIX):
            out += [f'{core[:1].upper() + core[1:]} thì bị xử phạt thế nào theo {name}?',
                    f'Hành vi {core_lc} bị phạt bao nhiêu tiền?',
                    f'Tôi bị lập biên bản vì {core_lc}. Mức xử phạt theo {name} là bao nhiêu?']
        else:
            out += [f'Theo {name}, quy định về "{snippet}" là gì?',
                    f'Trong {name}, {title_lc} có nội dung nào liên quan đến {core_lc}?']
    elif core:
        out += [f'{name} quy định gì về {title_lc}?' if title_lc else f'{name} quy định gì về {snippet}?',
                f'Theo {name}, "{snippet}" được quy định như thế nào?']
        if 'thời hạn' in core.lower() or 'trong thời hạn' in core.lower():
            out.append(f'Thời hạn liên quan đến {title_lc} theo {name} là bao lâu?')
    return [q for q in dict.fromkeys(out) if q]


def section2(chunk: dict, parts: dict, citation: str) -> str:
    intro = _clean(re.sub(r'^\d+\.\s*', '', parts['intro']))
    core = parts['core']
    title = chunk['article_title']
    if chunk['article_number'].startswith('Đoạn'):
        return (f'Đây là nhận định của Tòa án trong án lệ, cần đọc nguyên văn trích đoạn ở mục 1 để áp dụng cho tình huống tương tự. {citation}\n\n'
                'Việc tình huống của bạn có tương tự án lệ hay không thì chưa đủ căn cứ để kết luận nếu thiếu dữ kiện.')
    if intro and core and intro.lower().startswith(PENALTY_PREFIX):
        return (f'Hành vi “{core}” thuộc nhóm hành vi tại khoản {chunk["clause_number"]} Điều {chunk["article_number"]}; '
                f'chế tài được quy định: “{intro}”. {citation}\n\n'
                'Các hình thức xử phạt bổ sung, trừ điểm hoặc tình tiết khác nằm ngoài trích đoạn này nên chưa đủ căn cứ để kết luận.')
    if intro and core:
        return (f'Trong phạm vi “{intro}”, nội dung áp dụng là: “{core}”. {citation}\n\n'
                'Việc áp dụng cho trường hợp cụ thể chưa đủ căn cứ để kết luận nếu thiếu dữ kiện.')
    if core:
        head = f'Điều {chunk["article_number"]} ({title})' if title else f'Điều {chunk["article_number"]}'
        return (f'{head} quy định: “{core}”. {citation}\n\n'
                'Ngoài nội dung trích dẫn, chưa đủ căn cứ để diễn giải thêm quyền lợi hoặc nghĩa vụ khác.')
    return f'Chưa đủ căn cứ để diễn giải ngoài nội dung trích dẫn ở mục 1.'


def section3(doc: dict) -> str:
    kind = doc['number']
    if 'NĐ-CP' in kind and ('giao thông' in doc['title'].lower()):
        return ('Xác định loại phương tiện, thời điểm và địa điểm vi phạm, đối chiếu biên bản với điểm, khoản được trích; '
                'nếu không đồng ý có thể giải trình hoặc khiếu nại quyết định xử phạt. '
                'Thủ tục, thời hạn cụ thể nằm ngoài trích đoạn nên chưa đủ căn cứ để hướng dẫn chi tiết.')
    if doc.get('document_type') == 'Án lệ':
        return ('Thu thập bản án, quyết định liên quan và tham khảo luật sư để đánh giá tính tương tự của vụ việc; '
                'các bước tố tụng cụ thể chưa đủ căn cứ để xác định từ trích đoạn này.')
    return ('Chuẩn bị giấy tờ chứng minh (hợp đồng, quyết định, chứng từ), đối chiếu văn bản gốc và tình trạng hiệu lực; '
            'có thể liên hệ cơ quan có thẩm quyền để được hướng dẫn. Thủ tục cụ thể chưa đủ căn cứ để xác định từ trích đoạn này.')


def build_answer(doc: dict, chunk: dict, citation: str) -> str:
    parts = chunk_parts(chunk)
    blocks = []
    if any(w in doc['effective_status'].lower() for w in WARN_STATUS):
        blocks.append(f'**Lưu ý:** Nguồn này được gắn nhãn “{doc["effective_status"]}”; chưa đủ căn cứ để kết luận quy định hiện hành. {citation}')
    # Put the exact citation before the extract. This makes it visible even if a
    # small model stops early, and teaches the model the runtime citation format.
    blocks.append(f'{SECTION_TITLES[0]}\n{citation}\n{chunk["content"]}')
    core = parts['core'] or parts['body']
    if parts['intro'] and core:
        intro = _clean(re.sub(r'^\d+\.\s*', '', parts['intro']))
        explanation = f'Nội dung trích đoạn nêu hành vi: “{core}”. Chế tài được ghi nguyên văn: “{intro}”.'
    elif core:
        explanation = f'Nội dung áp dụng được nêu trong trích đoạn: “{core}”.'
    else:
        explanation = 'Chưa đủ căn cứ để diễn giải ngoài nội dung được trích.'
    blocks.append(f'{SECTION_TITLES[1]}\n{citation}\n{explanation}')
    guidance = ('Cần đối chiếu tình tiết thực tế với văn bản gốc và tình trạng hiệu lực; các bước hoặc quyền lợi khác '
                'chưa đủ căn cứ để kết luận từ trích đoạn này.')
    blocks.append(f'{SECTION_TITLES[2]}\n{citation}\n{guidance}')
    return '\n\n'.join(blocks)


def load_corpus(raw_dir: Path) -> list[dict]:
    items = []
    for path in sorted(raw_dir.glob('*.json')):
        doc = json.loads(path.read_text(encoding='utf-8-sig'))
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        for chunk in legal_chunks(doc['content']):
            citation = citation_for(doc, chunk)
            items.append({
                'doc': doc, 'file': path.name, 'sha256': digest, 'chunk': chunk, 'citation': citation,
                'group_id': f"{doc['number']}:{chunk['article_number']}",
                'payload': source_payload(citation, chunk['content'], doc['effective_status'], doc.get('note', '')),
            })
    return items


def pick_distractors(rng: random.Random, item: dict, pool: list[dict], by_group: dict, k: int, char_budget: int) -> list[dict]:
    siblings = [x for x in by_group[item['group_id']] if x is not item]
    rng.shuffle(siblings)
    candidates = siblings[:min(k, max(0, k // 2 + rng.randint(0, 1)))]
    used_ids = {id(item), *(id(candidate) for candidate in candidates)}
    remaining = [candidate for candidate in pool if id(candidate) not in used_ids]
    candidates.extend(rng.sample(remaining, min(k - len(candidates), len(remaining))))
    chosen, used = [], 0
    for c in candidates[:k]:
        size = len(c['chunk']['content'])
        if used + size > char_budget:
            continue
        chosen.append(c)
        used += size
    return chosen


def make_record(rid: str, group: str, question: str, sources: list[dict], answer: str, kind: str, meta: dict) -> dict:
    return {
        'id': rid, 'group_id': group, 'kind': kind,
        'user_prompt': build_user_message(question, sources),
        'completion': answer, 'question': question, 'source': meta,
    }


def build_records(items: list[dict], split_of: dict, seed: int, variants_train: int, variants_valid: int,
                  abstain_rate: float, char_budget: int) -> list[dict]:
    rng = random.Random(seed)
    by_group: dict[str, list[dict]] = {}
    for it in items:
        by_group.setdefault(it['group_id'], []).append(it)
    pools = {split: [item for item in items if split_of[item['group_id']] == split] for split in ('train', 'validation')}
    group_pools = {split: {group: members for group, members in by_group.items() if split_of[group] == split}
                   for split in ('train', 'validation')}
    records = []
    for idx, item in enumerate(items):
        doc, chunk, citation = item['doc'], item['chunk'], item['citation']
        split = split_of[item['group_id']]
        # Distractors only come from the same split so validation passages never leak into train prompts.
        pool, group_pool = pools[split], group_pools[split]
        parts = chunk_parts(chunk)
        qs = questions_for(doc, chunk, parts)
        if not qs:
            continue
        rng.shuffle(qs)
        n_variants = variants_train if split == 'train' else variants_valid
        if split == 'train' and any(w in doc['effective_status'].lower() for w in WARN_STATUS):
            # Sample/historical sources are rare: use every phrasing so the model learns the warning paragraph.
            n_variants = max(n_variants, len(qs) * 2)
        meta = {'file': item['file'], 'sha256': item['sha256'], 'number': doc['number'], 'title': doc['title'],
                'url': doc['source_url'], 'effective_status': doc['effective_status'], 'article': chunk['article_number'],
                'clause': chunk['clause_number'], 'point': chunk['point'], 'citation': citation}
        answer = build_answer(doc, chunk, citation)
        for v, question in enumerate((qs * 4)[:n_variants]):
            k = rng.choice([0, 1, 2, 2, 3, 3])
            distractors = pick_distractors(rng, item, pool, group_pool, k, char_budget)
            sources = [d['payload'] for d in distractors] + [item['payload']]
            rng.shuffle(sources)
            if not valid_answer(answer, {s['citation'] for s in sources}):
                raise ValueError(f'Generated answer fails citation gate: {doc["number"]}:{chunk["position"]}')
            records.append(make_record(f"{doc['number']}:{chunk['position']}:q{v}", item['group_id'], question,
                                       sources, answer, 'grounded', meta))
        # Abstention: same question, but the gold passage is NOT among the sources.
        if rng.random() < abstain_rate:
            question = qs[-1]
            other_docs = [x for x in pool if x['doc']['number'] != doc['number']]
            k = rng.choice([0, 1, 2, 3])
            distractors = rng.sample(other_docs, min(k, len(other_docs))) if other_docs else []
            sources = [d['payload'] for d in distractors]
            assert valid_refusal(REFUSAL_ANSWER)
            records.append(make_record(f"{doc['number']}:{chunk['position']}:abstain", item['group_id'], question,
                                       sources, REFUSAL_ANSWER, 'abstain', {**meta, 'citation': None, 'gold_removed': citation}))
    return records


def out_of_corpus_records(items: list[dict], split_of: dict, seed: int, excluded_questions=()) -> list[dict]:
    rng = random.Random(seed + 7)
    excluded = {' '.join(q.casefold().split()) for q in excluded_questions}
    qs = [q for q in OUT_OF_CORPUS_QUESTIONS if ' '.join(q.casefold().split()) not in excluded]
    rng.shuffle(qs)
    cut = max(1, len(qs) // 5)
    rows = []
    for i, q in enumerate(qs):
        split = 'validation' if i < cut else 'train'
        pool = [x for x in items if split_of[x['group_id']] == split]
        for v in range(2):
            k = rng.choice([0, 1, 2])
            sources = [x['payload'] for x in rng.sample(pool, min(k, len(pool)))]
            rows.append(make_record(f'ooc:{i}:{v}', f'ooc:{i}', q, sources, REFUSAL_ANSWER, 'abstain_out_of_corpus',
                                    {'citation': None}))
            split_of[f'ooc:{i}'] = split
    return rows


def curated_records(curated_file: Path | None, raw_dir: Path) -> list[dict]:
    if not curated_file or not curated_file.is_file():
        return []
    docs = {}
    for p in sorted(raw_dir.glob('*.json')):
        d = json.loads(p.read_text(encoding='utf-8-sig'))
        docs[d['number']] = (p, d)
    rows = []
    for line_number, line in enumerate(curated_file.read_text(encoding='utf-8-sig').splitlines(), 1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        row = json.loads(line)
        required = ('question', 'answer', 'source_number', 'source_article', 'source_text', 'source_url', 'effective_status', 'reviewer', 'reviewed_at')
        missing = [key for key in required if not isinstance(row.get(key), str) or not row[key].strip()]
        if missing:
            raise ValueError(f'{curated_file}:{line_number}: missing fields {missing}')
        if row['source_number'] not in docs:
            raise ValueError(f'{curated_file}:{line_number}: source_number absent from raw corpus')
        path, doc = docs[row['source_number']]
        if row['source_url'] != doc['source_url'] or row['effective_status'] != doc['effective_status']:
            raise ValueError(f'{curated_file}:{line_number}: source URL/status must match the source JSON')
        if row['source_text'] not in doc['content']:
            raise ValueError(f'{curated_file}:{line_number}: source_text is not an exact substring of the source document')
        matching = [chunk for chunk in legal_chunks(doc['content'])
                    if chunk['article_number'] == row['source_article']
                    and (not row.get('source_clause') or chunk['clause_number'] == row['source_clause'])
                    and (not row.get('source_point') or chunk['point'] == row['source_point'])]
        if not any(row['source_text'] in chunk['content'] for chunk in matching):
            raise ValueError(f'{curated_file}:{line_number}: source_text does not belong to the cited article/clause/point')
        if row['source_text'] not in row['answer']:
            raise ValueError(f'{curated_file}:{line_number}: answer must preserve its verified source_text verbatim')
        chunk = {'article_number': row['source_article'], 'clause_number': row.get('source_clause', ''), 'point': row.get('source_point', '')}
        citation = citation_for(doc, chunk)
        answer = row['answer'] if citation in row['answer'] else f"{row['answer']}\n{citation}"
        sources = [source_payload(citation, row['source_text'], doc['effective_status'], doc.get('note', ''))]
        if not valid_answer(answer, {citation}):
            raise ValueError(f'{curated_file}:{line_number}: answer must have 3 sections and every paragraph cited (see answer_format.valid_answer)')
        rows.append(make_record(f"curated:{line_number}:{hashlib.sha256(line.encode()).hexdigest()[:10]}",
                                f"{doc['number']}:{row['source_article']}", row['question'], sources, answer, 'curated',
                                {'file': path.name, 'number': doc['number'], 'citation': citation, 'reviewer': row['reviewer'],
                                 'reviewed_at': row['reviewed_at'], 'curated_record_sha256': hashlib.sha256(line.encode()).hexdigest()}))
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--input-dir', type=Path, default=DEFAULT_RAW)
    parser.add_argument('--output-dir', type=Path, default=DEFAULT_OUT)
    parser.add_argument('--curated-file', type=Path, default=HERE / 'data' / 'curated_qa.jsonl')
    parser.add_argument('--eval-cases', type=Path, default=DEFAULT_EVAL)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--validation-fraction', type=float, default=0.2)
    parser.add_argument('--variants-train', type=int, default=2, help='Question phrasings per train passage')
    parser.add_argument('--variants-valid', type=int, default=1)
    parser.add_argument('--abstain-rate', type=float, default=0.18)
    parser.add_argument('--distractor-char-budget', type=int, default=1600)
    args = parser.parse_args()
    if not 0 < args.validation_fraction < 1 or not 0 <= args.abstain_rate <= 1:
        raise SystemExit('validation-fraction must be in (0,1) and abstain-rate in [0,1].')
    if min(args.variants_train, args.variants_valid) < 1 or args.distractor_char_budget < 0:
        raise SystemExit('Question variant counts must be positive and distractor budget nonnegative.')

    items = load_corpus(args.input_dir)
    if len(items) < 2:
        raise SystemExit('Cần ít nhất hai đoạn nguồn để tách train/validation; không tự tạo dữ liệu.')
    forced_valid = set()
    evaluation_questions = []
    if args.eval_cases.is_file():
        for case in json.loads(args.eval_cases.read_text(encoding='utf-8'))['cases']:
            evaluation_questions.append(case['question'])
            if case.get('source_number'):
                forced_valid.add(f"{case['source_number']}:{case['source_article']}")
    groups = sorted({it['group_id'] for it in items})
    rng = random.Random(args.seed)
    rng.shuffle(groups)
    target = max(1, round(len(groups) * args.validation_fraction))
    validation_groups = set(g for g in groups if g in forced_valid)
    doc_of = lambda g: g.rsplit(':', 1)[0]
    groups_per_doc = Counter(doc_of(g) for g in groups)
    for g in groups:
        if len(validation_groups) >= target:
            break
        held = sum(1 for x in validation_groups if doc_of(x) == doc_of(g))
        # Keep at least one article of every document in train (except when an eval case forces it out).
        if held + 1 >= groups_per_doc[doc_of(g)]:
            continue
        validation_groups.add(g)
    split_of = {g: ('validation' if g in validation_groups else 'train') for g in groups}

    records = build_records(items, split_of, args.seed, args.variants_train, args.variants_valid,
                            args.abstain_rate, args.distractor_char_budget)
    records += out_of_corpus_records(items, split_of, args.seed, evaluation_questions)
    curated = curated_records(args.curated_file, args.input_dir)
    for r in curated:
        split_of.setdefault(r['group_id'], 'train')
    records += curated

    train = [r for r in records if split_of[r['group_id']] == 'train']
    validation = [r for r in records if split_of[r['group_id']] == 'validation']
    random.Random(args.seed + 1).shuffle(train)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    def write_jsonl(name: str, rows: list[dict]) -> None:
        with (args.output_dir / name).open('w', encoding='utf-8', newline='\n') as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + '\n')

    write_jsonl('train.jsonl', train)
    write_jsonl('validation.jsonl', validation)
    report = {
        'created_at_utc': datetime.now(timezone.utc).isoformat(),
        'format_version': 5,
        'chunking_version': CHUNKING_VERSION,
        'citation_gate_version': CITATION_GATE_VERSION,
        'system_prompt_sha256': hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest(),
        'method': ('source-grounded extractive SFT; prompt = runtime RAG JSON {question, sources[]} with distractors; '
                   'each answer section begins with its exact allowed citation; legal text is quoted with whitespace normalized; '
                   'refusal examples cover missing in-corpus passages and out-of-corpus questions'),
        'seed': args.seed,
        'validation_fraction': args.validation_fraction,
        'split_unit': 'document number + article (no sibling chunks across splits); eval_cases groups forced to validation',
        'forced_validation_groups': sorted(forced_valid),
        'held_out_evaluation_questions': len(evaluation_questions),
        'passages_per_document': dict(Counter(it['file'] for it in items)),
        'train_examples': len(train),
        'validation_examples': len(validation),
        'train_sha256': hashlib.sha256((args.output_dir / 'train.jsonl').read_bytes()).hexdigest(),
        'validation_sha256': hashlib.sha256((args.output_dir / 'validation.jsonl').read_bytes()).hexdigest(),
        'train_kinds': dict(Counter(r['kind'] for r in train)),
        'validation_kinds': dict(Counter(r['kind'] for r in validation)),
        'curated_examples': len(curated),
        'train_groups': len({r['group_id'] for r in train}),
        'validation_groups': sorted(validation_groups),
        'limitations': [
            'Questions are generated from templates over the source text; they are not real user questions reviewed by lawyers.',
            'Section 2 quotes source content and section 3 gives only generic verification steps; the dataset does not teach legal reasoning.',
            'Add human-reviewed rows to training/data/curated_qa.jsonl to teach genuine legal reasoning.',
        ],
    }
    (args.output_dir / 'dataset_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k not in ('validation_groups',)}, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
