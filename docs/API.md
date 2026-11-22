# alertd — API Reference

**Languages:** **English** · [Română](API.ro.md) ·
[← Back to README](../README.md)

Everything in alertd is driven by this HTTP API. Every running instance
serves the live reference: **API reference** in the admin UI (each endpoint
with its required scope and a curl example), **Swagger UI** at **`/docs`**,
ReDoc at `/redoc` and the raw schema at **`/openapi.json`** (each operation
carries `x-required-scope`). On a production/TLS deploy these are served only
to a logged-in admin session or a request with a valid `X-API-Key`
(`ALERTD_DOCS_ENABLED=true` makes them public). This document is the
hand-written companion with concepts and examples.

- **Base URL:** `http(s)://<host>:5090` (behind a reverse proxy in
  production, e.g. `https://alerts.example.com`).
- **Versioning:** every route is under **`/v1`**. Breaking changes go to
  `/v2`.
- **Content type:** JSON, except config import/export (YAML).

---

## Authentication

Two mechanisms, both resolving to an **actor** with a set of **scopes**:

### 1. API key (machine-to-machine)

Send the key in the `X-API-Key` header. This is what scripts, Node-RED,
and other services use.

```bash
curl -H "X-API-Key: alertd_xxxxxxxxxxxxxxxxxxxxxxxxxxxx" \
     https://host/v1/log?limit=5
```

