# Deploy

- `docker/`：Dockerfile、Compose 和容器环境变量模板。
- `monitoring/`：Prometheus 采集配置。

从仓库根目录启动：

```powershell
Set-Location backend
uv sync
uv run python -m app.cli init-secrets
Set-Location ..
docker compose --env-file deploy/docker/.env.docker -f deploy/docker/compose.yaml up --build
```
