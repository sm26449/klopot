// Keep a page current without a Refresh click: run `reload` when an alert
// fires, when the stream comes back after a drop, when the tab is shown again,
// and once a minute (what sends no frame: an acknowledgement made elsewhere, a
// snooze that ended).
//
// `reload` returns a promise. Runs never overlap (makeSingleFlight): a signal
// during a run starts one more when it settles, so an older answer can never
// land on top of a newer one.
import { useEffect, useRef } from "./h.js";
import { makeCoalescer, makeSingleFlight } from "./coalesce.js";
import { openStream } from "./ws.js";

const EVERY_MS = 60000;

export function useLiveRefresh(reload) {
  const latest = useRef(reload);
  latest.current = reload;
  useEffect(() => {
    if (typeof WebSocket === "undefined") return undefined;
    const flight = makeSingleFlight();
    let stopped = false;
    const run = () => Promise.resolve(latest.current()).catch(() => {}).then(() => {
      if (flight.settle() && !stopped) run();
    });
    const signal = makeCoalescer(() => { if (!stopped && flight.request()) run(); }, 400);
    const whenShown = () => { if (document.visibilityState !== "hidden") signal.trigger(); };
    const stream = openStream("/v1/stream/notifications", {
      onMessage: (f) => { if (f && f.type === "notification") signal.trigger(); },
      onReopen: signal.trigger,
    });
    document.addEventListener("visibilitychange", whenShown);
    const timer = setInterval(whenShown, EVERY_MS);
    return () => {
      stopped = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", whenShown);
      signal.cancel();
      stream.close();
    };
  }, []);
}
