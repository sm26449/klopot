"""``GET /v1/reports/operations`` — the operations report (docs/API.md)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ...auth import Actor, require_scope
from ...db import get_session
from ...schemas.reports import OperationsReport
from ...services.ops_report import build_report

router = APIRouter()


@router.get(
    "/operations", response_model=OperationsReport,
    summary="What should have alerted, what was sent, what stayed undelivered",
    description=(
        "Over the last `days` days: rule firing transitions and whether each left a notification "
        "row; notifications and per-channel deliveries and attempts; failed deliveries, input "
        "outages and rules without data. Read-only; lists are capped at 50 items, counts are not."
    ),
)
async def operations_report(
    days: int = Query(7, ge=1, le=90, description="Window length, ending now."),
    session: AsyncSession = Depends(get_session),
    actor: Actor = Depends(require_scope("read")),
) -> OperationsReport:
    return await build_report(session, days)
