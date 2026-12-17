"""HTTP-слой: middleware (request_id + access-log), обработчики ошибок, роутеры."""

from __future__ import annotations

import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.core.config import get_settings
from app.core.log_config import get_logger, request_id_ctx, setup_logging

logger = get_logger("app.request")


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(
        settings.log_level,
        settings.log_json,
        color=settings.log_color,  # type: ignore[arg-type]
    )

    app = FastAPI(
        title="File Formats API",
        version="1.0.0",
        description="Определение форматов файлов в директории",
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        token = request_id_ctx.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.exception(
                "unhandled error",
                extra={
                    "http_method": request.method,
                    "http_path": request.url.path,
                    "elapsed_ms": elapsed_ms,
                },
            )
            request_id_ctx.reset(token)
            return JSONResponse(
                status_code=500,
                content={"detail": "Internal Server Error", "request_id": request_id},
            )

        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        logger.info(
            "request finished",
            extra={
                "http_method": request.method,
                "http_path": request.url.path,
                "http_status": response.status_code,
                "elapsed_ms": elapsed_ms,
                "client_ip": request.client.host if request.client else None,
            },
        )
        response.headers["X-Request-ID"] = request_id
        request_id_ctx.reset(token)
        return response

    app.include_router(router)
    logger.info("application started", extra={"app": settings.app_name})
    return app


app = create_app()


if __name__ == "__main__":
    # Позволяет запускать как `python -m app.main` без знания флагов uvicorn.
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
