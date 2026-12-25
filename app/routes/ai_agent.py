"""Admin-only API router for the tool-calling AI Store Analyst."""
import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from db_ai_agent import (
    add_store_rule,
    delete_conversation,
    delete_store_rule,
    get_conversation,
    get_conversation_messages,
    list_conversations,
    list_growth_experiments,
    list_proposals,
    list_store_rules,
)
from services.ai_actions import approve_and_execute_proposal, reject_proposal
from services.ai_agent import get_ai_config, run_ai_analyst_turn
from services.ai_security import run_security_audit


class AiChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    conversation_id: Optional[int] = None


class AiRuleCreate(BaseModel):
    rule_text: str = Field(..., min_length=2, max_length=300)


def build_ai_agent_router(get_current_admin, check_rate_limit) -> APIRouter:
    r = APIRouter(prefix="/api/admin/ai", tags=["ai-analyst"])

    @r.get("/status")
    def ai_status(admin: dict = Depends(get_current_admin)):
        cfg = get_ai_config()
        rules = list_store_rules(limit=100)
        return {
            "configured": cfg["configured"],
            "model": cfg["model"],
            "tools": cfg["tools"],
            "rules_count": len(rules),
        }

    @r.post("/chat")
    async def ai_chat(body: AiChatRequest, request: Request, admin: dict = Depends(get_current_admin)):
        check_rate_limit(request, limit=30, window=60, scope="admin-ai-chat")
        try:
            return await asyncio.to_thread(run_ai_analyst_turn, body.message, body.conversation_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc))

    @r.get("/conversations")
    def ai_conversations(limit: int = 30, admin: dict = Depends(get_current_admin)):
        return list_conversations(limit=limit)

    @r.get("/conversations/{conv_id}")
    def ai_conversation_detail(conv_id: int, admin: dict = Depends(get_current_admin)):
        conv = get_conversation(conv_id)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return {
            "conversation": conv,
            "messages": get_conversation_messages(conv_id, limit=80),
        }

    @r.delete("/conversations/{conv_id}")
    def ai_conversation_delete(conv_id: int, admin: dict = Depends(get_current_admin)):
        if not delete_conversation(conv_id):
            raise HTTPException(status_code=404, detail="Conversation not found")
        return {"deleted": True, "id": conv_id}

    @r.get("/rules")
    def ai_rules_list(admin: dict = Depends(get_current_admin)):
        return list_store_rules(limit=100)

    @r.post("/rules")
    def ai_rules_add(body: AiRuleCreate, admin: dict = Depends(get_current_admin)):
        try:
            return add_store_rule(body.rule_text)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @r.delete("/rules/{rule_id}")
    def ai_rules_delete(rule_id: int, admin: dict = Depends(get_current_admin)):
        if not delete_store_rule(rule_id):
            raise HTTPException(status_code=404, detail="Rule not found")
        return {"deleted": True, "id": rule_id}

    @r.get("/proposals")
    def ai_proposals_list(status: Optional[str] = None, limit: int = 30, admin: dict = Depends(get_current_admin)):
        return list_proposals(status=status, limit=limit)

    @r.post("/proposals/{proposal_id}/approve")
    async def ai_proposal_approve(proposal_id: int, admin: dict = Depends(get_current_admin)):
        res = await asyncio.to_thread(approve_and_execute_proposal, proposal_id)
        if not res.get("ok"):
            raise HTTPException(status_code=400, detail=res.get("error", "Could not approve proposal"))
        return res

    @r.post("/proposals/{proposal_id}/reject")
    async def ai_proposal_reject(proposal_id: int, admin: dict = Depends(get_current_admin)):
        res = await asyncio.to_thread(reject_proposal, proposal_id)
        if not res.get("ok"):
            raise HTTPException(status_code=400, detail=res.get("error", "Could not reject proposal"))
        return res

    @r.get("/security-audit")
    async def ai_security_audit(admin: dict = Depends(get_current_admin)):
        return await asyncio.to_thread(run_security_audit)

    @r.get("/experiments")
    def ai_experiments_list(limit: int = 30, admin: dict = Depends(get_current_admin)):
        return list_growth_experiments(limit=limit)

    return r
