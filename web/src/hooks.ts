import { useEffect, useRef, useState } from "react";
import { ApiFailure, api, isAbort, type CaseRef, type EventRow, type Meta, type Summary } from "./api";

export type Async<T> =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "ok"; data: T }
  | { status: "error"; error: ApiFailure };

/** What `useAsync` returns: the state plus a way to try again. */
export type Retryable<T> = Async<T> & { retry: () => void };

/** Run `task` whenever `deps` change; stale answers are aborted and ignored. `null` means idle. */
export function useAsync<T>(task: ((signal: AbortSignal) => Promise<T>) | null, deps: unknown[]): Async<T> & { retry: () => void } {
  const [state, setState] = useState<Async<T>>({ status: "idle" });
  const [attempt, setAttempt] = useState(0);
  const taskRef = useRef(task);
  taskRef.current = task;

  useEffect(() => {
    const run = taskRef.current;
    if (!run) {
      setState({ status: "idle" });
      return;
    }
    const controller = new AbortController();
    setState({ status: "loading" });
    run(controller.signal).then(
      (data) => setState({ status: "ok", data }),
      (e: unknown) => {
        if (isAbort(e)) return;
        setState({
          status: "error",
          error: e instanceof ApiFailure ? e : new ApiFailure(0, "unknown", "Đã xảy ra lỗi không xác định."),
        });
      },
    );
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, attempt]);

  return { ...state, retry: () => setAttempt((n) => n + 1) };
}

export const eventKey = (e: Pick<EventRow, "tx" | "log_index">) => `${e.tx}:${e.log_index}`;
export const refOf = (e: EventRow): CaseRef => ({ tx: e.tx, user: e.user, logIndex: e.log_index });

export type SummaryState = { status: "loading" } | { status: "ok"; data: Summary } | { status: "error"; message: string };

/** Per-row figures (HF, debt, bonus...) arrive one by one, so the table shows at once. */
export function useSummaries(events: EventRow[], limit: number): Record<string, SummaryState> {
  const [map, setMap] = useState<Record<string, SummaryState>>({});
  useEffect(() => {
    let cancelled = false;
    for (const ev of events.slice(0, limit)) {
      const key = eventKey(ev);
      api.summary(refOf(ev)).then(
        (data) => !cancelled && setMap((m) => ({ ...m, [key]: { status: "ok", data } })),
        (e: unknown) =>
          !cancelled &&
          setMap((m) => ({
            ...m,
            [key]: { status: "error", message: e instanceof Error ? e.message : "Lỗi không xác định" },
          })),
      );
    }
    return () => {
      cancelled = true;
    };
  }, [events, limit]);
  return map;
}

let metaPromise: Promise<Meta> | null = null;

/** Window list and spoke names: tiny and constant, so fetched once. */
export function useMeta(): Async<Meta> {
  const [state, setState] = useState<Async<Meta>>({ status: "loading" });
  useEffect(() => {
    let alive = true;
    metaPromise ??= api.meta();
    metaPromise.then(
      (data) => alive && setState({ status: "ok", data }),
      (e: unknown) => {
        metaPromise = null;
        if (alive) setState({ status: "error", error: e instanceof ApiFailure ? e : new ApiFailure(0, "unknown", "Đã xảy ra lỗi không xác định.") });
      },
    );
    return () => {
      alive = false;
    };
  }, []);
  return state;
}
