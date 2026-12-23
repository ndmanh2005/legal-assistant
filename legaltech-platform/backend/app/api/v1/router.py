from fastapi import APIRouter
from app.api.v1 import search, documents, chat, drafting

router = APIRouter(prefix='/api/v1')
for module in (search, documents, chat, drafting):
    router.include_router(module.router)
