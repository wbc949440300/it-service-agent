"""统一的 API 异常类型和错误响应处理。"""

import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError


logger = logging.getLogger(__name__)


class AppError(Exception):
    """可预期的业务异常。"""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: object | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def error_body(code: str, message: str, details: object | None = None) -> dict:
    """生成所有失败接口共同使用的 JSON 格式。"""

    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    """将业务异常、参数错误和数据库异常注册到 FastAPI。"""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, error: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content=error_body(error.code, error.message, error.details),
            headers={"WWW-Authenticate": "Bearer"} if error.status_code == 401 else None,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, error: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=error_body(
                "validation_error",
                "请求参数校验失败",
                jsonable_encoder(error.errors()),
            ),
        )

    @app.exception_handler(IntegrityError)
    async def handle_integrity_error(
        _request: Request, error: IntegrityError
    ) -> JSONResponse:
        logger.exception("数据库约束校验失败", exc_info=error)
        return JSONResponse(
            status_code=409,
            content=error_body(
                "database_constraint_violation",
                "请求数据违反数据库约束",
            ),
        )

    @app.exception_handler(SQLAlchemyError)
    async def handle_database_error(
        _request: Request, error: SQLAlchemyError
    ) -> JSONResponse:
        logger.exception("数据库操作失败", exc_info=error)
        return JSONResponse(
            status_code=503,
            content=error_body(
                "database_unavailable",
                "数据库暂时不可用，请稍后重试",
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unknown_error(
        _request: Request, error: Exception
    ) -> JSONResponse:
        logger.exception("未处理的服务异常", exc_info=error)
        return JSONResponse(
            status_code=500,
            content=error_body("internal_error", "服务器内部错误"),
        )
