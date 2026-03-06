"""Evaluate action: policy engine + LLM (if unknown) + approval/rewrite."""
import logging

from fastapi import APIRouter, Depends

from app.db import get_db
from app.models import Action, EvaluateResponse
from app.pipeline import run_pipeline

logger = logging.getLogger(__name__)
router = APIRouter(tags=["decide"])


@router.post("/evaluate", response_model=EvaluateResponse)
async def evaluate_action_endpoint(
    action: Action,
    db=Depends(get_db),
):
    """Full pipeline: policy -> LLM if unknown -> decision. Uses shared run_pipeline."""
    logger.info("evaluate request action_id=%s agent_id=%s type=%s", action.action_id, action.agent_id, action.type)
    result = await run_pipeline(db, action)
    logger.info("evaluate result action_id=%s decision=%s", action.action_id, result.decision)
    return result
