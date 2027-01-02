// Guarded one-at-a-time async action (audit UX-016).
//
// Side-effecting buttons (channel test, breaker reset, input restart, schedule
// test) left themselves enabled while the request was in flight, so a fast
// double-click fired the effect twice. useGuard() runs an action at most once at
// a time: a synchronous ref blocks a second activation before the first
// resolves (and before the disabled state has re-rendered), and `busy` disables
// the control. A second call while busy is a no-op and returns undefined.
import { useState, useRef, useCallback } from "./h.js";

export function useGuard() {
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const run = useCallback(async (fn) => {
    if (running.current) return undefined;
    running.current = true;
    setBusy(true);
    try {
      return await fn();
    } finally {
      running.current = false;
      setBusy(false);
    }
  }, []);
  return [busy, run];
}

// Acknowledge buttons in a list: the pressed one answers at once (disabled, ✓)
// instead of looking dead until the server replies. `run(id, fn)` ignores a
// second press on the same row. A success keeps the row marked until the reloaded
// list no longer offers the button; `fn` returns false on failure, which gives
// the button back.
export function useRowBusy() {
  const [ids, setIds] = useState(() => new Set());
  const running = useRef(new Set());
  const run = useCallback(async (id, fn) => {
    if (running.current.has(id)) return undefined;
    running.current.add(id);
    setIds(new Set(running.current));
    let done = false;
    try {
      done = (await fn()) !== false;
      return done;
    } finally {
      if (!done) {
        running.current.delete(id);
        setIds(new Set(running.current));
      }
    }
  }, []);
  return [ids, run];
}
