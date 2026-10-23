"""Persistent cache for historical RPC reads.

Results of ``eth_call`` at a finalized block are immutable, so they can be cached
forever. This is what makes the whole project viable on a free RPC tier: a single
position reconstruction costs 20-40 calls, and a cohort study re-reads the same
reserve configs and prices thousands of times.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS eth_call (
    block     INTEGER NOT NULL,
    to_addr   TEXT    NOT NULL,
    calldata  TEXT    NOT NULL,
    result    TEXT,
    PRIMARY KEY (block, to_addr, calldata)
);
CREATE TABLE IF NOT EXISTS logs (
    address    TEXT    NOT NULL,
    topic0     TEXT    NOT NULL,
    from_block INTEGER NOT NULL,
    to_block   INTEGER NOT NULL,
    payload    TEXT    NOT NULL,
    PRIMARY KEY (address, topic0, from_block, to_block)
);
"""


def default_data_dir() -> Path:
    return Path(os.environ.get("LIQEX_DATA_DIR", "./data")).resolve()


class CallCache:
    """Thread-safe SQLite cache keyed by (block, target, calldata).

    A cached NULL result means "the node returned empty data at this block", which
    is a legitimate answer (e.g. reading a reserve that did not exist yet) and is
    worth caching so we do not retry it.
    """

    def __init__(self, path: Path | str | None = None) -> None:
        if path is None:
            data_dir = default_data_dir()
            data_dir.mkdir(parents=True, exist_ok=True)
            path = data_dir / "cache.sqlite"
        self.path = Path(path)
        self._local = threading.local()
        with self._conn() as conn:
            conn.executescript(_SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, isolation_level=None, timeout=30.0)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = conn
        return conn

    # -- eth_call ---------------------------------------------------------

    def get_call(self, block: int, to_addr: str, calldata: str) -> bytes | None | object:
        """Return cached bytes, ``None`` for a cached-empty result, or MISS."""
        row = (
            self._conn()
            .execute(
                "SELECT result FROM eth_call WHERE block=? AND to_addr=? AND calldata=?",
                (block, to_addr.lower(), calldata.lower()),
            )
            .fetchone()
        )
        if row is None:
            return MISS
        return None if row[0] is None else bytes.fromhex(row[0])

    def put_call(self, block: int, to_addr: str, calldata: str, result: bytes | None) -> None:
        self._conn().execute(
            "INSERT OR REPLACE INTO eth_call (block, to_addr, calldata, result) VALUES (?,?,?,?)",
            (block, to_addr.lower(), calldata.lower(), None if result is None else result.hex()),
        )

    # -- logs -------------------------------------------------------------

    def get_logs(self, address: str, topic0: str, from_block: int, to_block: int) -> str | None:
        row = (
            self._conn()
            .execute(
                "SELECT payload FROM logs WHERE address=? AND topic0=? AND from_block=? AND to_block=?",
                (address.lower(), topic0.lower(), from_block, to_block),
            )
            .fetchone()
        )
        return row[0] if row else None

    def put_logs(
        self, address: str, topic0: str, from_block: int, to_block: int, payload: str
    ) -> None:
        self._conn().execute(
            "INSERT OR REPLACE INTO logs (address, topic0, from_block, to_block, payload)"
            " VALUES (?,?,?,?,?)",
            (address.lower(), topic0.lower(), from_block, to_block, payload),
        )

    def stats(self) -> dict[str, int]:
        conn = self._conn()
        return {
            "eth_call": conn.execute("SELECT COUNT(*) FROM eth_call").fetchone()[0],
            "logs": conn.execute("SELECT COUNT(*) FROM logs").fetchone()[0],
        }


class _Miss:
    def __repr__(self) -> str:
        return "MISS"

    def __bool__(self) -> bool:
        return False


MISS = _Miss()
"""Sentinel distinguishing "not cached" from "cached as empty"."""
