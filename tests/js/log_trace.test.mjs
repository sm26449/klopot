// Alert explanation (stage C2): the "in short" sentence, the gate steps and
// the rendered panel from GET /v1/log/{id}/trace.
import { test } from "node:test";
import assert from "node:assert/strict";
import { setupDom, mount, unmount, flush } from "./support/dom.mjs";

const { html } = await setupDom();
const { AlertExplanation, summaryText, stepText } = await import("../../app/admin_ui/static/views/log_trace.js");
const { setLang } = await import("../../app/admin_ui/static/lib/i18n.js");

const TRACE = {
  id: "ntf_1", recorded: true,
  summary: { code: "throttled", params: { last_fired_at: "2026-11-21T20:15:27Z", free_at: "2026-11-21T20:25:27Z", min_repeat_min: 10 } },
  rule: {
    id: 129, name: "backup_local_degraded_v1", instance: "", condition: 'var_age("infra.backup.ok") > 93600 OR NOT infra.backup.ok',
    condition_now: null, persist_n: 2, values: { "infra.backup.ok": { state: "missing" } },
    transitions: [{ at: "2026-11-21T20:10:27Z", from_state: "no_data", to_state: "pending", detail: null, instance: "" }],
  },
  decision: { routed: ["ui_default", "telegram_main"], channels: [], steps: [
    { gate: "throttle", ok: false, last_fired_at: "2026-11-21T20:15:27Z", free_at: "2026-11-21T20:25:27Z", min_repeat_min: 10 }] },
  deliveries: [], attempts: [],
  timeline: [
    { at: "2026-11-21T20:10:27Z", kind: "rule", code: "transition", params: { from: "no_data", to: "pending" } },
    { at: "2026-11-21T20:25:28Z", kind: "fired", code: "fired", params: { source: "engine" } },
    { at: "2026-11-21T20:25:28Z", kind: "decision", code: "throttled", params: { free_at: "2026-11-21T20:25:27Z" } },
  ],
  notes: [],
};

test("every summary code and gate has a sentence in both languages", () => {
  for (const lang of ["en", "ro"]) {
    setLang(lang);
    for (const code of ["sent", "partial", "failed", "pending", "throttled", "snoozed", "snoozed_channels", "below_gate",
      "quiet_hours", "no_route", "gated", "inhibited", "duplicate", "disabled", "unknown_type", "suppressed"]) {
      assert.ok(!summaryText(code, {}).startsWith("trace."), `${lang} ${code}`);
    }
    for (const gate of ["enabled", "snooze", "channel_snooze", "silencing", "throttle", "delivery_gate", "quiet_hours", "channels"]) {
      assert.notEqual(stepText({ gate, ok: false }), gate, `${lang} ${gate}`);
    }
  }
  setLang("en");
});

test("the sentence carries the details", () => {
  setLang("en");
  assert.match(summaryText("below_gate", { variable: "sun.up", value: 0, min: 1 }), /sun\.up = 0, below 1/);
  assert.match(summaryText("sent", { channels: ["ui"], muted: ["tg"] }), /Sent to ui\. Left out: tg/);
  assert.match(stepText({ gate: "quiet_hours", ok: true, removed: [{ channel: "tg", window: "22-07", by: "channel" }] }),
    /tg \(22-07, channel\)/);
  assert.match(summaryText("brand_new", {}), /Outcome: brand_new/);   // a newer server's code
});

test("the panel shows the summary, the missing value and the timeline", async () => {
  setLang("en");
  globalThis.fetch = async () => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => TRACE });
  window.fetch = globalThis.fetch;
  const root = mount(html`<${AlertExplanation} id="ntf_1" />`);
  await flush(50);
  const text = root.textContent;
  assert.match(text, /Held back by the repeat limit/);
  assert.match(text, /infra\.backup\.ok/);
  assert.match(text, /missing/);
  assert.match(text, /Rule: no_data → pending/);
  assert.ok(root.querySelector('a[href="#/rules/129"]'));
  assert.ok(root.querySelector('a[href="#/log?id=ntf_1"]'));
  unmount(root);
});

const serve = (body) => {
  globalThis.fetch = async () => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => body });
  window.fetch = globalThis.fetch;
};

test("an answer that is not a trace shows an error with retry, not an endless spinner (RR-12)", async () => {
  setLang("en");
  serve({ id: "ntf_1", recorded: true });
  const root = mount(html`<${AlertExplanation} id="ntf_1" />`);
  await flush(50);
  assert.doesNotMatch(root.textContent, /Loading/);
  assert.match(root.textContent, /could not be loaded/);
  assert.ok([...root.querySelectorAll("button")].some((b) => /retry/i.test(b.textContent)));
  unmount(root);
});

test("a recovery notice, a rule rebuilt from today's data and omitted values are said so (RR-08)", async () => {
  setLang("en");
  serve({ ...TRACE, rule: { ...TRACE.rule, recorded: false, phase: "recovery", recovery: "x < 75", values_omitted: 3 } });
  const root = mount(html`<${AlertExplanation} id="ntf_1" />`);
  await flush(50);
  const text = root.textContent;
  assert.match(text, /was not recorded with this alert/);
  assert.match(text, /recovery notice/);
  assert.match(text, /Recovery condition/);
  assert.match(text, /x < 75/);
  assert.match(text, /3 more variables/);
  unmount(root);
});

test("both quiet windows are named when both muted the channel (RR-07)", () => {
  setLang("en");
  assert.match(stepText({ gate: "quiet_hours", ok: false, removed: [{ channel: "tg", window: "22-07 + 23-06", by: "both" }] }),
    /tg \(22-07 \+ 23-06, template \+ channel\)/);
});
