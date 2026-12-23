from typing import Annotated
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_session
from app.services.finetuned_generator import get_default_generator

SessionDep = Annotated[AsyncSession, Depends(get_session)]

async def get_generator():
    yield get_default_generator()
