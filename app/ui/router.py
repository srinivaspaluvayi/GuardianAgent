"""Simple HTML UI for evaluating actions, policies, and approvals (no JavaScript)."""
import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ReturnDocument

from app.db import APPROVALS_COLLECTION, POLICIES_COLLECTION, get_db
from app.models import Action
from app.pipeline import run_pipeline

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ui", tags=["ui"])

templates = Jinja2Templates(directory="app/ui/templates")


@router.get("/evaluate")
async def evaluate_form(request: Request):
    """Render empty form."""
    logger.debug("ui evaluate form")
    return templates.TemplateResponse(
        "evaluate.html",
        {
            "request": request,
            "result": None,
            "error": None,
            "action_id": "",
            "agent_id": "",
            "type": "",
            "resource": "",
            "payload": "{}",
        },
    )


@router.post("/evaluate")
async def evaluate_submit(
    request: Request,
    action_id: str = Form(...),
    agent_id: str = Form(...),
    type: str = Form(...),
    resource: str = Form(""),
    payload: str = Form("{}"),
    db=Depends(get_db),
):
    """Handle form submit: build Action in Python, run pipeline, render result."""
    try:
        payload_obj = json.loads(payload or "{}")
    except json.JSONDecodeError as e:
        logger.warning("ui evaluate invalid payload JSON: %s", e)
        return templates.TemplateResponse(
            "evaluate.html",
            {
                "request": request,
                "result": None,
                "error": f"Invalid JSON in payload: {e}",
                "action_id": action_id,
                "agent_id": agent_id,
                "type": type,
                "resource": resource,
                "payload": payload,
            },
        )

    action = Action(
        action_id=action_id,
        agent_id=agent_id,
        type=type,
        resource=resource or "",
        payload=payload_obj,
    )

    logger.info("ui evaluate submit action_id=%s", action_id)
    result = await run_pipeline(db, action)
    result_dict = result.model_dump(mode="json")
    logger.debug("ui evaluate result action_id=%s decision=%s", action_id, result.decision)

    return templates.TemplateResponse(
        "evaluate.html",
        {
            "request": request,
            "result": result_dict,
            "error": None,
            "action_id": action_id,
            "agent_id": agent_id,
            "type": type,
            "resource": resource,
            "payload": payload,
        },
    )


@router.get("/policies")
async def policies_form(request: Request, db=Depends(get_db)):
    """List existing policies and show create form."""
    logger.debug("ui policies list")
    cursor = db[POLICIES_COLLECTION].find({}).sort("_id", 1)
    docs = await cursor.to_list(length=None)
    policies: list[dict] = []
    for doc in docs:
        policies.append(
            {
                "id": str(doc.get("_id")),
                "name": doc.get("name", ""),
                "kind": doc.get("kind", ""),
                "version": doc.get("version", 1),
                "created_at": doc.get("created_at"),
            }
        )

    return templates.TemplateResponse(
        "policies.html",
        {
            "request": request,
            "policies": policies,
            "error": None,
            "name": "",
            "kind": "allowlist",
            "definition": '{\n  "rules": []\n}',
        },
    )


@router.post("/policies")
async def create_policy_form(
    request: Request,
    name: str = Form(...),
    kind: str = Form(...),
    definition: str = Form(...),
    db=Depends(get_db),
):
    """Create a new policy from the form."""
    try:
        definition_obj = json.loads(definition or "{}")
    except json.JSONDecodeError as e:
        logger.warning("ui create policy invalid definition JSON: %s", e)
        cursor = db[POLICIES_COLLECTION].find({}).sort("_id", 1)
        docs = await cursor.to_list(length=None)
        policies: list[dict] = []
        for doc in docs:
            policies.append(
                {
                    "id": str(doc.get("_id")),
                    "name": doc.get("name", ""),
                    "kind": doc.get("kind", ""),
                    "version": doc.get("version", 1),
                    "created_at": doc.get("created_at"),
                }
            )
        return templates.TemplateResponse(
            "policies.html",
            {
                "request": request,
                "policies": policies,
                "error": f"Invalid JSON in definition: {e}",
                "name": name,
                "kind": kind,
                "definition": definition,
            },
        )

    now = datetime.now(timezone.utc)
    doc = {
        "name": name,
        "kind": kind,
        "definition": definition_obj,
        "version": 1,
        "created_at": now,
    }
    await db[POLICIES_COLLECTION].insert_one(doc)
    logger.info("ui create_policy name=%s", name)

    return RedirectResponse(url="/ui/policies", status_code=303)


