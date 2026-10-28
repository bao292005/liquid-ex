"""``POST /api/stress`` (plan F3): a V4 position through the shape of a past crash.

A separate router so it can be mounted with one line in ``main.py``::

    from liqex.api import stress_routes
    app.include_router(stress_routes.router)

Body: ``{address? | sample?, scenario: "oct2025" | "jan2026", spoke?, compare_spokes?}``. The body is
checked by the tool registry's validator (:func:`liqex.copilot.tools.validate_stress_request`) before
anything reads the chain. Every error leaves as ``{"error": {"code", "message"}}``.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from liqex.api import service
from liqex.chain.rpc import RpcError
from liqex.copilot import stress_service, tools

log = logging.getLogger("liqex.api.stress")
router = APIRouter()


def get_deps() -> tools.Deps:
    """Production dependencies; tests replace this with ``app.dependency_overrides``."""
    return tools.Deps()


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def _run(clean: dict[str, Any], deps: tools.Deps) -> dict:
    return service.limited(stress_service.stress_view)(
        clean["address"],
        clean["sample"],
        clean["scenario"],
        spoke=clean["spoke"],
        compare_spokes=clean["compare_spokes"],
        deps=deps,
    )


@router.post("/api/stress")
async def stress(request: Request, deps: Annotated[tools.Deps, Depends(get_deps)]):
    try:
        body = await request.json()
    except ValueError:
        return _error(422, "invalid_request", "Thân yêu cầu phải là JSON.")
    try:
        clean = tools.validate_stress_request(body)
        return await run_in_threadpool(_run, clean, deps)
    except tools.ToolError as exc:
        return _error(422, exc.code, exc.message)
    except stress_service.StressError as exc:
        return _error(exc.status, exc.code, exc.message)
    except service.ApiError as exc:
        return _error(exc.status, exc.code, exc.message)
    except RpcError:
        log.warning("rpc error in /api/stress", exc_info=True)
        return _error(502, "rpc_error", "Không đọc được dữ liệu từ nhà cung cấp RPC. Hãy thử lại sau ít phút.")
    except Exception:
        log.exception("stress failed")
        return _error(500, "internal", "Lỗi nội bộ. Chi tiết nằm trong nhật ký của máy chủ.")
