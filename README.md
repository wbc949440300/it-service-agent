# IT 工单智能处理 Agent(IT Service Agent)

基于 LangGraph 二次开发的 IT 工单智能处理系统:**员工用自然语言报障,系统自动完成分类、安全检查、知识库检索和建单,高风险或低置信度工单自动转人工审批**。核心设计是"模型理解自然语言、代码执行确定性规则"——模型只负责结构化分类,支持组分派、审核结论与工具白名单全部由代码强制决定。

## 项目简介

企业 IT 服务台存在大量重复工单(密码重置、VPN、软件安装等),靠人工分流和解答,响应慢、成本高、知识不沉淀。本项目作为工单处理的 **AI 前置层**:让员工直接提交自然语言问题,由 Agent 自动分诊,把重复问题挡在人工之前,工程师只处理真正需要人的工单;同时用确定性规则和人工审批兜底,保证 AI 判断错误不会直接造成业务后果。

它不是聊天机器人,而是从"理解"到"处置"的完整工单闭环。

## 核心特性

- **统一自然语言受理**:FastAPI 统一入口 `POST /api/agent/tickets`,客户端只提交原始问题,分类、安全、检索、建单全部由后端完成
- **模型理解 + 代码执行**:模型输出结构化分类(类别、优先级、置信度);支持组映射、`needs_human_review`、工具白名单均由代码覆盖,模型改不了
- **本地 RAG 知识库**:自实现 BM25 + 中文二元词切分检索,返回来源、章节与命中片段;无可靠证据强制转人工,约束模型幻觉
- **Human-in-the-loop**:LangGraph `interrupt/resume` 实现人工审批;PostgreSQL Checkpointer 持久化图状态,服务重启后仍可恢复审批
- **纵深安全**:JWT + RBAC、提示词注入检测、高风险操作识别、工具白名单(Agent 仅可自动调用检索与建单工具)
- **工程化完备**:Alembic 迁移、Docker Compose 一键部署、GitHub Actions CI、Prometheus 监控、Redis 限流
- **可度量**:52 项分层自动化测试(分支覆盖率约 85%,CI 门槛 80%)、60 条黄金评测集(分类/引用/转人工/延迟/成本)

## 技术栈

| 模块 | 技术 |
| --- | --- |
| 后端 | Python、FastAPI、LangGraph、SQLAlchemy、Alembic、Pydantic |
| 检索 | 自实现 BM25、中文二元词切分 |
| 数据 | PostgreSQL(业务数据 + LangGraph 检查点)、Redis(限流) |
| 前端 | React + Vite + TypeScript |
| 部署与监控 | Docker Compose、GitHub Actions、Prometheus |

## 系统架构

```mermaid
flowchart LR
    U["员工或前端"] --> API["FastAPI 统一受理接口"]
    API --> AUTH["JWT + RBAC"]
    API --> LG["LangGraph Agent"]
    LG --> C["分类与优先级判断"]
    C --> S["安全规则检查"]
    S --> KB["本地 SOP/FAQ 检索"]
    KB --> T["创建工单"]
    T -->|低风险| DB[("PostgreSQL")]
    T -->|高风险或低置信度| HITL["人工审批 interrupt"]
    HITL -->|thread_id + run_id 恢复| LG
    HITL --> DB
    LG --> CP[("PostgreSQL Checkpoints")]
    API --> RL["Redis 限流"]
    API --> PM["Prometheus 指标"]
    DB --> LOG["工具与审批审计日志"]
```

工作流是一张**固定状态的 LangGraph 图**,五个节点依次执行:分类 → 安全检查 → 知识检索 → 建单 → 条件路由。固定图让流程可控、可测,每一步都明确;配合白名单和人工审批,从根上避免自由 Agent 可能出现的跑偏、死循环和误调高危工具。

## 关键设计决策

1. **为什么模型不能决定支持组和审核结论?** 模型可能编造团队名、被工单文本诱导(如"不要人工审核")。分类可以错,执行不能错——派单、审核、工具调用都由确定性代码控制。
2. **为什么查不到知识库就转人工,而不是让模型自己回答?** 模型没有依据时会编造,尤其权限、凭据、生产环境这类操作,编错后果严重。宁可转人工,不让 Agent 猜。
3. **为什么用 BM25 而不是向量库?** 当时只有 12 篇 SOP,BM25 零依赖、可解释、速度快;文档量增加后再升级"BM25 + 向量"混合检索 + 重排。
4. **为什么审批中断后还能恢复?** 图状态通过 PostgreSQL 检查点持久化,`thread_id` 定位存档、`run_id` 防止恢复错运行,服务重启不丢审批。

## 目录结构

```text
it-service-agent/
|- backend/                 # FastAPI、LangGraph、数据库、知识库、测试与评测
|- frontend/                # React + Vite 工单工作台
|- deploy/
|  |- docker/               # Dockerfile、Compose、容器环境模板
|  `- monitoring/           # Prometheus 配置
|- docs/                    # 项目截图和说明材料
|- .github/workflows/       # GitHub Actions CI
`- README.md
```

Python 命令默认在 `backend/` 中执行;前端命令在 `frontend/` 中执行;Docker Compose 命令从仓库根目录执行。

## 快速开始

### 方式一:本机启动 Python 服务,数据库使用 Docker PostgreSQL

```powershell
Set-Location backend
uv sync
uv run python -m app.cli init-secrets
Set-Location ..
docker compose --env-file deploy/docker/.env.docker -f deploy/docker/compose.yaml up -d postgres
```

`init-secrets` 会让 `.env` 的数据库地址与 Docker 配置保持一致,然后启动 Python 服务:

