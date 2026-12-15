from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import CurrentUser
from app.schemas.answer import AnswerRequest, AnswerResponse, ContextAnswerRequest
from app.services.answer_service import AnswerService

router = APIRouter()
answer_service = AnswerService()


def effective_clearance(user, requested: str | None) -> str:
    """Clearance comes from the authenticated user, never from the request body; a request may
    only LOWER it (e.g. to preview what a less-cleared colleague would see)."""
    from app.services import security as sec_labels
    user_level = sec_labels.normalize(getattr(user, "clearance_level", None))
    if requested and sec_labels.rank(requested) < sec_labels.rank(user_level):
        return sec_labels.normalize(requested)
    return user_level


@router.post("", response_model=AnswerResponse)
async def get_answer(
    req: AnswerRequest,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    req.classification_clearance = effective_clearance(current_user, req.classification_clearance)
    try:
        return await answer_service.generate_answer(
            db=db,
            req=req,
            current_user_email=current_user.email,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Answer generation error: {str(e)}")


@router.post("/context", response_model=AnswerResponse)
async def get_context_answer(
    req: ContextAnswerRequest,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    req.classification_clearance = effective_clearance(current_user, getattr(req, "classification_clearance", None))
    try:
        return await answer_service.generate_context_answer(
            db=db,
            req=req,
            current_user_email=current_user.email,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Context answer generation error: {str(e)}")

