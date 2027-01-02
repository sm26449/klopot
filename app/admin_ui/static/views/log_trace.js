// Alert explanation (stage C2): GET /v1/log/{id}/trace rendered as "in short"
// + the rule and the values it read + each gate's view + a timeline. Shown in
// the log's "why fired" drawer; the page link is #/log?id=<id>.
import { html, useState, useEffect } from "../lib/h.js";
import { api } from "../lib/api.js";
import { Spinner, StaleBanner } from "../lib/ui.js";
import { fmtDateTime, fmtSeconds } from "../lib/format.js";
import { t } from "../lib/i18n.js";

const when = (iso) => (iso ? fmtDateTime(iso) : "—");
const list = (xs) => (xs && xs.length ? xs.join(", ") : "—");
const fmtValue = (v) => (v === null || v === undefined ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v));

// The translated sentence for a summary / decision code and its params.
// Times, lists and removed-channel objects are formatted here so the
// catalogs hold plain {placeholders}.
export function summaryText(code, params = {}) {
  const p = { ...params };
  for (const k of ["free_at", "last_fired_at", "until"]) if (k in p) p[k] = when(p[k]);
  if (Array.isArray(p.channels)) p.channels = list(p.channels);
  if (Array.isArray(p.muted)) p.muted = list(p.muted);
  if (Array.isArray(p.removed)) p.removed = list(p.removed.map((r) => (typeof r === "string" ? r : `${r.channel} (${r.window || "?"})`)));
  if (p.failed && typeof p.failed === "object") p.failed = list(Object.keys(p.failed));
  if ("value" in p) p.value = fmtValue(p.value);
  let text = t(`trace.summary.${code}`, p);
  if (text === `trace.summary.${code}`) text = t("trace.summary.other", { code });
  if (p.muted && (code === "sent" || code === "partial" || code === "pending")) text += " " + t("trace.summary.mutedSuffix", p);
  return text;
}

export function stepText(step) {
  const p = { ...step };
  if (step.gate === "snooze" && step.snooze) Object.assign(p, step.snooze, { until: when(step.snooze.until), reason: step.snooze.reason || "—" });
  for (const k of ["free_at", "last_fired_at"]) if (k in p) p[k] = when(p[k]);
  if (Array.isArray(p.removed)) p.removed = list(p.removed.map((r) => (typeof r === "string" ? r : `${r.channel} (${r.window || "?"}, ${t(`trace.quietBy.${r.by}`)})`)));
  if (Array.isArray(p.routed)) p.routed = list(p.routed);
  if ("value" in p) p.value = fmtValue(p.value);
  const key = p.reserved_by ? "trace.step.throttleReserved" : `trace.step.${step.gate}`;
  const text = t(key, p);
  return text === key ? step.gate : text;
}

function eventText(e) {
  const p = e.params || {};
  if (e.kind === "rule") return t("trace.event.transition", { from: p.from || "—", to: p.to, detail: p.detail ? ` — ${p.detail}` : "" });
  if (e.kind === "fired") return t("trace.event.fired", { source: p.source || "—" });
  if (e.kind === "decision") return summaryText(e.code, p);
  if (e.kind === "attempt") {
    return t("trace.event.attempt", { channel: p.channel, n: p.attempt_no, outcome: e.code, ms: p.duration_ms })
      + (p.error ? ` — ${p.error}` : "");
  }
  if (e.kind === "acknowledged") return t("trace.event.acknowledged", { by: p.by || "—" });
  if (e.kind === "escalated") return t("trace.event.escalated");
  return e.code;
}

