import json
import logging
from fastapi import APIRouter, Depends
from sse_starlette.sse import EventSourceResponse
from app.api.deps import SessionDep, get_generator
from app.schemas.chat import ChatQuery
from app.services.rag_service import stream_answer

router = APIRouter()

@router.post('/chat/stream')
async def chat(payload: ChatQuery, session: SessionDep, generator=Depends(get_generator)):
    async def events():
        try:
            async for event in stream_answer(session, payload.question, generator, payload.mode, payload.previous_questions, payload.as_of_date):
                yield event
        except Exception as exc:
            await session.rollback()
            logging.getLogger(__name__).error('Chat failed: %s', type(exc).__name__)
            yield {'event':'error','data':json.dumps({'message':'Không thể hoàn tất câu trả lời. Vui lòng thử lại.'},ensure_ascii=False)}
    return EventSourceResponse(events(), ping=15, send_timeout=30, headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})
