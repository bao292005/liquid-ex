// Pure helpers for the Simulate page's URL parameters: `move=reserveId:pct,...` and `target=1.2`.
// Anything malformed is skipped, never thrown: a hand-edited or chat-made link must not break the page.

export const MOVE_MIN = -80;
export const MOVE_MAX = 100;
export const TARGET_MIN = 1;
export const TARGET_MAX = 5;

export type Moves = Record<number, number>;

/** "3:-20,5:10" -> {3:-20, 5:10}. Bad pieces, out-of-range percents and zero moves are dropped; the last duplicate wins. */
export function parseMoves(raw: string | undefined): Moves {
  const out: Moves = {};
  if (!raw) return out;
  for (const piece of raw.split(",")) {
    const m = /^\s*(\d+)\s*:\s*([+-]?\d+(?:\.\d+)?)\s*$/.exec(piece);
    if (!m) continue;
    const id = Number(m[1]);
    const pct = Number(m[2]);
    if (!Number.isSafeInteger(id) || !Number.isFinite(pct) || pct < MOVE_MIN || pct > MOVE_MAX) continue;
    if (pct === 0) delete out[id];
    else out[id] = pct;
  }
  return out;
}

/** {5:10, 3:-20, 4:0} -> "3:-20,5:10" (sorted by reserve id, zero moves omitted). Empty string when nothing moved. */
export function serializeMoves(moves: Moves): string {
  return Object.entries(moves)
    .filter(([, v]) => Number.isFinite(v) && v !== 0)
    .map(([k, v]) => [Number(k), v] as const)
    .sort((a, b) => a[0] - b[0])
    .map(([k, v]) => `${k}:${v}`)
    .join(",");
}

/** "1.2" -> "1.2", "1" -> "1.0", "1.20" -> "1.2"; null when it is not a number in [1, 5]. */
export function parseTarget(raw: string | undefined): string | null {
  if (raw == null || raw.trim() === "") return null;
  const n = Number(raw.trim());
  if (!Number.isFinite(n) || n < TARGET_MIN || n > TARGET_MAX) return null;
  return Number.isInteger(n) ? n.toFixed(1) : String(n);
}

/** Keep only moves whose reserve exists in the position (a link may come from another wallet or spoke). */
export function restrictMoves(moves: Moves, reserveIds: number[]): Moves {
  const allowed = new Set(reserveIds);
  return Object.fromEntries(Object.entries(moves).filter(([k]) => allowed.has(Number(k)))) as Moves;
}
