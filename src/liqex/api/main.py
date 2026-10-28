"""FastAPI app: thin routes over :mod:`liqex.api.service`, plus the built React UI.

Every error leaves as ``{"error": {"code": ..., "message": ...}}`` with a message that is safe to
show. There is no authentication: it is meant to run on the local machine (it binds to 127.0.0.1
by default), because every request can spend the operator's RPC quota.
"""

from __future__ import annotations

import logging
import os

from dotenv import load_dotenv
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from liqex.api import service, stress_routes
from liqex.api.copilot_routes import router as copilot_router
from liqex.api.service import ROOT, ApiError
from liqex.chain.rpc import RpcError

load_dotenv(ROOT / ".env")
log = logging.getLogger("liqex.api")

WEB_DIST = ROOT / "web" / "dist"

app = FastAPI(
    title="Liquidation Explainer API",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)
app.include_router(copilot_router)
app.include_router(stress_routes.router)


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


@app.exception_handler(ApiError)
def _api_error(_: Request, exc: ApiError) -> JSONResponse:
    return error(exc.status, exc.code, exc.message)


@app.exception_handler(RpcError)
def _rpc_error(_: Request, exc: RpcError) -> JSONResponse:
    log.warning("rpc error: %s", exc)
    return error(
        502,
        "rpc_error",
        "Không đọc được dữ liệu từ nhà cung cấp RPC (có thể đang quá tải hoặc mất mạng). "
        "Hãy thử lại sau ít phút.",
    )


@app.exception_handler(RequestValidationError)
def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    fields = ", ".join(".".join(str(p) for p in e["loc"][1:]) or "body" for e in exc.errors())
    return error(422, "invalid_request", f"Tham số không hợp lệ: {fields}.")


@app.exception_handler(Exception)
def _unexpected(_: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled error")
    return error(500, "internal", "Lỗi nội bộ. Chi tiết nằm trong nhật ký của máy chủ.")


# -- routes ---------------------------------------------------------------


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "rpc_configured": bool(os.environ.get("ALCHEMY_RPC_URL"))}


@app.get("/api/meta")
def meta() -> dict:
    return service.meta()


@app.get("/api/wallet/{address}/liquidations")
def wallet_liquidations(
    address: str, window: str = "jan2026", days: int | None = Query(None)
) -> dict:
    return service.wallet_liquidations(address, window, days)


@app.get("/api/tx/{tx}/events")
def tx_events(tx: str) -> dict:
    return service.tx_events(tx)


@app.get("/api/liquidation/summary")
def liquidation_summary(
    tx: str, user: str | None = None, log_index: int | None = Query(None)
) -> dict:
    return service.liquidation_summary(tx, user, log_index)


@app.get("/api/case")
def case_detail(tx: str, user: str | None = None, log_index: int | None = Query(None)) -> dict:
    return service.case_detail(tx, user, log_index)


@app.get("/api/case/evidence")
def case_evidence(tx: str, user: str | None = None, log_index: int | None = Query(None)) -> dict:
    return service.case_evidence(tx, user, log_index)


@app.get("/api/case/timeline")
def case_timeline(user: str, block: int) -> dict:
    return service.case_timeline(user, block)


@app.get("/api/case/v4")
def case_v4(tx: str, user: str | None = None, log_index: int | None = Query(None)) -> dict:
    return service.case_v4(tx, user, log_index)


@app.get("/api/v4/wallet/{address}")
def v4_wallet(address: str) -> dict:
    return service.v4_wallet(address)


class SimulateBody(BaseModel):
    address: str
    spoke: str
    block: int
    moves: dict[int, float] = Field(default_factory=dict)
    """Percent price change per reserve id (``-30`` means a 30% fall)."""
    target_hf: float = 1.2


@app.post("/api/v4/simulate")
def v4_simulate(body: SimulateBody) -> dict:
    return service.v4_simulate(body.address, body.spoke, body.block, body.moves, body.target_hf)


# The built React UI (``npm run build`` in web/). Mounted last so /api routes win.
if WEB_DIST.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
