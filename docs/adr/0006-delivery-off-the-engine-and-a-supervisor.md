# ADR-0006 — Delivery off the rule engine's path, and a supervisor

Status: Accepted
Date: 2026-11-22

## Context

The production week audit of 1.3.0-rc.11 (2026-11-21) and the owner's
reliability plan asked two things before any new integration: that a slow
channel cannot hold up alerting, and that the service recovers from a failed
or stuck component on its own.

- **Delivery.** The engine evaluated rules one after another and made each
  plain rule fire's first attempt inline, bounded only by the 45 s
  first-attempt budget (`dispatcher.py`, `outbox.FIRST_ATTEMPT_BUDGET_SEC`).
  One hanging provider (Kurier, Telegram) delayed every other rule for that
  long. The delivery worker polled every 10 s and sent one row after another,
  so a slow SMS also delayed the Telegram message queued behind it. Incident
  notices already took another path — `background_only`: commit the rows, let
  the worker send — in production since 1.0.
- **Recovery.** Each component was started once by the lifespan in a
  `try/except` that only logged. A database error at boot left the service
  without its rule engine for good; a dead task stayed dead; a stuck engine
  was reported `degraded` and never recovered. Docker restarts a container
  whose process exits, not one that is unhealthy.

## Decision

1. **The engine never waits for a send.** Plain rule fires and the
   `rule_auto_disabled` alert use the existing `background_only` path. The
   dispatcher still decides everything synchronously — gating, dedup, the log
   row, the rows to send — and commits it; then it wakes the worker
   (`DeliveryWorker.wake`). `POST /v1/fire` and the admin UI's test buttons
   keep their inline first attempt: their callers read its outcome.
2. **The worker sends in one lane per channel** (at most `MAX_LANES` = 8 at
   once, a session each; one at a time on SQLite): channels in parallel, one
   channel's rows in due order (`next_attempt_at`), so a "resolved" written
   after its "firing" is not sent before it while both are due. This is not a
   strict FIFO per episode: a "firing" waiting for a retry (backoff) or held
   by another lane's lease is skipped, and the "resolved" behind it may go
   first; incident policy may also cancel a "firing" never sent. Blocking a
   channel behind one retry would delay every later alert instead (independent
   review 2026-11-22).
   The poll every 10 s stays as the safety net. Double sends stay prevented by
   the same mechanisms as before: the lease compare-and-set per row, the
   idempotency key, the success CAS.
3. **"Due now" is stored truncated to the second**: MySQL `DATETIME` rounds,
   and a row stored 0.5 s in the future is skipped by the woken worker.
4. **A supervisor** (`app/core/supervisor.py`) starts the input manager, rule
   engine, scheduler and delivery worker, retries a failed start (1 s → 60 s,
   for 10 min), restarts a dead task, and restarts the engine when its loop has
   not come round for 300 s — at most 5 restarts per component in 30 min.
   Past that it gives the component up; with `ALERTD_EXIT_ON_COMPONENT_FAILURE`
   (default `true`) the process ends itself with SIGTERM — a clean shutdown,
   after which gunicorn boots a fresh worker. Every step is a `component`
   system event and counted in `alertd_component_restarts_total`.

## Consequences

- Rule evaluation is independent of provider latency; the A4 operations report
  and Prometheus show delivery times per channel instead.
- A rule fire's log row has no `dispatch_latency_ms`; attempt durations are in
  `delivery_attempts`. Between commit and send (milliseconds) the row is
  `pending`; the engine's throttle bookkeeping is unaffected (it only reads
  `dispatched` / `suppressed_reason`).
- Lanes of one notification settle its siblings from separate sessions; the
  existing rollup repair (`DeliveryWorker.repair_rollups`) closes that race on
  the same tick.
- The supervisor keeps in-memory state (history functions, breaker, rate
  limiter) across a component restart; only a give-up costs a process restart.
- A new setting must reach the container: the runtime directory's copy of
  `docker-compose.yml` has to be refreshed at the 1.4 deploy.

## Alternatives

- **Everything through the worker, `/v1/fire` included** — one send path, but
  `/v1/fire` would always answer `pending`: a breaking change for integrations
  and the UI's test buttons.
- **A task per fire, spawned by the engine** — least code, but the rule's
  in-memory state (throttle marks, streaks) would be updated concurrently with
  the next tick: races.
- **Fail fast only** (exit on any component failure, let Docker restart) —
  simple, but loses in-memory state and the API for every transient error, and
  does not cover a stuck engine.
- **An external autoheal container** — needs `docker.sock` (root on the host),
  is not part of the product, and an unhealthy check would also drop the
  container from the reverse proxy.