@router.get("/approvals")
async def approvals_page(
    request: Request,
    status: str | None = None,
    msg: str | None = None,
    db=Depends(get_db),
):
    """List approvals with optional status filter."""
    logger.debug("ui approvals list status=%s", status)
    query = {} if not status or status == "all" else {"status": status}
    cursor = db[APPROVALS_COLLECTION].find(query).sort("created_at", -1)
    docs = await cursor.to_list(length=None)
    approvals: list[dict] = []
    for doc in docs:
        approvals.append(
            {
                "id": str(doc.get("_id")),
                "action_id": doc.get("action_id", ""),
                "agent_id": doc.get("agent_id", ""),
                "action_type": doc.get("action_type", ""),
                "resource": doc.get("resource", ""),
                "status": doc.get("status", ""),
                "risk_score": doc.get("risk_score", 0.0),
                "reason": doc.get("reason", ""),
                "created_at": doc.get("created_at"),
                "resolved_at": doc.get("resolved_at"),
                "resolved_by": doc.get("resolved_by"),
            }
        )

    flash_message: str | None = None
    flash_kind = "info"
    if msg == "approved":
        flash_message = "Approval marked as approved."
        flash_kind = "success"
    elif msg == "denied":
        flash_message = "Approval marked as denied."
        flash_kind = "success"
    elif msg == "already_resolved":
        flash_message = "Approval was already resolved."
        flash_kind = "info"
    elif msg == "not_found":
        flash_message = "Approval not found."
        flash_kind = "error"

    return templates.TemplateResponse(
        "approvals.html",
        {
            "request": request,
            "approvals": approvals,
            "status": status or "pending",
            "flash_message": flash_message,
            "flash_kind": flash_kind,
        },
    )


@router.post("/approvals/{approval_id}/approve")
async def approve_approval(
    approval_id: str,
    db=Depends(get_db),
):
    """Mark an approval as approved."""
    try:
        oid = ObjectId(approval_id)
    except InvalidId:
        logger.debug("ui approve invalid approval_id=%s", approval_id)
        return RedirectResponse(url="/ui/approvals?msg=not_found", status_code=303)

    now = datetime.now(timezone.utc)
    doc = await db[APPROVALS_COLLECTION].find_one_and_update(
        {"_id": oid, "status": "pending"},
        {
            "$set": {
                "status": "approved",
                "resolved_at": now,
                "resolved_by": "ui",
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        existing = await db[APPROVALS_COLLECTION].find_one({"_id": oid})
        msg = "not_found" if existing is None else "already_resolved"
        logger.info("ui approve %s approval_id=%s", msg, approval_id)
        return RedirectResponse(url=f"/ui/approvals?msg={msg}", status_code=303)

    logger.info("ui approve success approval_id=%s", approval_id)
    return RedirectResponse(url="/ui/approvals?msg=approved", status_code=303)


@router.post("/approvals/{approval_id}/deny")
async def deny_approval(
    approval_id: str,
    db=Depends(get_db),
):
    """Mark an approval as denied."""
    try:
        oid = ObjectId(approval_id)
    except InvalidId:
        logger.debug("ui deny invalid approval_id=%s", approval_id)
        return RedirectResponse(url="/ui/approvals?msg=not_found", status_code=303)

    now = datetime.now(timezone.utc)
    doc = await db[APPROVALS_COLLECTION].find_one_and_update(
        {"_id": oid, "status": "pending"},
        {
            "$set": {
                "status": "denied",
                "resolved_at": now,
                "resolved_by": "ui",
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        existing = await db[APPROVALS_COLLECTION].find_one({"_id": oid})
        msg = "not_found" if existing is None else "already_resolved"
        logger.info("ui deny %s approval_id=%s", msg, approval_id)
        return RedirectResponse(url=f"/ui/approvals?msg={msg}", status_code=303)

    logger.info("ui deny success approval_id=%s", approval_id)
    return RedirectResponse(url="/ui/approvals?msg=denied", status_code=303)