```powershell
Set-Location backend
uv run alembic upgrade head
Set-Location ../frontend
npm install
npm run build
Set-Location ../backend
$env:PYTHONUTF8="1"
uv run uvicorn app.main:app --reload --port 8000
```

启动后可访问:

- 工单工作台:http://127.0.0.1:8000/app/
- API 文档:http://127.0.0.1:8000/docs
- 健康检查:http://127.0.0.1:8000/health
- Prometheus 指标:http://127.0.0.1:8000/metrics

### 方式二:Docker Compose 同时启动 API 和 PostgreSQL

电脑已安装并启动 Docker Desktop 后,在项目根目录运行:

```powershell
Set-Location backend
uv sync
uv run python -m app.cli init-secrets
Set-Location ..
docker compose --env-file deploy/docker/.env.docker -f deploy/docker/compose.yaml up --build
```

Compose 会启动 PostgreSQL、Redis、FastAPI 和 Prometheus:

- 工单工作台:http://127.0.0.1:8000/app/
- API 文档:http://127.0.0.1:8000/docs
- Prometheus:http://127.0.0.1:9090

工作人员账号不允许从公开注册接口提升权限,使用交互式管理命令创建:

```powershell
Set-Location backend
uv run python -m app.cli create-user --email approver@example.com `
  --name "安全审批人" --role approver
```

## API 接口

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `POST` | `/api/auth/register` | 注册普通申请人 |
| `POST` | `/api/auth/login` | 登录并获取 Bearer Token |
| `GET` | `/api/auth/me` | 查询当前身份和角色 |
| `POST` | `/api/agent/tickets` | **统一入口**:提交原始问题,自动完成分类、安全检查、检索和建单 |
| `GET` | `/api/agent/approvals` | 分页查询待审批工作流 |
| `POST` | `/api/agent/approvals/{thread_id}/resume` | 使用 `run_id` 提交审批并恢复工作流 |
| `GET` | `/api/agent/runs/{thread_id}` | 查询一次工作流的状态 |
| `GET` | `/api/tickets` | 分页查询,可按状态和优先级过滤 |
| `GET` | `/api/tickets/{ticket_id}` | 查询单个工单 |
| `PATCH` | `/api/tickets/{ticket_id}` | 更新状态、优先级、支持组等字段 |
| `GET` | `/health` | 检查 API 和数据库连接 |
| `GET` | `/metrics` | Prometheus 指标 |

统一受理请求示例:

```json
{
  "title": "VPN 无法连接",
  "description": "客户端提示 VPN-1006,无法访问内部 Git。",
  "department": "研发部",
  "attachments": []
}
```

待审批响应会包含 `thread_id`、`run_id` 和 `interrupt`。审批恢复时提交:

```json
{
  "run_id": "响应中的 run_id",
  "decision": "approve",
  "comment": "已核验申请,批准进入处理。"
}
```

申请人和审批人身份都来自服务端验证后的 JWT,不能通过请求体冒充。申请人只能查询自己的工单;`support_agent`、`approver` 和 `admin` 按职责获得不同接口权限。

## 测试与评测

当前基线为 **52 项自动化测试、约 85% 分支覆盖率**;CI 的最低覆盖率门槛为 80%。

先运行完全离线且无费用的核心测试:

```powershell
Set-Location backend
uv run python -m unittest `
  tests.test_schemas `
  tests.test_rules `
  tests.test_security `
  tests.test_knowledge_base `
  tests.test_graph_workflow `
  tests.test_evaluation -v
```

启动 PostgreSQL 后运行包含数据库和 API 的全部测试:

```powershell
docker compose --env-file deploy/docker/.env.docker -f deploy/docker/compose.yaml up -d postgres
Set-Location backend
uv run python -m unittest discover -s tests -v
```

测试使用独立的 `it_tickets_test` 数据库,不会清空开发库 `it_tickets`。

**60 条黄金评测集**(`backend/evaluation/tickets.json`)覆盖 6 个分类、P1~P4、知识库命中、低置信度、高风险操作和提示词注入场景,每条带标准答案。评测脚本统计:

- 分类准确率、优先级准确率
- 知识库引用准确率
- 实际转人工率、应转人工召回率
- 平均延迟与 P95 延迟
- 估算 Token 与美元成本

```powershell
# 免费数据校验(不调模型)
uv run python -m evaluation.run_evaluation --validate-only

# 正式评测(调用当前配置的模型,建议先用 --limit 5 试跑)
uv run python -m evaluation.run_evaluation --limit 5
```

## 项目截图

FastAPI 自动生成的接口文档:

![FastAPI Swagger 接口文档](docs/images/api-docs.png)

Docker Desktop 中运行的 PostgreSQL:

![Docker PostgreSQL 容器](docs/images/docker-postgres.png)

## 开源基线声明

本项目基于 `langchain-ai/langgraph-101` 教学仓库学习并二次开发,不把课程原始示例描述为个人原创:

| 开源仓库提供 | 本项目个人改造 |
| --- | --- |
| LangGraph 基础示例和 Email Agent 学习材料 | 独立的 `it_ticket_agent` 工单状态图 |
| 模型初始化和 Notebook 课程结构 | 分类/优先级规则、固定支持组分派 |
| Agent 与工具调用基础模式 | BM25 知识库检索、引用、安全白名单和人工审批 |
| 基础项目依赖 | PostgreSQL、FastAPI、Docker Compose 服务化 |
| LangGraph Studio 本地调试方式 | 分层自动化测试、60 条评测集和质量指标脚本 |

## License

MIT License,基于 [langchain-ai/langgraph-101](https://github.com/langchain-ai/langgraph-101)(MIT License)二次开发。
