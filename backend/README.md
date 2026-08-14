# Backend

这里集中放置 FastAPI、LangGraph、数据库迁移、知识库、评测和测试代码。

常用命令都从本目录执行：

```powershell
uv sync
uv run python -m app.cli init-secrets
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
uv run langgraph dev
uv run coverage run -m unittest discover -s tests -v
uv run coverage report
```

`init-secrets` 会补齐仓库根目录的开发密钥、迁移旧 Docker 配置并同步数据库地址，
但不会覆盖已有有效密钥，也不会输出密钥值。
