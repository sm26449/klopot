# Project status — 2027-01-02

**1.4.0** (2027-01-02, schema `0047`) is the current release;
`pyproject.toml` and `GET /v1/version` say `1.4.0`. The
[changelog](../CHANGELOG.md#upgrade-notes) has its behaviour changes and
upgrade notes. Later work is grouped there under **Unreleased** and ships as
release candidates of the next version ([RELEASING.md](RELEASING.md)). See
[INTEGRATIONS_ROADMAP.md](INTEGRATIONS_ROADMAP.md) for the remaining
integrations.

## 1.0.1 baseline

Released 2026-11-14.
The baseline ships schema `0027`.

| Area | Delivered behaviour | Reference |
|------|---------------------|-----------|
| Delivery visibility | Per-channel purpose, outcome, retry count, next attempt and errors in the log drawer/API | [API](API.md#alerts-log) |
| Durable escalation | Persist before send, bounded retries, separate initial/escalation rollups and cancellation after acknowledgement | [Architecture](ARCHITECTURE.md#durable-escalation) |
| Rule incidents | Opt-in episodes, acknowledgement separate from resolution, hysteresis and recovery notices | [Incidents](INCIDENTS.md) |
| Telegram actions | Dedicated-bot long polling, actor policy, opaque expiring buttons, durable ACK/snooze and independent keyboard cleanup | [Telegram](TELEGRAM.md) |
| MQTT output | Persistent connections, reconnect, QoS, JSON templates, stable delivery identity, availability/LWT and heartbeat | [MQTT output](MQTT_OUTPUT.md) |
| Monitoring | Operations UI/API, durable queues, worker/connection state, metrics, Grafana dashboard and Prometheus examples | [Operations](OPERATIONS.md) |

Migrations `0024`–`0027` preserve existing configuration. Incidents and Telegram
actions require explicit opt-in. Adding MQTT support does not add routes to
existing templates.

## 1.1.0 — work since the 1.0.1 baseline

Released as 1.1.0 on 2026-11-15, with schema `0039`; every migration
preserves existing configuration.

| Area | What it adds | Migration | Reference |
|------|--------------|-----------|-----------|
| Admin UI and API ergonomics | API reference page and `x-required-scope`; rule `eval_status`; icon validation; rules/variables grouping, usage and bulk actions; Ctrl+K search; teaching empty states | — | [Admin UI](ADMIN_UI.md), [API](API.md) |
| Selective import / export | Per-section export, item-by-item import with preview / apply | — | [Admin UI](ADMIN_UI.md) |
| Shared fire service, external episodes | Every entry point goes through one service; episode lifecycle on `POST /v1/fire` | `0028` | [Incidents](INCIDENTS.md) |
| Alertmanager / Grafana receiver, native ntfy | `kind: alertmanager` input; `kind: ntfy` channel | `0028` | [API](API.md) |
| Gotify, Pushover, provider lifecycle | Native channels; durable `lifecycle_commands` and deduplicated `inbound_events` (Pushover emergency cancelled on acknowledgement and vice versa); `intrusive` flag; adapter test kit | `0029` | [Architecture](ARCHITECTURE.md) |
| Client SDKs | Python `klopot-client`, TypeScript `@klopot/client`, drift-checked against `openapi/v1.json` | — | [sdk/README.md](../sdk/README.md) |
| Generic delivery gate | Per-template `gate_variable` / `gate_min` replaces the domain-specific setting | `0030` | [API](API.md) |
| SMS providers | `http`, `twilio`, `teltonika`; old gateway shape converted | `0031` | [API](API.md) |
| Packs and setup guide | Installable configuration packs with parameters, a catalog and export as a pack; first-run setup guide | — | [Packs](PACKS.md) |
| Delivery semantics and secrets | `Retry-After` backpressure, permanent refusals, idempotency keys for gateways; `KLOPOT_SECRET_*` references and an optional `secrets.env` | — | [Deploy](DEPLOY.md) |
| Activity log | Requests, provider attempts with their HTTP exchange, state changes; editable keep / ignore rules; Activity page | `0032` | [Activity log](ACTIVITY_LOG.md) |
| Web Push | Installable admin UI, per-device subscriptions with minimum severity and pause | `0033` | [Web Push](WEB_PUSH.md) |
| Pre-release audit fixes | Concurrent fires of one type no longer deadlock on MySQL; provider credentials and destination paths kept out of the activity log; wrong API keys bounded and keys found by an indexed digest; Web Push devices not paused by a local outage; non-finite numbers stored as `null`; suppressed external episodes announced by a later firing; backup script fails on a failed dump; delivery lookup indexed | `0034`, `0035` | [Changelog](../CHANGELOG.md) |
| Second pre-release review | Episode keys case-sensitive on MySQL; long messages and lone surrogates no longer lose an alert; render, preview and expression CPU bounds; acknowledgement / worker deadlock; breaker probe released on cancellation; sign-in returns its DB connection before hashing; delivery errors scrubbed of channel secrets; inbound webhook checks the token first; push pause reason recorded; Pushover receipts polled through an index; rollup repair; SMTP pinned, MQTT brokers screened; tag-based image publishing | `0036`–`0039` | [Changelog](../CHANGELOG.md#upgrade-notes) |

## 1.1.1 and 1.2.0 — hardening for public exposure

1.1.1 (2026-11-15) removed every publicly known default credential. 1.2.0
(2026-11-16, schema `0043`) follows the two public-exposure reviews; every
migration keeps the existing behaviour of keys and inputs.

| Area | What it changes | Migration | Reference |
|------|-----------------|-----------|-----------|
| Proxy | `compose.traefik.yml` private by default (`KLOPOT_PRIVATE_CIDRS`); `compose.public.yml` opens only `POST /v1/fire`, rate- and size-limited; trusted proxies fail closed | — | [Deploy](DEPLOY.md) |
| API keys | Per-key source allowlist and rate limit | `0042`, `0043` | [Auth model](AUTH_MODEL.md) |
| Fire | `test: true` is a tag, its own throttle pool; bounded `context` | `0040` | [API](API.md) |
| Inbound inputs | Token required by default, at least 32 characters; one uniform `401` budgeted per address; per-input rate limit; Alertmanager episode budgets and `label_types` | `0041` | [API](API.md) |
| Admin plane | `ALERTD_ADMIN_ALLOW_CIDRS`; anonymous health reduced to the status; login lockout per address with a per-user ceiling; live streams capped | — | [Auth model](AUTH_MODEL.md), [Deploy](DEPLOY.md) |
| Activity log, errors | Refused anonymous requests kept 1 day; 500 reuses the request's trace and headers; 409 explains; `Permissions-Policy` | — | [Activity log](ACTIVITY_LOG.md) |

## 1.2.1 and 1.4.0 — a minimal image, rules and deliveries to rely on

1.2.1 (2027-01-02) is 1.2.0 on a minimal image
([KLOPOT-CVE.md](../KLOPOT-CVE.md)). 1.4.0 (the same day) carries everything
from the 1.3.0 candidates, which had no final of their own.

| Area | What it adds or changes | Migration | Reference |
|------|-------------------------|-----------|-----------|
| Rules | History functions, parametric rules (`for_each`), sun and time functions, run state and history, "what if"; missing data is `no_data`, never "false" | `0045`, `0046` | [Expressions](EXPRESSION_LANGUAGE.md), [ADR-0004](adr/0004-rule-history-functions.md), [ADR-0005](adr/0005-parametric-rules.md) |
| Delivery | Rule fires sent off the engine, one lane per channel; a supervisor restarts essential parts; one active instance per database | — | [ADR-0006](adr/0006-delivery-off-the-engine-and-a-supervisor.md), [ADR-0007](adr/0007-one-active-instance-per-database.md) |
| Explanation | Why each alert was sent or held, with its timeline; operations report | `0047` | [API](API.md) |
| API keys | Allowed alert types per key | `0044` | [Auth model](AUTH_MODEL.md) |
| Admin UI | Urgent first, one-press acknowledge, undo, folded phone filters, rule editor in two tabs | — | [Admin UI](ADMIN_UI.md) |
| Packs | Seplos BMS, Fronius, OpenVigil, Multi-Bus Gateway | — | [Packs](PACKS.md) |
| Supply chain | Distroless image, locked dependencies, scan before publishing, SBOM and provenance | — | [KLOPOT-CVE.md](../KLOPOT-CVE.md) |

## Verifying a deployment

This document makes no claim about what any particular installation runs.
To see what a deployment actually serves, check all three:

- `GET /v1/version` — the application version (the version last set with
  `scripts/version.py`: `X.Y.Z` for a release, `X.Y.Z-rc.N` for a candidate
  and for builds of `main` after it, until the next one is set);
- `docker inspect <container>` — the image and its tag or digest;
- `SELECT version_num FROM alembic_version` — the applied schema revision
  (compare with the highest file in `alembic/versions/`).

## Validation

**1.4.0 release gate (2027-01-02, on its candidate).** All of the following
passed:

- Ruff; no new mypy violations; OpenAPI and SDK drift checks; gitleaks.
- pytest: 2160 on in-memory SQLite, 2176 on a disposable MySQL 8.
- Node admin-UI tests: 436. Browser end-to-end: 98. Rule scenarios over a
  real broker: 32.
- Image scan: no CRITICAL, no HIGH with a fix.
- Upgrade from 1.2.1 with data (schema 0043 → 0047).

**1.2.0 release gate (2026-11-16).** All of the following passed:

- Ruff; no new mypy violations against the existing baseline.
- pytest on in-memory SQLite: 1707 tests.
- Node admin-UI tests: 407.
- OpenAPI drift and SDK drift checks; gitleaks.
- pytest MySQL gate on a disposable MySQL 8: 1720 tests.
- Browser end-to-end suite against a throwaway fresh install (schema 0001 →
  0043): 91 tests.

**1.1.0 release gate (2026-11-15, after the second pre-release review).**
All of the following passed:

- Ruff; no new mypy violations against the existing baseline.
- pytest on in-memory SQLite: 1538 tests.
- Node admin-UI tests: 393.
- OpenAPI drift and SDK drift checks; gitleaks.
- pytest MySQL gate on a disposable MySQL 8: 1551 tests.
- Browser end-to-end suite against a throwaway fresh install (schema 0001 →
  0039): 89 tests.
- Every rule expression of the production instance validates under the
  tightened expression bounds.

**1.0.1 baseline.** Completed before/around its release:

- Backend suites on in-memory SQLite and disposable MySQL, plus focused
  destination-freezing/authentication tests; 311 admin-UI tests.
- Ruff passed; no new mypy violations against the existing baseline.
- OpenAPI compatibility check found no breaking changes from the prior baseline.
- Live dedicated-bot ACK and one-hour snooze, including actor audit and keyboard cleanup.
- Real Mosquitto delivery, stable replay identity, retain disabled by default,
  reconnect after broker restart, retained availability and graceful shutdown.
- Built-image readiness, version, migrated schema, HTTP-to-MQTT delivery,
  operational snapshots and metrics.
- Prometheus scrape configuration and eight alert rules validated with promtool;
  staged files scanned without secret findings; no local env files in the image.
- A production backup restored on disposable MySQL; migration `0023 → 0027`
  preserved row counts and channel configuration.

Production uses **MySQL 8 only**. SQLite is a fast test harness, not a runtime
datastore or fallback. The MySQL gate and real migration/restore checks cover
behaviour SQLite cannot establish. See [CONTRIBUTING.md](../CONTRIBUTING.md#tests).

## Remaining work and deployment choices

Publishing the SDKs to PyPI / npm is pending. Action buttons in Web Push
notifications are a later phase. The next integration in the existing order is
PagerDuty; a Multi-Bus Gateway (MBG) input, Signal and OIDC remain later work. The
Prometheus query preset, IMAP, Helm, Home Assistant add-on and other
demand-driven items remain in the
[roadmap](INTEGRATIONS_ROADMAP.md#6-suggested-order-and-rough-calendar).

Grafana import/datasource selection, Prometheus scrape/rule loading, MQTT
channel routing, Telegram actor/chat configuration and Web Push (VAPID key)
are per-installation choices. Availability of code or a dashboard file does
not establish that each installation has enabled it. Integration setup
remains in the linked feature guides; credentials and private chat
identifiers do not belong here.
