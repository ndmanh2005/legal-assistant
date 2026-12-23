import asyncio
import json
import logging
from uuid import uuid4

from app.core.config import settings
from app.core.prompts import SYSTEM_PROMPT
from app.core.answer_format import REFUSAL_ANSWER, build_user_message, source_payload, repair_verbatim_citations, valid_answer as _valid_answer, valid_refusal
from app.models.chat_history import ChatSession, ChatMessage
from app.services.retrieval import TOPIC_PHRASES, parse_legal_query, rerank_hits, retrieve_evidence, route_specialist
from app.services.finetuned_generator import FineTunedModelUnavailable
from app.services.embeddings import normalize

logger = logging.getLogger(__name__)

def fallback_answer(hits):
    intro = '**Chế độ trích nguồn — không sử dụng mô hình AI để sinh câu trả lời. Các kết quả cần được đối chiếu trước khi áp dụng.**\n\n'
    if not hits:
        return intro + '### 1. Căn cứ pháp lý trực tiếp\nChưa tìm thấy nguồn phù hợp trong bộ dữ liệu mẫu.\n\n### 2. Giải thích hành vi & xác định mức phạt / quyền lợi\nChưa đủ căn cứ để xác định mức phạt hoặc quyền lợi.\n\n### 3. Lời khuyên hoặc các bước tố tụng cần làm\nCần bổ sung văn bản còn hiệu lực và các dữ kiện cụ thể; bạn có thể dùng biểu mẫu bên cạnh để chuẩn bị bản nháp.'
    evidence = '\n\n'.join(f'> {h.chunk.content.replace(chr(10), chr(10)+"> ")}\n\n{h.citation}\n\n*{h.document.effective_status}. {h.document.note}*' for h in hits[:3])
    return intro + '### 1. Căn cứ pháp lý trực tiếp\n' + evidence + '\n\n### 2. Giải thích hành vi & xác định mức phạt / quyền lợi\nCác trích đoạn trên là kết quả tra cứu có liên quan, chưa đủ để kết luận áp dụng cho vụ việc. Cần xác định thời điểm, đối tượng và bản văn đang có hiệu lực.\n\n### 3. Lời khuyên hoặc các bước tố tụng cần làm\nChuẩn bị giấy tờ và mốc thời gian, mở thẻ nguồn để kiểm chứng. Với giao thông, bổ sung loại phương tiện và ngày vi phạm. Mẫu đơn bên cạnh là bản nháp để rà soát trước khi sử dụng.'


def valid_answer(answer, hits):
    return _valid_answer(answer, {h.citation for h in hits})


def _trace(node, description, status, specialist):
    return {
        'event': 'node_progress',
        'data': json.dumps({
            'node': node,
            'description': description,
            'status': status,
            'sub_agent': specialist,
        }, ensure_ascii=False),
    }


def conversation_query(question, previous_questions):
    """Carry a bounded user topic only for follow-ups without a topic of their own."""
    role, _ = route_specialist(question)
    if previous_questions and len(question.split()) <= 20:
        text = normalize(question)
        followup = text.startswith(('con ', 'vay ', 'the ', 'neu ', 'truong hop do', 'toi di ', 'xe may', 'o to', 'ngay '))
        history = normalize(' '.join(previous_questions))
        if not followup and any(phrase in text and phrase not in history for phrase in TOPIC_PHRASES):
            return question
        for index in range(len(previous_questions) - 1, -1, -1):
            previous_role, _ = route_specialist(previous_questions[index])
            if previous_role != 'general':
                if followup or role in ('general', previous_role):
                    return '\n'.join(previous_questions + ['Thông tin/câu hỏi bổ sung: ' + question])
                break
    return question