export function AlertExplanation({ id, refresh = 0 }) {
  const [trace, setTrace] = useState(null);
  const [error, setError] = useState(null);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    setTrace(null); setError(null);
    if (!id) return undefined;
    const ctrl = new AbortController();
    api.get(`/v1/log/${encodeURIComponent(id)}/trace`, null, { signal: ctrl.signal })
      .then((data) => {
        if (ctrl.signal.aborted) return;
        // A 200 that is not a trace of this alert is an error the operator
        // can retry, not an endless spinner (readiness review RR-12).
        if (data && data.id === id && data.summary && Array.isArray(data.timeline)) setTrace(data);
        else setError(new Error(t("trace.invalid")));
      })
      .catch((e) => { if (e && e.name !== "AbortError") setError(e); });
    return () => ctrl.abort();
  }, [id, refresh, retry]);

  if (error) return html`<${StaleBanner} error=${error} label=${t("trace.loadError")} onRetry=${() => setRetry((n) => n + 1)} />`;
  if (!trace) return html`<${Spinner} />`;
  const rule = trace.rule;
  const values = rule ? Object.entries(rule.values || {}) : [];
  const steps = trace.decision ? trace.decision.steps : [];
  return html`<section class="trace" aria-label=${t("trace.title")}>
    <h3 class="why-h">${t("trace.inShort")}</h3>
    <p class="trace-summary" data-code=${trace.summary.code}>${summaryText(trace.summary.code, trace.summary.params)}</p>
    ${trace.recorded ? null : html`<p class="muted small">${t("trace.reconstructed")}</p>`}

    ${rule ? html`<h3 class="why-h">${t("trace.rule")}</h3>
      ${rule.recorded === false && trace.recorded ? html`<p class="muted small">${t("trace.ruleReconstructed")}</p>` : null}
      ${rule.phase === "recovery" ? html`<p class="small">${t("trace.recoveryPhase")}</p>` : null}
      <dl class="kv">
        <dt>${t("trace.ruleName")}</dt><dd><a href=${`#/rules/${rule.id}`}>${rule.name}</a>${rule.instance ? html` <span class="chip">${rule.instance}</span>` : null}</dd>
        ${rule.condition ? html`<dt>${t("trace.condition")}</dt><dd class="mono small">${rule.condition}</dd>` : null}
        ${rule.condition_now ? html`<dt>${t("trace.conditionNow")}</dt><dd class="mono small">${rule.condition_now}</dd>` : null}
        ${rule.recovery ? html`<dt>${t("trace.recovery")}</dt><dd class="mono small">${rule.recovery}</dd>` : null}
        ${rule.persist_n ? html`<dt>${t("trace.persist")}</dt><dd>${rule.persist_n}</dd>` : null}
      </dl>
      ${values.length ? html`<table class="tbl compact trace-values">
        <thead><tr><th>${t("trace.variable")}</th><th>${t("trace.value")}</th><th>${t("trace.age")}</th><th>${t("trace.state")}</th></tr></thead>
        <tbody>${values.map(([name, v]) => html`<tr key=${name}>
          <td class="mono small">${name}</td><td class="mono small">${fmtValue(v.value)}</td>
          <td>${v.age_sec !== undefined && v.age_sec !== null ? fmtSeconds(v.age_sec) : "—"}</td>
          <td>${v.state ? html`<span class=${`badge plain ${v.state === "fresh" ? "ok" : "warning"}`}>${t(`trace.valueState.${v.state}`)}</span>` : "—"}</td>
        </tr>`)}</tbody></table>` : null}
      ${rule.values_omitted ? html`<p class="muted small">${t("trace.valuesOmitted", { n: rule.values_omitted })}</p>` : null}` : null}

    ${trace.decision ? html`<h3 class="why-h">${t("trace.decision")}</h3>
      <p class="small">${t("trace.routedKept", { routed: list(trace.decision.routed), kept: list(trace.decision.channels) })}</p>
      ${steps.length ? html`<ol class="trace-steps">${steps.map((s, i) => html`<li key=${i} class=${s.ok ? "" : "crit"}>${stepText(s)}</li>`)}</ol>`
        : html`<p class="muted small">${t("trace.noGate")}</p>`}` : null}

    <h3 class="why-h">${t("trace.timeline")}</h3>
    <ol class="trace-timeline">${trace.timeline.map((e, i) => html`<li key=${i}>
      <span class="muted small" title=${e.at}>${fmtDateTime(e.at)}</span> ${eventText(e)}</li>`)}</ol>
    <p class="small"><a href=${`#/log?id=${encodeURIComponent(trace.id)}`}>${t("trace.permalink")}</a></p>
  </section>`;
}
