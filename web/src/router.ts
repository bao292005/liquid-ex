// A tiny hash router: the URL carries the page and its parameters, so a refresh, the back button
// and a copied link all reopen the same view. Example: #/case?tx=0x…&user=0x…&log=101&tab=flow
import { useMemo, useSyncExternalStore } from "react";

export type Params = Record<string, string | undefined>;

const EVENT = "liqex:navigate";

function subscribe(cb: () => void) {
  window.addEventListener("hashchange", cb);
  window.addEventListener(EVENT, cb);
  return () => {
    window.removeEventListener("hashchange", cb);
    window.removeEventListener(EVENT, cb);
  };
}
const snapshot = () => window.location.hash;

export function href(path: string, params: Params = {}): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) q.set(k, v);
  const s = q.toString();
  return `#${path}${s ? `?${s}` : ""}`;
}

export function navigate(path: string, params: Params = {}, opts: { replace?: boolean } = {}) {
  const target = href(path, params);
  if (opts.replace) {
    window.history.replaceState(null, "", target);
    window.dispatchEvent(new Event(EVENT));
  } else {
    window.location.hash = target;
  }
  if (!opts.replace) window.scrollTo({ top: 0 });
}

export function useRoute(): { path: string; params: Params } {
  const hash = useSyncExternalStore(subscribe, snapshot);
  return useMemo(() => {
    const raw = hash.replace(/^#/, "") || "/";
    const [path, query = ""] = raw.split("?");
    const params: Params = {};
    new URLSearchParams(query).forEach((v, k) => {
      params[k] = v;
    });
    return { path: path || "/", params };
  }, [hash]);
}