def clarification_question(question, as_of_date=None):
    """Ask for missing facts without making any legal claim or invoking the LLM."""
    text = normalize(question)
    if 'toc do' not in text or not any(word in text for word in ('phat', 'vi pham')):
        return None
    if any(word in text for word in ('dieu ', 'khoan ', 'theo nghi dinh', 'ban goc', 'lich su')):
        return None  # A source lookup is different from applying law to an incident.
    missing = []
    if not any(vehicle in text for vehicle in ('o to', 'oto', 'xe may', 'mo to', 'xe gan may', 'xe tai', 'xe khach')):
        missing.append('Bạn điều khiển loại phương tiện nào (ô tô, xe máy hoặc loại khác)?')
    import re
    from app.services.legal_query import incident_date
    if not as_of_date and not incident_date(question):
        missing.append('Vụ việc xảy ra vào ngày, tháng, năm nào?')
    if not re.search(r'\d+\s*km', text):
        missing.append('Tốc độ đo được và tốc độ cho phép tại đoạn đường là bao nhiêu?')
    if missing:
        return '**Cần bổ sung dữ kiện trước khi đối chiếu mức phạt. Hệ thống chưa đưa ra kết luận pháp lý và chưa gọi mô hình AI.**\n\n' + '\n\n'.join(f'- {item}' for item in missing)
    return None


