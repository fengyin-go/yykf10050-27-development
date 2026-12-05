"""违约金核定流程接口：条款登记、起算审批、金额解释与人工复核签核。

路由层只做参数接收与结果包装，业务判断全部在 penalty_flow 领域服务内。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services import penalty_flow as flow

router = APIRouter(prefix="/api/penalty-workflow", tags=["违约金核定流程"])


class ValuesPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


def _pack(result: tuple[dict[str, Any] | None, str]) -> ActionResult:
    entry, message = result
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/clauses", response_model=ActionResult)
def register_clause(payload: ValuesPayload) -> ActionResult:
    return _pack(flow.register_clause(payload.values))


@router.post("/approvals", response_model=ActionResult)
def submit_approval(payload: ValuesPayload) -> ActionResult:
    return _pack(flow.submit_approval(payload.values))


@router.post("/approvals/{approval_id}/decide", response_model=ActionResult)
def decide_approval(approval_id: int, payload: ValuesPayload) -> ActionResult:
    approve = bool(payload.values.get("approve", True))
    return _pack(flow.decide_approval(approval_id, approve))


@router.post("/conclusions", response_model=ActionResult)
def create_conclusion(payload: ValuesPayload) -> ActionResult:
    return _pack(flow.create_conclusion(payload.values))


@router.post("/conclusions/{conclusion_id}/estimate", response_model=ActionResult)
def estimate(conclusion_id: int, payload: ValuesPayload) -> ActionResult:
    return _pack(flow.estimate_amount(conclusion_id, payload.values))


@router.post("/conclusions/{conclusion_id}/check", response_model=ActionResult)
def check_expected(conclusion_id: int, payload: ValuesPayload) -> ActionResult:
    return _pack(flow.check_expected(conclusion_id, payload.values))


@router.post("/conclusions/{conclusion_id}/sign", response_model=ActionResult)
def sign(conclusion_id: int) -> ActionResult:
    return _pack(flow.sign_amount(conclusion_id))


@router.post("/conclusions/{conclusion_id}/hold", response_model=ActionResult)
def hold(conclusion_id: int, payload: ValuesPayload) -> ActionResult:
    return _pack(flow.hold_amount(conclusion_id, payload.values))


@router.post("/conclusions/{conclusion_id}/resume", response_model=ActionResult)
def resume(conclusion_id: int) -> ActionResult:
    return _pack(flow.resume_amount(conclusion_id))


@router.post("/conclusions/{conclusion_id}/supplement", response_model=ActionResult)
def supplement(conclusion_id: int, payload: ValuesPayload) -> ActionResult:
    return _pack(flow.supplement_explanation(conclusion_id, payload.values))


@router.get("/conclusions/{conclusion_id}/trace")
def trace(conclusion_id: int) -> dict[str, Any]:
    detail = flow.trace_conclusion(conclusion_id)
    if detail is None:
        return {"ok": False, "message": f"金额结论 {conclusion_id} 不存在或已归档", "detail": None}
    return {"ok": True, "message": "回查成功", "detail": detail}


@router.get("/clauses/{clause_code}/settled")
def settled(clause_code: str, subject: str | None = None) -> dict[str, Any]:
    items = flow.settled_amounts(clause_code, subject)
    return {"ok": True, "message": "仅返回已签核结算，暂缓与待签主体不在其中", "items": items}
