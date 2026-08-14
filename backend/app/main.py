"""IT Ticket Agent 的 FastAPI 服务入口。"""

import os
import mimetypes
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.auth import router as auth_router
from app.api.agent import router as agent_router
from app.api.tickets import router as tickets_router
from app.db.session import create_database_tables, get_db
from app.errors import error_body, register_exception_handlers
from app.observability import register_observability
from app.security.auth import jwt_secret
from app.services.agent_workflow import setup_checkpoint_tables


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """启动时初始化 LangGraph 检查点；应用表默认由 Alembic 管理。"""

    if os.getenv("AUTO_CREATE_TABLES", "false").lower() == "true":
        create_database_tables()
    jwt_secret()
    setup_checkpoint_tables()
    yield


app = FastAPI(
    title="IT Ticket Agent API",
    version="0.4.0",
    description="带身份认证、审批恢复和可观测性的 IT 智能工单系统",
    lifespan=lifespan,
    # 使用本地 Swagger/ReDoc 资源，避免 CSP 拦截外部 CDN 导致文档页空白。
    docs_url=None,
    redoc_url=None,
)
#报错统一处理
register_exception_handlers(app)

register_observability(app)
#挂载分接口
app.include_router(auth_router)
app.include_router(agent_router)
app.include_router(tickets_router)


@app.get("/health", tags=["系统"], summary="健康检查")
def health_check(session: Annotated[Session, Depends(get_db)]):
    """同时检查 API 进程和数据库连接是否可用。"""

    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content=error_body(
                "database_unavailable",
                "API 正常运行，但数据库连接失败",
            ),
        )
    return {"status": "ok", "database": "connected"}


FRONTEND_DIST = os.path.join(os.path.dirname(__file__), "static")
if os.path.isdir(FRONTEND_DIST):
    # Windows 的 MIME 注册表可能把 .js 识别成 text/plain，模块脚本会被浏览器拒绝。
    mimetypes.add_type("text/javascript", ".js")
    app.mount("/app", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")


SWAGGER_UI_DIR = os.path.join(os.path.dirname(__file__), "swagger_ui")
if os.path.isdir(SWAGGER_UI_DIR):
    mimetypes.add_type("text/javascript", ".js")
    app.mount("/swagger-ui", StaticFiles(directory=SWAGGER_UI_DIR), name="swagger-ui")


@app.get("/docs", include_in_schema=False)
def custom_swagger_ui_html():
    """从本地加载 Swagger UI 资源，保证文档页不受外网和 CSP 影响。"""
    return get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title=f"{app.title} - Swagger UI",
        swagger_js_url="/swagger-ui/swagger-ui-bundle.js",
        swagger_css_url="/swagger-ui/swagger-ui.css",
        swagger_favicon_url="/swagger-ui/favicon-32x32.png",
    )


@app.get("/redoc", include_in_schema=False)
def custom_redoc_html():
    """从本地加载 ReDoc 资源。"""
    return get_redoc_html(
        openapi_url=app.openapi_url,
        title=f"{app.title} - ReDoc",
        redoc_js_url="/swagger-ui/redoc.standalone.js",
    )

#重定向 / -> /app/
@app.get("/", include_in_schema=False)
def frontend_redirect():
    return RedirectResponse(url="/app/")
