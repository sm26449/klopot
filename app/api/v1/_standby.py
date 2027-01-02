"""Refuse configuration changes on a standby instance (independent review
2026-11-22, CW-01).

A standby runs no background component; the active instance loaded its
inputs, variables and rules into memory and only reloads them when a change
is made *through itself*. A change sent to a standby was written to the
database, then reloaded — and started — on the standby (input adapters
polling, subscribing) while the active instance kept the old configuration.
Such a change is refused with 503 ``instance_standby`` instead: send it to
the active instance. Reads stay open.
"""
from __future__ import annotations

from fastapi import HTTPException, Request, status

from ...core.instance_lock import standby_detail

_READS = frozenset({"GET", "HEAD", "OPTIONS"})


async def refuse_on_standby(request: Request) -> None:
    if request.method in _READS:
        return
    detail = standby_detail()
    if detail is None:
        return
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={"code": "instance_standby",
                "message": f"This instance is a standby ({detail}); "
                           "send configuration changes to the active instance."},
    )