Keys are created via [`POST /v1/api_keys`](#api-keys) (admin scope) and
returned **once** in plaintext. Store them as a secret. Keys can carry
an `expires_at` and be disabled/rotated; revocation takes effect
immediately.

### 2. Browser session (admin UI)

The admin UI at `/admin` logs in with `POST /v1/auth/login`
(username + password), which sets an `alertd_session` cookie and an
`alertd_csrf` cookie. **Unsafe methods** (POST/PATCH/PUT/DELETE) from a
cookie session require the CSRF token echoed back in the
`X-CSRF-Token` header. API-key callers don't need CSRF.

### Scopes

| Scope   | Grants |
|---------|--------|
| `read`  | Read endpoints (log, state, config export, lists) |
| `fire`  | `POST /v1/fire` |
| `ack`   | `POST /v1/log/{id}/ack`, `POST /v1/incidents/{id}/ack` / `resolve`, `POST /v1/snooze`, `DELETE /v1/snooze/{id}` |
| `admin` | Everything (implies all other scopes) |

Scopes are additive on a key (e.g. `["fire", "read", "ack"]`). `admin`
implies every scope. A few reads are admin-only (`GET /v1/api_keys`,
`GET /v1/config/export`, `GET /v1/activity/requests/{id}`); the exact scope
of every operation is its `x-required-scope` in `/openapi.json`. A `401` means "not authenticated"; a `403` means
"authenticated but missing the required scope". Wrong keys are bounded: after 5 of them within a minute from
one address the next ones get `429` with `Retry-After: 60` (a key that already verified keeps working), and a
`503` with `Retry-After: 1` means too many keys are waiting to be verified — retry.

---

## Error model

Errors are JSON. Handled errors use FastAPI's `detail`; a structured
error carries a `code`/`message`. Unexpected server errors return a
generic body plus an `X-Trace-Id` header for correlation (no internal
details are leaked); the `X-Trace-Id` you sent is used when it is a token of
up to 40 letters, digits, `-` or `_`, else Klopot mints one. A `409` says
what happened in plain words (a duplicate name or key, or something missing
or still in use) — the database's own message goes to the log; treat
`detail` as text for people, not as a contract. A `422` lists where each problem is (`loc`, `msg`,
`type`) and never echoes the rejected value.

```json
{ "detail": "Variable not found: disk.used_pct" }
```
```json
{ "detail": { "code": "INVALID_CREDENTIALS", "message": "Invalid username or password" } }
```

Validation errors (`422`) list the offending fields:

```json
{ "detail": [ { "loc": ["body", "type"], "msg": "Field required", "type": "missing" } ] }
```

## Conventions

- **Pagination:** list endpoints take `skip` (offset) and `limit`
  (default 50 — 100 for `/v1/variables` — max 500) and return `{ "items": [...], "total": N,
  "limit": L, "offset": O }`.
- **Timestamps:** ISO-8601 UTC.
- **Identifiers across config:** names/types (strings), not DB ids, so a
  config pack is portable between deployments.

---

## Health & version

```bash
curl https://host/v1/health      # service + DB + MQTT + per-channel/input
curl https://host/v1/health/ready   # same body; 503 when an essential component is down
curl https://host/v1/version     # version string only, no infra probes
```

`/v1/health` (public) always answers 200 with an overall `status` (`ok` /
`degraded` / `down`). Anyone gets the status; a caller with `read` (an API
key with `read`, or a signed-in user) also gets the `version`, the
`components` map and `docs_enabled` — the components name hosts, inputs and
error texts, so an anonymous caller does not see them. `/v1/health/ready`
returns the same body for the same caller, with HTTP 503 on an essential
outage — use it as a readiness probe. Essential: `database`, `instance`, and
the components the supervisor keeps alive — `input_manager`, `engine`,
`scheduler`, `delivery` (since 1.4; one list, `app/core/supervisor.py`). One
the supervisor could not start or gave up is `down` with `code:
component_start_failed` / `component_gave_up`. A rule engine whose task is alive but
stuck — its loop has not come round for 180 s, so no rule is being evaluated
— is `degraded` (`code: engine_stalled`), not `down`: readiness stays 200,
because the container healthcheck probes it and an unhealthy container drops
out of a proxy's routing (taking `/v1/fire` and the UI with it). The Kurier
watchdog reports it ([OPERATIONS](OPERATIONS.md#kurier-watchdog)). A **standby** — another instance
holds the database's instance lock ([DEPLOY](DEPLOY.md), since 1.4) — reports
`instance: down` (`code: instance_standby`) and readiness 503: it evaluates no
rule and sends nothing in the background. A change to inputs, variables or
rules, a config import, a pack install or an incident's manual resolve sent to
a standby answers **503** with `detail.code = "instance_standby"`: send it to
the active instance. Use `/v1/version` for a cheap liveness
probe that never touches MySQL/MQTT.

```json
{ "status": "ok", "service": "alertd" }
```

With `read`:

```json
{ "status": "ok", "service": "alertd", "version": "1.7.0", "docs_enabled": false,
  "components": { "database": {"status":"ok"}, "mqtt": {"status":"ok","detail":"critical: 1/1 connected"} } }
```

## Metrics

`GET /v1/operations` requires `read` scope and returns `queues`, `workers`,
`telegram`, `mqtt` and `recent_failures`. It is read-only and excludes raw
callbacks, action capabilities and credentials. [Operational reference](OPERATIONS.md).

```bash
curl -H "X-API-Key: $KEY" https://host/v1/metrics     # Prometheus exposition format
```

`/v1/metrics` needs a `read` key when `ALERTD_METRICS_REQUIRE_AUTH` is true
(default: on when `ALERTD_COOKIE_SECURE` is true), otherwise it is public.
Exposes `alertd_fires_total`, `alertd_dispatch_latency_ms`,
`alertd_dispatch_failures_total`, `alertd_rule_eval_duration_ms`, queue-age
gauges, `klopot_activity_dropped_total`, and more.

### Alert explanation — `GET /v1/log/{id}/trace` (scope `read`)

Since 1.4: why one notification was sent or held, on one page. When an alert
fires the dispatcher records its decision on the row (`notifications_log.explain`):

- **`decision.steps`** — each gate it went through, in order, with what it saw
  (the first deny ends the list):
  `snooze` (`snooze`: id, scope, target, until, reason) ·
  `channel_snooze` (`removed`: channels) ·
  `silencing` (`skipped`: an administrator's test fire) ·
  `throttle` (`last_fired_at`, `min_repeat_min`, `free_at`; or `reserved_by`
  when a concurrent fire took the slot) ·
  `delivery_gate` (`variable`, `value`, `min`) ·
  `quiet_hours` (`removed`: `{channel, window, by: template | channel | both}` —
  only the windows in force at that moment; with `both`, `window` names the two) ·
  `channels` (none left; `routed`) · `enabled` (template disabled).
  Each has `ok`. `decision.routed` / `decision.channels` are the channels the
  template routes to and the ones kept; `inhibited_by`, `duplicate_of` when set.
- **`rule`** (a rule fire) — name, instance, the condition when it fired and
  `condition_now` if it changed since, `persist_n`, and every variable the
  condition (and, for an incident rule, its `recovery` expression) reads —
  also through `var_age("…")` / `has("…")` — with `value`, `age_sec` and
  `state` (`fresh` / `stale` / `missing`), as they were **when the rule was
  evaluated**. At most 20 variables (`values_omitted` counts the rest), text
  at most 200 characters. `phase`: `firing`, or `recovery` for a recovery
  notice. `recorded: false` when the rule was not recorded with the row
  (then name, condition and values are today's rule and the alert's context,
  bounded the same way; a row with a recorded decision then carries the note
  `rule_reconstructed`). `transitions`: the rule's run-state changes, five on
  each side of the fire.
- **`summary`** — `code` and `params`: `sent` / `partial` / `failed` /
  `pending` (`channels`, `failed`, `muted`: channels left out by quiet hours or
  a channel snooze), `throttled`, `snoozed`, `snoozed_channels`, `below_gate`,
  `quiet_hours`, `no_route`, `gated`, `inhibited`, `duplicate`, `disabled`,
  `unknown_type`, `suppressed`.
- **`deliveries`**, **`attempts`** and a **`timeline`** of
  all of it (`kind`: `rule`, `fired`, `decision`, `attempt`, `escalated`,
  `acknowledged`).

Every URL in an error, a transition detail or the summary's parameters is
reduced to `scheme://host/…` — a webhook token can sit in the path — also for
rows stored before an adapter scrubbed its errors. An `unknown_type` row
records the rule that fired it (`explain.unknown_type`).

A row from before migration 0047 has `recorded: false` and the note
`reconstructed`: the rule, the throttle's previous sent fire and the snooze in
force at the time are looked up from today's data, which may have changed.

### Operations report — `GET /v1/reports/operations?days=7` (scope `read`)

Three questions over the last `days` days (1–90, default 7), from the database
only — no in-memory counters, so a restart loses nothing:

1. **What should have alerted** (`expected`): every rule transition to
   `firing`, matched to the notification row written with it (same rule,
   2 s before to 60 s after; also the same instance — the one recorded with
   the row since 1.4, whatever the rule's `for_each` is today, else the
   parameter in the row's context). Each row is matched to one firing at most,
   so two firings and one row leave one in `missing`. `outcomes` counts the
   matched rows by delivery status or suppression reason; `missing` lists
   firings with no row. The match is by time, not by an id carried from the
   transition to the row, so a row 2–60 s off its firing is a heuristic call.
2. **What was sent** (`sent`): notifications by status and suppression reason,
   the ten most suppressed types, dispatch latency; per channel the deliveries
   by state, how many needed a retry, attempt outcomes, p95 / max attempt
   duration and the last error. Channel tests are left out.
3. **What stayed undelivered, or had no data** (`undelivered`): failed
   deliveries, overdue pending ones, settled deliveries without an attempt row
   (the activity log lost a batch), input outages paired from the input events
   — each input's last event before the window opens the pairing, so an outage
   that began earlier is listed with its real `started` and its
   `duration_sec` counted inside the window (`started` null = began at an
   unknown time, before what is kept; `ended` null = still down) and,
   per rule (and instance), the time spent in `no_data`: periods, total,
   longest, whether it still lasts and the latest reason — most time first, so
   a rule that has had no data for days is not hidden behind the one-tick gap
   every restart leaves.

Lists are capped at 50 (the longest outages first), counts are not. At most
200 000 rows are read per query: a section that hit that is named in
`truncated` (its matches, outages and percentiles cover the oldest rows only;
the totals stay exact SQL counts) and in `notes`. `notes` also says what the
window cannot cover: older than `ALERTD_LOG_RETENTION_DAYS`, or before rule
run states / input events / delivery attempts were recorded. As Markdown, with
exit code 1 when something was missed or failed, or a section was truncated:
`KLOPOT_API_KEY_FILE=… scripts/ops_report.py --days 7`.

---

## Fire a notification

The one endpoint every external caller needs. Requires the `fire`
scope.

### `POST /v1/fire`

**Request**

| Field | Type | Notes |
|-------|------|-------|
| `type` | string (1–64) | The template/alert type to fire. Required. |
| `context` | object | Variables for rendering the title/message. |
| `test` | bool | Default `false`. Marks the notification as a test: `is_test` in the log, a Test badge, de-duplicated apart from real fires, no action buttons. With the **`admin`** scope (or an admin session) it also skips throttle, the delivery gate, quiet hours and de-duplication; with a `fire` key it is gated and counted like any other fire, and `suppressed_reason` says why one was held. |
| `source` | string | Optional free-text origin tag for the audit/log. |
| `idempotency_key` | string (1–128, `A-Za-z0-9._:@/-`) | Optional. Makes the fire part of an **episode** — see below. Scoped to the calling key. Ignored when `test` is true. |
| `status` | `firing` \| `resolved` | Default `firing`. `resolved` closes the episode named by `idempotency_key` (required then). |
| `resolved_type` | string | Template sent when the episode resolves; taken from the fire that opens it. |

```bash
curl -X POST https://host/v1/fire \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"type":"disk_full","context":{"host":"nas","used_pct":93},"source":"backup-script"}'
```

**Response** (`FireResponse`)

```json
{ "id": "ntf_1794139677372_7fc1…",
  "dispatched": true,
  "channels": ["ui_default", "telegram_main"],
  "status": "sent",
  "suppressed_reason": null,
  "title": "Disk almost full on nas: 93%",
  "message": "Free some space before writes start failing.",
  "severity": "warning" }
```

- `id` — the `notifications_log` row id. Always present (even when
  suppressed) so the caller can correlate.
- `dispatched` — `true` if the status is `sent` or `partial`.
- `channels` — channels that accepted the message on this attempt.
- `status` — see **[Delivery & outbox semantics](#delivery--outbox-semantics)**.
- `suppressed_reason` — why it was gated (e.g. `throttled`, `snoozed`,
  `gated` (quiet hours), `inhibited`, `below_gate` (the template's delivery
  gate), `disabled`, `unknown_type`, `duplicate` — a rule that went false and
  true again inside the idempotency window with the same values, recorded but
  not sent twice), or `null`.

If the `type` has no configured template, the fire is accepted, logged
as `unknown_type`, and nothing is dispatched (a safe no-op you can see
in the log).

A key limited to some alert types (`allowed_types`, see
[API keys](#api-keys)) gets `403` with `{"code": "TYPE_NOT_ALLOWED"}` for any
other `type` or `resolved_type`; nothing is logged or sent.

Errors of `POST /v1/fire` (all declared in the OpenAPI spec, so generated
clients parse them):

| Status | Body |
|--------|------|
| `401` | `{"detail": "…"}`: missing, invalid or expired key |
| `403` | scope denied, or `{"detail": {"code": "TYPE_NOT_ALLOWED", "message": "…"}}` |
| `413` | `{"error": {"code": "REQUEST_TOO_LARGE", "message": "…"}}` (the body cap, before the route) |
| `422` | request validation: a **list** in `detail`; a domain check: a **string**, e.g. `{"detail": "status=resolved needs the idempotency_key of the episode to close"}` |
| `429` | too many requests or invalid keys; wait `Retry-After` seconds |

A client must accept both forms of a `422`.

#### Episodes (`idempotency_key`)

A script that reports the same problem every minute should notify once, not
every minute, and say when it is over. Send an `idempotency_key`:

```bash
# every check while the disk is full — notifies once
curl -X POST https://host/v1/fire -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"type":"disk_full","context":{"host":"nas"},"idempotency_key":"nas-disk","resolved_type":"disk_ok"}'
# when it is fixed
curl -X POST https://host/v1/fire -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"type":"disk_full","context":{"host":"nas"},"idempotency_key":"nas-disk","status":"resolved"}'
```

| Call | `episode` in the response | Effect |
|------|---------------------------|--------|
| first `firing` | `opened` | Opens an incident (`source_kind=fire`) and notifies. |
| `firing` while open | `repeat` | Nothing is sent; the response describes the episode's notification. Escalation keeps running until someone acknowledges. **Exception:** while no firing notice of the episode has gone out (the first was snoozed, in quiet hours, throttled, or failed on every channel), a repeat goes through the gates again and is sent once nothing mutes it. The announcement happens on a repeat, not by itself: a caller that fires once and never repeats is not announced later. |
| `resolved` | `resolved` | Closes the incident, cancels pending escalation, sends `resolved_type` if the opening fire named one and the episode was announced (a firing notice reached a channel, or someone acknowledged it); otherwise `dispatched: false` and no notice. |
| `resolved`, nothing open | `not_found` | No-op (safe to repeat). |

The response also carries `incident_id`. When no notification describes the
call (`not_found`, a resolution without a notice) `status` is the `episode`
value and `title` / `message` are empty. Acknowledge in Klopot
(`POST /v1/incidents/{id}/ack`, the UI, Telegram); a resolution is not an
acknowledgement. Keys are per caller: two API keys using the same
`idempotency_key` have separate episodes.

### Delivery & outbox semantics

alertd guarantees **at-least-once** delivery. On a fire, the
`notifications_log` row **and** one `deliveries` row per routed channel
are written in a single transaction **before** any external send. A
synchronous first attempt is made; retryable failures stay queued and a
background worker retries them with exponential backoff and resumes
after a restart.

The `status` field reflects the roll-up of the per-channel deliveries:

| `status` | Meaning |
|----------|---------|
| `sent` | Every routed channel delivered. |
| `partial` | Some channels delivered, some permanently failed. |
| `pending` | At least one delivery is still queued/retrying. **Not an error** — the notification is durably recorded and will be delivered. |
| `failed` | Every channel permanently failed (after retries). |
| `suppressed` | Gated before dispatch; see `suppressed_reason`. |
| `cancelled` | An incident recovered before delivery; nothing is still needed. |

**Integration note:** treat `pending` as *success-in-progress*, not a
failure. Do **not** add your own retry loop for transient channel
errors — alertd owns retries. A stable `idempotency_key`
(`<notification_id>:<channel>`) is attached per delivery so destinations
that support dedup can drop duplicates.

---

## Alerts log

### `GET /v1/log`

Paged query over fired notifications. Filters: `type`, `severity`
(`info`/`warning`/`critical`), `suppressed` (bool), `delivery_status`,
`acknowledged` (bool), `is_test` (bool), `rule_id`, `incident_id`,
`from` / `to`, `search`, plus `skip`/`limit`.

```bash
curl -H "X-API-Key: $KEY" \
  "https://host/v1/log?severity=critical&acknowledged=false&limit=20"
```

### `GET /v1/log/{id}`

Requires `read`. Returns the notification plus a `deliveries` array with one
entry per channel and purpose (`notification` or `escalation`). Each entry
contains `id`, `channel`, `purpose`, `state` (`pending`, `sent`, `failed`,
`cancelled`), `attempts`, `max_attempts`, `next_attempt_at`, `lease_until`,
`last_error`, `created_at` and `updated_at`. Timestamps are UTC with a `Z`
suffix. Frozen channel configuration, credentials and idempotency keys are
excluded. Historical or suppressed notifications may have an empty array.
The paginated list response does not include delivery details.

List/detail also include nullable `incident_id` and `incident_event`
(`firing` / `resolved`). Filter the list with `?incident_id=<id>` for one
episode's history. `delivery_status=cancelled` means all initial deliveries
were stopped on recovery. Already-sent channels retain their delivery facts.

`attempts` counts transport attempts; circuit-breaker/rate-limit deferrals
do not spend an attempt. `next_attempt_at` is the scheduled time; an active
`lease_until` can delay another worker's attempt. The admin log drawer shows
these details and has a **Refresh deliveries** button.

### `POST /v1/log/{id}/ack`

Acknowledge a notification (requires `ack`). `GET /v1/log/stats`
(`read`) returns counts over a time window (`?window=` e.g. `30m`, `24h`
(default), `7d`).

Acknowledgement also cancels pending, unleased escalation deliveries. An
in-flight send may complete; the worker checks acknowledgement again before
any escalation retry. Initial notification deliveries continue normally.

For an incident-linked notification, ack acknowledges the whole incident,
including future repeats, without resolving it.

## Incidents

Opt in per rule with `incident_enabled=true`. New rule fields are
`recovery_expr` (optional; default: successful false trigger),
`recovery_persist_n` (default 1) and `resolved_template_type` (optional; null
means silent resolution). Existing rules keep their previous behaviour.

- `GET /v1/incidents`: `read`; filters `state=active|resolved`, `acknowledged`,
  `rule_id`, `search`, `skip`, `limit`. Omit state for all episodes.
- `GET /v1/incidents/{id}`: `read`; detail with opening/recovery values,
  duration, acknowledgement, resolution time/reason. Timestamps are UTC.
- `POST /v1/incidents/{id}/ack`: `ack`; idempotent, preserves first actor/time,
  stops escalation, leaves the incident active.
- `POST /v1/incidents/{id}/resolve`: `ack`; requires
  `{"reason":"Device replaced"}`. Idempotent manual closure, independent
  from acknowledgement; does not announce telemetry recovery. A persistent
  trigger opens a new episode after the required new confirmations.

Example: `condition_expr: "temperature > 80"`, `persist_n: 2`,
`recovery_expr: "temperature < 75"`, `recovery_persist_n: 2` and
`resolved_template_type: "temperature_normal"`. The recovery condition is
only checked while an incident is open. Missing data and evaluation errors
interrupt the confirmations and keep the incident active.

On recovery, alerts and escalations still pending are cancelled; sends
already in flight may complete. The recovery template uses its own routing,
severity, snoozes, quiet hours and throttling. Its context holds the current
values plus `_incident.id`, `_incident.rule_name`, `_incident.event`,
`_incident.opened_at`, and `_incident.duration_sec` on recovery.

Changing the condition or the incident configuration closes the old episode
with reason `rule_reconfigured`, without a recovery message. Disabling or
deleting the rule keeps active incidents for manual review. The UI has an
**Incidents** page, links from the log and settings in the rule editor.
Details: [Incidents and recovery](INCIDENTS.md).

---

## Snooze (mute)

### `POST /v1/snooze`

Mute by scope until a time. Requires `ack`.

```bash
curl -X POST https://host/v1/snooze \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"scope":"type","target":"disk_full","until":"2026-12-01T00:00:00Z"}'
```

- `scope`: `type` (a template type; `"*"` = maintenance mode, mutes
  everything), `rule` (a rule id), or `channel` (a channel name —
  strips just that destination).
- `GET /v1/snooze` (`read`) lists snoozes (filters `scope`, `target`,
  `active`); `DELETE /v1/snooze/{id}` (`ack`) ends one.

---

## Live state & streams

### `GET /v1/state`

A snapshot of the live variable cache (current value, age, source) —
useful for debugging what rules see. Requires `read`.

### WebSocket `GET /v1/stream/notifications`

Live feed of dispatched notifications (the UI channel). Auth with
`?api_key=...` (browsers can't set WS headers) or the session cookie;
requires `read`.

### WebSocket `GET /v1/stream/state`

Live feed of every variable update (debug firehose). Same auth, `read`.

```js
const ws = new WebSocket("wss://host/v1/stream/notifications?api_key=" + key);
ws.onmessage = (e) => console.log(JSON.parse(e.data));
```

Streams are bounded: at most 10 open at once per session or API key, and
500 in all. One past either limit is closed with code `1013` (try again
later) before it is accepted; close a stream you no longer read. The key in
`?api_key=` ends up in proxies' access logs: use a `read`-only key for
streams, never an admin one.

---

## Configuration (bulk / disaster recovery)

- **`GET /v1/config/export`** — the full config as a portable YAML pack
  (inputs, variables, templates, channels, routes, rules, schedules,
  settings). `?mask_secrets=true` rewrites literal secrets as
  `env:UNKNOWN_*` placeholders for safe sharing. Requires `admin`.
- **`POST /v1/config/validate`** (`admin`) — validate a YAML pack without writing;
  returns a plan `{ ok, creates, updates, errors, warnings }`.
- **`POST /v1/config/import?apply=true`** — apply a pack in one
  transaction (dry-run without `apply=true`). Masked `env:UNKNOWN_*`
  placeholders are never written over a live secret.

```bash
curl -H "X-API-Key: $KEY" https://host/v1/config/export > alertd.yaml
curl -X POST "https://host/v1/config/import?apply=true" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/yaml" \
  --data-binary @alertd.yaml
```

### Selective export and item-by-item import

`GET /v1/config/export` accepts, besides `mask_secrets`:

| Parameter | Effect |
|-----------|--------|
| `sections` | Comma list of `inputs, templates, channels, variables, rules, routes, schedules`. Templates bring their routes. |
| `category` | Templates of that category and rules whose template is in it (case-insensitive, `__none__` = uncategorized). |
| `names` | Comma list of identifiers to keep (template type, rule / variable / input / channel / schedule name). |
| `with_dependencies` | For the selected rules, also their templates (with routes) and the variables they read. |
| `pack_id`, `pack_name`, `pack_description`, `pack_version` | Wrap the export in a `pack:` header (see [Packs](#packs)). |

Without any of them the export is the full configuration, as before.

`POST /v1/config/import/preview` (YAML body) classifies every item of a pack
against the live configuration — nothing is written:

```json
{ "ok": true, "errors": [], "warnings": [],
  "counts": { "new": 1, "identical": 4, "differs": 1 },
  "items": [ { "section": "rules", "key": "disk_full_v1", "status": "differs",
               "changes": [ { "field": "persist_n", "current": 2, "incoming": 5 } ] } ] }
```

Items are compared as import would store them: a field the file omits takes
its import default, so it shows up as a change when that differs. Route keys
are `<template>→<channel>`. A new item carries `default` — what apply does
without a decision (`import`, or `skip`, below) — and a new route to a
template that already exists carries `existing_template: true`:

```json
{ "section": "routes", "key": "disk_full→phone", "status": "new", "changes": [],
  "existing_template": true, "default": "import" }
```

`POST /v1/config/import/apply` (JSON, scope `admin`):

```json
{ "yaml": "<the pack>",
  "decisions": { "templates:disk_full": "copy", "rules:disk_full_v1": "overwrite",
                 "routes:disk_full→old_channel": "skip" },
  "default_existing": "skip" }
```

A decision is `import` or `skip` for a new item, `overwrite`, `skip` or
`copy` for an existing one (`import` there counts as `skip`: it never
overwrites). New items follow their decision, else their `default` (always
`import` here; `skip` for a pack's route to an existing template — see
[Packs](#packs)); identical items are left alone; an existing item that differs
follows its decision, else `default_existing` (`overwrite`, `skip` or `copy`;
default `skip`). `copy` stores it as `<name>_copy`
(`_copy2`, …) — not for routes; a copied template takes the pack's rules,
routes and schedules that reference it. The response adds `created`,
`overwritten`, `skipped`, `copied` (`{"templates:x": "x_copy"}`) and `applied`
to the usual plan fields. One transaction, audited as `config.import`, then a
hot reload.

## Form metadata

### `GET /v1/meta/kinds`

Returns the field schemas for every input/channel/variable kind (what
the admin UI builds its forms from) plus webhook presets (Slack,
Discord, Teams, …). Read this to know which config fields a given kind
accepts. Each channel kind also carries `intrusive` (true for `sms` and
`pushover`: can wake someone up or costs money per message); the template
editor warns when an `info` template would reach such a channel.

### Activity log

What reached Klopot and what it sent — see **[Activity log](ACTIVITY_LOG.md)**.
`GET /v1/activity/requests` (filters: `method`, `route`, `status` = `4xx`…, `search`,
`actor`, `ip`, `trace_id`, `webhooks=true`, `from` / `to`),
`GET /v1/activity/requests/{id}` (with bodies — admin), `GET /v1/activity/sources?hours=24`,
`GET /v1/activity/attempts` (`channel`, `notification_id`, `kind`, `outcome`),
`GET /v1/activity/events` (`source_kind`, `source_name`, `event`), and the
rules that decide what is kept: `GET /v1/activity/rules` (`read`),
`POST` / `PATCH` / `DELETE /v1/activity/rules` (`admin`),
`POST /v1/activity/rules/preview?hours=` (`read`). All other activity reads
need `read`.

### Web Push devices

Alerts as system notifications on phones and computers — see
**[Web Push](WEB_PUSH.md)**. `GET /v1/push/config` (scope `read`) →
`{enabled, public_key, channel, reason}`. A browser registers itself with
`POST /v1/push/subscriptions` — body = `PushSubscription.toJSON()`
(`endpoint`, `keys.p256dh`, `keys.auth`) — from a **signed-in session** (an
API key is refused: it is not a device); only Apple / Google / Mozilla /
Microsoft endpoints are accepted (422 otherwise). The same endpoint again
refreshes the keys (200) instead of adding a device (201).
`GET /v1/push/subscriptions` (scope `read`) lists devices without their
endpoint (`service` = host and tail, `endpoint_hash` = sha256 so a browser can
find itself); `PATCH` (`label`, `min_severity`, `enabled`), `DELETE` and
`POST /v1/push/subscriptions/{id}/test` need `admin` and are audited.

### Setup guide

`GET /v1/setup/status` (scope `read`) says what a new installation still
needs. Every step is derived from the live configuration, so it is right
however things were set up:

| Step | Done when |
|------|-----------|
| `channel` | an enabled channel other than the built-in `ui` / `banner` exists |
| `channel_tested` | such a channel passed `POST /v1/channels/{id}/test` (audited as `channel.test`) or delivered an alert |
| `source` | an input exists, or an enabled API key with the `fire` scope |
| `rules` | a rule exists, or a template outside the built-in `Self-monitoring` category |
| `first_alert` | the notification log has a row |

The response also has `complete`, `dismissed` and `timezone` (`ALERTD_TZ`).
`POST /v1/setup/dismiss` / `POST /v1/setup/reopen` (scope `admin`) hide or
show the guide; both are audit events (`setup.dismiss` / `setup.reopen`).

### Packs

A pack is an import document with a `pack:` header and parameters
(`${name}`); the format and the catalog are in **[Packs](PACKS.md)**.

| Call | Scope | What it does |
|------|-------|--------------|
| `GET /v1/packs` | read | The built-in catalog: id, name, description, tags, parameters, item counts |
| `GET /v1/packs/{id}` | read | One catalog pack, plus its YAML |
| `POST /v1/packs/inspect` | admin | Header and parameters of your own pack (`{"yaml": …}`) |
| `POST /v1/packs/preview` | admin | `{"pack_id" or "yaml", "params"}` → parameters checked, then the per-item preview of `/v1/config/import/preview` |
| `POST /v1/packs/apply` | admin | Same body + `decisions` / `default_existing` → installs in one transaction, audited as `pack.install`. A new route to a template that already exists (`existing_template: true`, `default: skip` in the preview) is installed only with the decision `import` — a pack does not add its channel to routing you already chose |

```bash
curl -X POST https://host/v1/packs/apply -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"pack_id":"sensor-threshold","params":{"key":"freezer","topic":"home/freezer/t","threshold":-10}}'
```

Parameter problems come back in `errors` as `parameter <name>: <reason>`.
Export any selection as a pack with `GET /v1/config/export?…&with_dependencies=true&pack_id=my-pack`.

## Settings & audit

- **`GET /v1/settings`** (`read`) — the effective runtime settings
  (retention windows, breaker thresholds, timezone…), each tagged with its
  source (`env` / `default`). Read-only: there is no `PATCH`; values come
  from the environment at startup — see [Deploy](DEPLOY.md). Secrets are
  masked or omitted.
- **`GET /v1/audit`** (`read`) — paged history of admin actions (who
  changed what, with before/after and a trace id). Filters: `action`,
  `resource_kind`, `resource_id`, `actor_name`, `trace_id`, `from` / `to`.

---

## Alertmanager / Grafana receiver

An input of `kind=alertmanager` accepts Prometheus Alertmanager
(`webhook_configs`, payload v4) and Grafana alerting (webhook contact point)
at `POST /v1/inputs/{id}/webhook`. The token goes in `X-Input-Token` or
`Authorization: Bearer` (the same endpoint serves `webhook` and
`sms_inbox` inputs). Every inbound input requires its token unless its config
says `auth_required: false`; saving one that requires a token without having
one is refused (`422`). An id that is no live inbound input (missing, another
kind, disabled) and a wrong or missing token all get the same `401` ("Unknown
input or wrong token"), and count against the sending address: after five in
a minute every request from it gets `429` (`Retry-After: 60`) — the input's
editor lists its recent requests with status and address. A token needs at
least 32 characters when it is set or changed; an older, shorter one keeps
working and is flagged (`token_too_short` on `GET /v1/inputs`). An input may
limit its own requests (`rate_limit_per_min` in its config): over it, `429`
with `Retry-After`. Alertmanager:

```yaml
receivers:
- name: klopot
  webhook_configs:
  - url: https://alerts.example.com/v1/inputs/<id>/webhook
    send_resolved: true
    http_config:
      authorization: { credentials: <token> }
```

Every alert of the group is an episode keyed by input + `fingerprint`
(`incidents.source_kind=alertmanager`): `firing` opens it and notifies once,
Alertmanager's re-sends notify nothing, `resolved` closes it (and sends
`resolved_type`). A firing with a newer `startsAt` closes the previous
episode as `superseded`; a resolution for an older `startsAt` is ignored.

Template choice per alert: a template named like `labels.<type_label>`
(default `alertname`) if `label_types` allows it (exact names or patterns,
e.g. `["am_*"]`; empty = the label chooses none, so a token holder cannot
pick any template) → else `type_by_severity[labels.severity]` (or its
`default`) → else `default_type` (default `alertmanager_alert`). Unknown
names are never dropped. Templates read `{labels.instance}`,
`{annotations.summary}`, `{status}`, `{alert.generator_url}` …

At most `max_alerts` (default 200, at most 1000) are processed per request.
Each new fingerprint opens an episode and sends a notice, so an input also
has budgets for what it opens: `max_new_episodes_per_min` (default 60,
counted like a rate limit — a quiet input may open that many at once) and
`max_active_episodes` (default 500 open at once). A firing alert past either
is not opened (`over_budget`); Alertmanager sends it again while it fires,
and it opens once there is room. Repeats and resolutions are never budgeted.
The truncated alerts, Alertmanager's own `truncatedAlerts` and the ones over
budget fire one `alertmanager_truncated` notice per request (context
`input`, `truncated`, `over_budget`). Bodies over
`ALERTD_MAX_ALERTMANAGER_BYTES` (1 MiB) get 413, non-JSON or a body without
`alerts` 400. Response:

```json
{ "status": "accepted", "input": "prom", "alerts": 3, "opened": 1, "repeat": 1,
  "resolved": 1, "ignored": 0, "over_budget": 0, "truncated": 0, "errors": [] }
```

## Rules and variables: status, usage, bulk actions

### Rule evaluation status

Every rule carries `eval_status`, derived from `consecutive_eval_errors` and
`last_eval_error`:

| `eval_status` | Meaning | Counted towards auto-disable |
|---------------|---------|------------------------------|
| `ok` | Last evaluation succeeded | — |
| `no_data` | Waiting for an input: a variable it needs (with or without a dot) has no usable value, or the history it needs is not there yet (`last_eval_error` starts with `missing input:`) | No |
| `error` | The expression fails (`NameError`, type error, …) | Yes |

A successful evaluation clears `last_eval_error`, including a `no_data`
message. A disabled rule keeps its last message as history.

`GET /v1/rules` filters: `eval_status`, `has_error` (`true` = `error`),
`enabled`, `template_type`, `category` (of the rule's template,
case-insensitive; `__none__` = uncategorized), `never_fired`, `search`.

### Rule run state and history

Next to `eval_status`, a rule carries where it is in its cycle at its last
evaluation, `run_state`: `inactive` (condition false), `pending` (true,
`persist_n` not reached yet), `firing` (it fired and still holds; an
incident rule: its incident is open, between the two thresholds included),
`no_data`, `error` — `null` until its first evaluation, and after an edit of
the condition until the new one is evaluated. With it
`run_state_since` and `last_true_at` (when the condition last became true):
"never true in 90 days" and "true but never fired" are visible without the
log.

`GET /v1/rules/{id}/transitions?limit=100` (`read`) lists the changes,
newest first: `{at, from_state, to_state, detail}` (`detail` = the error or
missing input). One entry per change, never per evaluation, kept as long as
the log (`ALERTD_LOG_RETENTION_DAYS`); a flapping rule records at most 60
changes an hour, and the next entry's `detail` says how many were skipped
(`run_state` itself is always current). An edit of the condition records
the next state as a change with `detail: "rule changed"`, and the new
condition goes through `pending` before `firing`.

### Parametric rules (`for_each`, [ADR-0005](adr/0005-parametric-rules.md))

`"for_each": {"n": ["f1", "f2", "f3", "f4"]}` on a rule runs it once per
value: `{n}` is replaced in `condition_expr`, `recovery_expr`,
`vars_extract`, `template_type` and `resolved_template_type`, and the
template's context gets `n`. One parameter, at most 50 values of
`[A-Za-z0-9_.-]{1,32}`; every instance's expression is checked when the rule
is saved or imported (`422` names the instance, `[f2] …`). Each instance has
its own streak, run state, incident (`rule_name` `name[f2]`) and
notifications; inhibition, persistence, interval and auto-disable stay
per rule. The rule's `run_state` is the most urgent of its instances
(error > firing > pending > no_data > inactive), its `last_eval_error` the
message of a failing instance (a real error first) as `missing input: … — instance f4`.

- `GET /v1/rules/{id}/instances` (`read`): `[{instance, run_state,
  run_state_since, last_true_at, last_eval_error, consecutive_match_count}]`
  (one row `""` for an ordinary rule).
- `GET /v1/rules/{id}/transitions?instance=f2` — each entry carries `instance`.
- `POST /v1/rules/{id}/eval-now?instance=f2`, `POST /v1/rules/{id}/test`
  with `"instance"`, and `POST /v1/rules/validate` with `for_each` and
  `instance` (default: the first value).
- Changing `for_each` is a reconfiguration: every instance starts over and
  open instance incidents close (`rule_reconfigured`).

### "What if": `POST /v1/rules/validate` with `context`

`context` (optional, at most 200 keys / 64 KB) is laid over the live values
for this evaluation only: `{"condition_expr": "soc < 20", "context": {"soc":
12}}` → `result: true`; `null` makes an input missing. `var_age()`,
`fresh()`, `has()` and the clock still read the live state;
`referenced_vars` still reports the live values. Nothing is stored or sent.

### `POST /v1/rules/bulk/enabled` (scope `admin`)

```json
{ "ids": [12, 14, 99], "enabled": false }
→ { "updated": [12, 14], "unchanged": [], "not_found": [99] }
```

One transaction, one `rule.update` audit entry per changed rule, one engine
reload (only if something changed). Use it instead of a `PATCH` per rule.

### Variable live state and usage

`GET /v1/variables` and `GET /v1/variables/{name}` add, per variable:

| Field | Meaning |
|-------|---------|
| `last_value`, `last_value_at`, `age_sec`, `is_stale` | From the in-memory state cache |
| `value_state` | `fresh`, `stale` (older than its window), `missing` (no value since start-up) |
| `used_by_rules` | Rules that read it: `vars_extract`, `condition_expr`, `recovery_expr`, including names passed as strings to helpers such as `var_age("x")` |
| `used_by_variables` | Computed variables whose `formula` reads it |

List filters: `source`, `enabled`, `input_id`, `state`
(`fresh`/`stale`/`missing`), `stale` (bool, kept for compatibility), `used`
(`true`/`false`), `search`.

### Template icon and category

`icon` must be an emoji: at least one pictographic symbol and no letters,
digits or `?` (mis-encoded values such as `âš¡` and a lost `??` are rejected
with 422, on create, update and config import). Empty clears it. A `category`
that differs from an existing one only by case is stored with the existing
spelling.

## Configuration resources (CRUD)

Each of these is a standard REST collection: `GET` (list, paginated),
`POST` (create), `GET /{id|name}` (one), `PATCH /{id|name}` (update),
`DELETE /{id|name}`. All writes require `admin` and are audited. Reads need
`read`. Field schemas come from `GET /v1/meta/kinds`.

| Collection | What it is |
|------------|------------|
| `/v1/inputs` | Declared sources: MQTT / HTTP-poll / webhook / sms_inbox / **alertmanager** (see below). Plus `GET /{id}/health` and `POST /{id}/restart`. |
| `/v1/variables` | Named values extracted from inputs (`mqtt`, `aggregate`, `constant`, `computed`, `schedule`). |
| `/v1/templates` | Per-type title/message/severity/icon, cooldown (`min_repeat_min`), quiet hours, optional delivery gate (`gate_variable` + `gate_min`; `require_pv_kw` is its deprecated alias), `category`. Plus `POST /{type}/preview` (`read`, render without sending) and the routes — see [Template → channel routing](#template--channel-routing). |
| `/v1/channels` | Delivery destinations (ui/banner/telegram/sms/email/push/webhook/mqtt/**ntfy**/**gotify**/**pushover**) + rate limit + quiet hours. Plus `POST /{id}/test` (sends a test message, audited `channel.test`), `GET /{id}/health`, `GET /{id}/usage` (templates routed to it) and `POST /{id}/breaker/reset` (forces a tripped breaker closed). |
| ntfy | `kind=ntfy`: `server_url` (default `https://ntfy.sh`), `topic` (write-only: on ntfy the topic name is the credential; or `topic_ref`), `token` (write-only, Bearer), `priority_map` (default info 2 / warning 3 / critical 5), `tags`, `admin_url` (click link + View button to the log entry). Publishes with ntfy's JSON API (UTF-8 titles); the ntfy message id is stored as the delivery's `provider_ref`. No dedup at ntfy: at-least-once. |
| Gotify | `kind=gotify`: `server_url`, `app_token` (write-only, sent as `X-Gotify-Key`), `priority_map` (default info 2 / warning 5 / critical 8), `admin_url` (tap opens the alert). Message id → `provider_ref`. |
| Pushover | `kind=pushover`: `user_key`, `app_token` (both write-only), `device`, `priority_map` (default info -1 / warning 0 / critical 1), `admin_url`. **Emergency** (priority 2, repeat until acknowledged) only for the severities in `emergency_for` (default none), with `retry_sec` (≥ 30) and `expire_sec` (≤ 10800). The emergency receipt is the delivery's `provider_ref`; acknowledging in Klopot cancels it, acknowledging in the Pushover app acknowledges the alert in Klopot (polled every ~60 s, actor `pushover:<device>`). Intrusive kind. |
| MQTT output | `kind=mqtt`, topic_template, qos, retain, host/port, credential refs, tls, payload_template, availability and heartbeat. [Reference](MQTT_OUTPUT.md). |
| Telegram actions | Channel config: `inline_actions` (default false), numeric `chat_id`, `allowed_user_ids` (JSON list), optional explicit `any_chat_member`, `actions_locale=en\|ro`, `admin_url`. Polling starts automatically when enabled; no public callback endpoint. [Setup](TELEGRAM.md). |
| `/v1/rules` | Condition expression + `persist_n` + eval interval + `inhibited_by` + operator-visible trigger summary. Plus `GET /by-name/{name}`, `POST /validate` (`read`, check an expression, optionally with "what if" values),
`GET /{id}/transitions` (`read`, run-state history), `POST /{id}/eval-now` (`read`, evaluate without firing), `POST /{id}/test` (`admin`, test fire) and [`POST /bulk/enabled`](#post-v1rulesbulkenabled-scope-admin). |
| `/v1/schedules` | Cron-driven fires of a template type. Plus `GET /preview?cron=…&n=…` (next firings) and `POST /{id}/test` (fire once now). |
| `/v1/api_keys` | Caller authentication — see [API keys](#api-keys). |

**Create examples**

```bash
# A channel (UI WebSocket — no secrets)
curl -X POST https://host/v1/channels -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{"name":"ui_default","kind":"ui","config":{}}'

# A template
curl -X POST https://host/v1/templates -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{"type":"disk_full","severity":"warning",
       "title_template":"Disk almost full on {host}: {used_pct}%",
       "message_template":"Free some space before writes start failing.","min_repeat_min":30}'

# Route the template to the channel
curl -X PUT https://host/v1/templates/disk_full/channels -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" \
  -d '[{"channel_name":"ui_default","severity_min":"info"}]'

# A rule that fires it from a live variable
curl -X POST https://host/v1/rules -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{"name":"disk_full_rule","template_type":"disk_full",
       "condition_expr":"used_pct > 90","persist_n":3,"eval_interval_sec":10}'
```

### Template → channel routing

A template reaches the channels it is routed to (`template_channels`, with
per-route `severity_min`, `enabled` and `channel_overrides`):

- `GET /v1/templates/{type}/channels` (`read`) lists the routes.
- `PUT /v1/templates/{type}/channels` (`admin`) replaces the whole set
  atomically; each item names its channel by `channel_id` or
  `channel_name`. Audited as `route.set`.
- `DELETE /v1/templates/{type}/channels/{channel_id}` (`admin`) removes one.

Routes also travel with config import/export.

## API keys

All `/v1/api_keys` calls need `admin`.

| Call | What it does |
|------|--------------|
| `GET /v1/api_keys` | List (filter `enabled`); never shows the secret, only its prefix |
| `POST /v1/api_keys` | `{"name", "scopes", "expires_at"?, "enabled"?, "allowed_cidrs"?, "rate_limit_per_min"?, "allowed_types"?}` → 201 with the plaintext `key`, shown **once** |
| `GET` / `PATCH` / `DELETE /v1/api_keys/{id}` | Read, change (scopes, expiry, enabled, allowed addresses, rate limit — `null` removes it, allowed alert types), delete |
| `POST /v1/api_keys/{id}/rotate?grace_sec=N` | New plaintext key with the same scopes, expiry, allowed addresses, rate limit and alert types; the old one is revoked now, or after `N` seconds (0–600, default 0) |

`allowed_cidrs`: IPs or CIDRs (IPv4/IPv6, at most 64) the key may be used
from; empty = any address. From anywhere else the key gets `403` and counts
as a wrong key for that address ([AUTH_MODEL](AUTH_MODEL.md#source-allowlist)).
`GET /v1/auth/me` returns `client_ip`, the address Klopot sees you at.

`rate_limit_per_min`: requests a minute the key may make (1–60000); `null` =
no limit. A quiet key may send that many at once, then one every 60/N
seconds; over it the request gets `429` with `Retry-After`, the seconds until
the next one fits ([AUTH_MODEL](AUTH_MODEL.md#rate-limit)). Wait that long
before retrying.

`allowed_types`: template types or patterns (`backup_*`, at most 64) the key
may fire through `POST /v1/fire`; empty = every type. Another `type` — or an
episode's `resolved_type` — gets `403` `TYPE_NOT_ALLOWED`
([AUTH_MODEL](AUTH_MODEL.md#allowed-alert-types)).

## Browser session endpoints

Used by the admin UI; all except login need the session cookie (and
`X-CSRF-Token` on unsafe methods): `POST /v1/auth/login`,
`POST /v1/auth/logout`, `GET /v1/auth/me`, `POST /v1/auth/password`,
`GET /v1/auth/sessions`, `DELETE /v1/auth/sessions` (all other sessions),
`DELETE /v1/auth/sessions/{id}`. Details: [Auth model](AUTH_MODEL.md).

## Client examples

Any HTTP client works. A ~30-line async shim makes the service callable
from Python:

```python
import httpx

class AlertdClient:
    def __init__(self, base_url: str, api_key: str):
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"X-API-Key": api_key},
            timeout=5.0,
        )

    async def fire(self, type: str, **context) -> dict:
        r = await self._client.post("/v1/fire", json={
            "type": type, "context": context,
        })
        r.raise_for_status()
        return r.json()

# Usage
alertd = AlertdClient("https://host", "alertd_xxxxxxxxxxxxxxxx")
await alertd.fire("backup_failed", job="daily_db", error="timeout")
```

See **[Getting Started](GETTING_STARTED.md)** for the full end-to-end
walkthrough, and **[the expression language](EXPRESSION_LANGUAGE.md)**
for rule condition syntax.
