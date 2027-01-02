"""API v1 router aggregation.

Each resource has its own module. They register an ``APIRouter``
which we include here. The parent router is mounted at ``/v1`` in
``app.main``.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from . import (
    activity,
    api_keys,
    audit,
    auth,
    channels,
    config,
    fire,
    health,
    incidents,
    inputs,
    log,
    meta,
    metrics,
    operations,
    packs,
    push,
    reports,
    rules,
    schedules,
    settings,
    setup,
    snooze,
    state,
    templates,
    variables,
)
from ._standby import refuse_on_standby

router = APIRouter()
# Routers whose changes are reloaded into this process's memory (inputs,
# variables, rules; import and packs write all of them): refused on a standby.
_ACTIVE_ONLY = [Depends(refuse_on_standby)]
router.include_router(health.router, tags=["health"])
router.include_router(auth.router, prefix="/auth", tags=["auth"])
router.include_router(metrics.router, tags=["metrics"])
router.include_router(operations.router, tags=["operations"])
router.include_router(reports.router, prefix="/reports", tags=["reports"])
router.include_router(state.router, tags=["state"])
router.include_router(fire.router, tags=["fire"])
router.include_router(log.router, tags=["log"])
router.include_router(incidents.router, prefix="/incidents", tags=["incidents"])
router.include_router(audit.router, tags=["audit"])
router.include_router(activity.router, prefix="/activity", tags=["activity"])
router.include_router(config.router, tags=["config"], dependencies=_ACTIVE_ONLY)
router.include_router(packs.router, prefix="/packs", tags=["packs"], dependencies=_ACTIVE_ONLY)
router.include_router(setup.router, prefix="/setup", tags=["setup"])
router.include_router(settings.router, tags=["settings"])
router.include_router(meta.router, tags=["meta"])
router.include_router(templates.router, prefix="/templates", tags=["templates"])
router.include_router(rules.router, prefix="/rules", tags=["rules"], dependencies=_ACTIVE_ONLY)
router.include_router(channels.router, prefix="/channels", tags=["channels"])
router.include_router(push.router, prefix="/push", tags=["push"])
router.include_router(api_keys.router, prefix="/api_keys", tags=["api_keys"])
router.include_router(inputs.router, prefix="/inputs", tags=["inputs"], dependencies=_ACTIVE_ONLY)
router.include_router(variables.router, prefix="/variables", tags=["variables"], dependencies=_ACTIVE_ONLY)
router.include_router(schedules.router, prefix="/schedules", tags=["schedules"])
router.include_router(snooze.router, prefix="/snooze", tags=["snooze"])

# All planned API modules are now live (F3: settings exposes effective
# env-sourced config read-only; meta serves UI form schemas).
