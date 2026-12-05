"""外部复核委派专用路由。

内部人员负责登记/回收委派、从原风险评估确认；外部复核员只在受托片段内
阅览、签字与交接。所有业务成败统一走 {ok, message}，越权访问不泄露记录存在性。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.schemas import (
    ActionResult,
    ConfirmPayload,
    DelegationPayload,
    HandoverPayload,
    LedgerResult,
    ScopeResult,
    SignPayload,
)
from app.services.external_review import ExternalReviewService

router = APIRouter(prefix="/api/external_review", tags=["外部复核委派"])
service = ExternalReviewService()


def _result(outcome: tuple[dict[str, Any] | None, str]) -> ActionResult:
    entry, message = outcome
    return ActionResult(ok=entry is not None, message=message, entry=entry)


# ----------------------------- 内部人员 ---------------------------------
@router.get("/ledger", response_model=LedgerResult)
def internal_ledger() -> LedgerResult:
    """内部台账：全量委派（含已回收与已采用签字），供工作台展示与核验。"""
    return LedgerResult(ok=True, message="ok", items=service.list_all())


@router.post("/delegations", response_model=ActionResult)
def create_delegation(payload: DelegationPayload) -> ActionResult:
    return _result(service.create_delegation(payload.values))


@router.post("/delegations/{delegation_id}/revoke", response_model=ActionResult)
def revoke_delegation(delegation_id: int) -> ActionResult:
    return _result(service.revoke_delegation(delegation_id))


@router.post("/delegations/{delegation_id}/confirm", response_model=ActionResult)
def confirm_evaluation(delegation_id: int, payload: ConfirmPayload) -> ActionResult:
    return _result(
        service.confirm_evaluation(
            delegation_id,
            payload.target_evaluation_no,
            payload.confirm_no,
            operator=payload.operator or "内部人员",
        )
    )


# ----------------------------- 外部复核员 --------------------------------
@router.get("/scope", response_model=ScopeResult)
def external_scope(reviewer: str = Query(..., min_length=1)) -> ScopeResult:
    items, message = service.external_scope(reviewer)
    return ScopeResult(ok=items is not None, message=message, items=items or [])


@router.get("/delegations/{delegation_id}", response_model=ActionResult)
def external_get(delegation_id: int, reviewer: str = Query(..., min_length=1)) -> ActionResult:
    return _result(service.external_get(delegation_id, reviewer))


@router.post("/delegations/{delegation_id}/sign", response_model=ActionResult)
def external_sign(delegation_id: int, payload: SignPayload) -> ActionResult:
    return _result(
        service.external_sign(
            delegation_id,
            payload.reviewer,
            payload.opinion,
            payload.request_no,
            contract_code=payload.contract_code,
            fragment_code=payload.fragment_code,
            fragment_version=payload.fragment_version,
            target_evaluation_no=payload.target_evaluation_no,
        )
    )


@router.post("/delegations/{delegation_id}/handover", response_model=ActionResult)
def external_handover(delegation_id: int, payload: HandoverPayload) -> ActionResult:
    return _result(
        service.external_handover(
            delegation_id, payload.reviewer, packet_no=payload.packet_no or ""
        )
    )
