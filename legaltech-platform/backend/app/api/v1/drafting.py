from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from app.schemas.drafting import DraftInput
from app.services.drafting_service import create_draft

router = APIRouter()

@router.post('/draft')
def draft(payload: DraftInput):
    return StreamingResponse(create_draft(payload),media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',headers={'Content-Disposition':'attachment; filename="don-khieu-nai.docx"'})
