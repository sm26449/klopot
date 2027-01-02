# ADR-0007 — One active instance per database

Status: Accepted
Date: 2026-11-22

## Context

Klopot assumes one process (`docs/DEPLOY.md`): the rule engine, the delivery
worker, the breaker and the rate limiter are in memory. Until 1.4 nothing
enforced it. A second process on the same database — `--scale alertd=2`, a
`docker compose up` in the source checkout, a restored copy pointed at
production, a deploy that left the old container running — evaluates every
rule and sends every due delivery a second time; Telegram action polling
conflicts (409); escalations, digests and the Kurier watchdog double. The
rc.9 review reproduced such a collision. The 1.4 supervisor (ADR-0006)
already decides when components start, so it is the natural gate.

## Decision

1. The first process takes the MySQL named lock `klopot:active:<database>`
   (`GET_LOCK(name, 0)`) on a **dedicated connection** and is the active
   instance (`app/core/instance_lock.py`). The lock belongs to that
   connection: MySQL releases it when the process dies or the connection
   drops; shutdown releases it last.
2. Every component with an effect outside the process starts only on the
   active instance: the essential ones (inputs, engine, scheduler, delivery)
   and, as non-essential components of the supervisor, Telegram actions,
   provider lifecycle, Kurier watchdog, retention, escalation and digest.
   Per-process work (activity writer, breaker publisher) runs everywhere.
3. Without the lock an instance is a **standby**: API and admin UI only;
   health `instance: down` (`instance_standby`, the holder's connection id),
   readiness 503. It refuses changes that the active instance would have to
   reload into memory — inputs, variables, rules, config import, packs, an
   incident's manual resolve — with 503 `instance_standby`: written there,
   they were reloaded (and input adapters started) on the standby while the
   active instance kept the old configuration (independent review 2026-11-22,
   CW-01). Reads, acknowledgements, snoozes, templates, channels and keys
   stay open: those are read from the database when used. The supervisor retries the lock every 15 s and starts the
   components when it gets it.
4. The active instance verifies the lock every 15 s (which also keeps the
   connection from idling out). Connection lost and lock still free (MySQL
   restarted): it takes it again. Held by another: it stands down — ends
   itself (`ALERTD_EXIT_ON_COMPONENT_FAILURE`, default) or stops its
   components and becomes a standby.
5. SQLite: no lock; one process by construction.

## Consequences

- A second instance is harmless and visible (readiness 503, a `component`
  system event `instance standby`), and a hot standby is possible — for
  reads; configuration changes go to the active instance (point 3).
- `POST /v1/fire` on a standby still makes its inline first attempt; clients
  should talk to one instance. The reverse proxy can follow readiness.
- The lock name is per database, so two Klopots on two databases of one
  server do not collide; a renamed database is a new lock.
- **A guard with periodic detection, not strict fencing** (independent review
  2026-11-22, CW-02). The lock lives on its own connection; the work runs on
  others. When that connection is lost (killed, network), MySQL frees the
  lock at once and a standby may take it, while the old instance stays
  active until its next check (nominally 15 s, longer if the supervisor is
  waiting on a start or stop) — both may then evaluate and send. Deliveries
  are protected by the lease compare-and-set, idempotency keys and dedup
  claims; input polling, digests, rate limits and engine state are not. Strict
  exclusivity would need an epoch carried by every write and a stop of
  external effects on loss of ownership: not done, as a deliberate scope.
  Migrations run before the lock is taken, so the lock does not serialise
  two migrations either; run one instance during an upgrade.
- "Takes over within 15 s" is the nominal check interval, not a bound.
- One more connection per process is held for the process's lifetime —
  from an engine of its own without a pool, so it never takes a slot of
  `ALERTD_DATABASE_POOL_SIZE` (independent review 2026-11-22, CW-10).

## Alternatives

- **A lease row** (`cluster_lease` with a heartbeat) — works on any database,
  but a dead holder blocks takeover for a whole lease period and every
  heartbeat is a write; `GET_LOCK` is released by MySQL itself.
- **Refuse to start** (exit when the lock is taken) — simple, but a
  container in a restart loop is noise, and a standby that takes over is
  more useful.
- **Convention only** (as before) — what the rc.9 review showed to fail.