async def stream_answer(session, question, generator, requested_mode=None, previous_questions=None, as_of_date=None):
    session_id = str(uuid4())
    mode = requested_mode or ('sources' if settings.llm_provider == 'demo' else 'finetuned')

    yield _trace('input_guardrail', 'Kiểm tra yêu cầu và khởi tạo lượt hỏi', 'running', '—')
    query = conversation_query(question.strip(), previous_questions or [])
    yield _trace('input_guardrail', 'Yêu cầu hợp lệ', 'completed', '—')

    role, specialist = route_specialist(query)
    yield _trace('supervisor_router', f'Điều phối tới {specialist}', 'completed', role)
    yield {
        'event': 'meta',
        'data': json.dumps({
            'session_id': session_id,
            'mode': mode,
            'specialist': specialist,
            'retrieval': 'Đang chuẩn bị truy xuất',
        }, ensure_ascii=False),
    }

    clarification = clarification_question(query, as_of_date)
    if clarification:
        yield _trace('input_guardrail', 'Cần bổ sung dữ kiện vụ việc', 'completed', role)
        yield {'event': 'citations', 'data': json.dumps({'citations': []})}
        yield {'event': 'token', 'data': json.dumps({'text': clarification}, ensure_ascii=False)}
        yield {'event': 'done', 'data': json.dumps({'session_id': session_id, 'specialist': specialist, 'clarification_required': True}, ensure_ascii=False)}
        return

    yield _trace('query_parser', 'Chuẩn hóa câu hỏi và mở rộng từ khóa tra cứu', 'running', role)
    yield _trace('query_parser', 'Đã tạo truy vấn tra cứu pháp luật', 'completed', role)

    yield _trace('hybrid_retrieval', 'Tìm kiếm từ khóa và vector, hợp nhất thứ hạng RRF', 'running', role)
    evidence = await retrieve_evidence(session, query, as_of_date=as_of_date)
    result, hits = evidence.result, evidence.hits
    if evidence.rewritten:
        yield _trace('query_rewrite', 'Đã thử thêm từ khóa vì chưa có nguồn qua bước chấm liên quan', 'completed', role)
    yield _trace('hybrid_retrieval', f'Truy xuất được {len(result.results)} trích đoạn', 'completed', role)
    yield _trace('document_grader', 'Đã đánh giá mức liên quan theo câu hỏi gốc', 'completed', role)
    yield _trace('reranking', f'Chọn {len(hits)} trích đoạn làm căn cứ', 'completed', role)

    yield {
        'event': 'meta',
        'data': json.dumps({
            'session_id': session_id,
            'mode': mode,
            'specialist': specialist,
            'retrieval': result.mode,
            'warning': result.warning,
            'as_of_date': result.as_of_date.isoformat() if result.as_of_date else None,
        }, ensure_ascii=False),
    }

    # Retrieved sources remain available even when a generated answer is blocked.
    yield {'event': 'sources', 'data': json.dumps({'sources': [h.model_dump(mode='json') for h in hits]}, ensure_ascii=False)}
    # SearchHit contains snapshots, so release the read transaction before slow inference.
    await session.rollback()
    answer = ''
    if mode == 'sources':
        answer = fallback_answer(hits)
    elif not hits:
        answer = '**Chưa tìm được căn cứ trong kho dữ liệu; hệ thống chưa gọi mô hình AI.**\n\n' + REFUSAL_ANSWER
    elif generator:
        yield _trace('generator', 'Mô hình LoRA của dự án đang soạn câu trả lời từ nguồn truy xuất', 'running', role)
        try:
            context = [source_payload(h.citation, h.chunk.content, h.document.effective_status, h.document.note) for h in hits]
            candidate = await generator.complete([
                {'role': 'system', 'content': SYSTEM_PROMPT},
                {'role': 'user', 'content': build_user_message(query, context)},
            ])
            yield _trace('generator', 'Mô hình đã tạo bản nháp', 'completed', role)
            yield _trace('audit_generation', 'Kiểm tra định dạng và citation với nguồn truy xuất', 'running', role)
            candidate, repaired = repair_verbatim_citations(candidate, context)
            if valid_answer(candidate, hits):
                answer = '**Mô hình LoRA của đồ án · RAG truy xuất căn cứ. Dữ liệu mẫu; cần kiểm tra hiệu lực.**\n\n' + candidate
                if repaired:
                    yield _trace('citation_alignment', f'Đã gắn nguồn cho {repaired} đoạn khớp nguyên văn với trích đoạn truy xuất', 'completed', role)
            elif valid_refusal(candidate):
                answer = '**Mô hình LoRA của đồ án · các trích đoạn truy xuất không đủ căn cứ.**\n\n' + candidate
            else:
                yield _trace('audit_generation', 'Bản nháp không đạt kiểm tra citation; đã chặn phát hành', 'blocked', role)
                yield {'event': 'error', 'data': json.dumps({'message': 'Câu trả lời chưa đạt kiểm tra trích dẫn nên chưa được phát hành. Bạn có thể tra cứu các nguồn hoặc thử câu hỏi cụ thể hơn.'}, ensure_ascii=False)}
                return
            yield _trace('audit_generation', 'Citation khớp với nguồn trong phiên truy xuất', 'completed', role)
        except Exception as exc:
            logger.error('Fine-tuned project model unavailable (%s).', type(exc).__name__)
            yield _trace('generator', 'Không thể tạo câu trả lời từ adapter LoRA', 'blocked', role)
            message = str(exc) if isinstance(exc, FineTunedModelUnavailable) else 'Không thể tạo câu trả lời từ mô hình local. Bạn có thể mở các trích đoạn nguồn bên dưới.'
            yield {'event': 'error', 'data': json.dumps({'message': message}, ensure_ascii=False)}
            return
    else:
        yield _trace('generator', 'Adapter LoRA chưa sẵn sàng', 'blocked', role)
        yield {'event': 'error', 'data': json.dumps({'message': 'LLM_PROVIDER=finetuned nhưng bộ sinh LoRA chưa được khởi tạo.'}, ensure_ascii=False)}
        return

    yield _trace('output_guardrail', 'Giữ citation gắn với đúng trích đoạn được phát', 'completed', role)
    used_hits = [h for h in hits if h.citation in answer]
    yield {'event': 'citations', 'data': json.dumps({'citations': [h.model_dump(mode='json') for h in used_hits]}, ensure_ascii=False)}
    for i in range(0, len(answer), 80):
        yield {'event': 'token', 'data': json.dumps({'text': answer[i:i + 80]}, ensure_ascii=False)}
        await asyncio.sleep(.005)
    if settings.chat_store_history:
        session.add(ChatSession(id=session_id))
        await session.flush()
        session.add_all([
            ChatMessage(id=str(uuid4()), session_id=session_id, role='user', content=question),
            ChatMessage(id=str(uuid4()), session_id=session_id, role='assistant', content=answer, citations=[h.model_dump(mode='json') for h in used_hits]),
        ])
        await session.commit()
    yield {'event': 'done', 'data': json.dumps({'session_id': session_id, 'specialist': specialist}, ensure_ascii=False)}
