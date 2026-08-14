# IT Service Agent

## 目录划分

```text
it-service-agent/
|- backend/                 # FastAPI、LangGraph、数据库、知识库、测试与评测
|- frontend/                # React + Vite 工单工作台
|- deploy/
|  |- docker/               # Dockerfile、Compose、容器环境模板
|  `- monitoring/           # Prometheus 配置
|- docs/                    # 项目截图和说明材料
|- notebooks/               # 上游 LangGraph 101 教学内容
|- .github/workflows/       # GitHub Actions CI
`- README.md
```

Python 命令默认在 `backend/` 中执行；前端命令在 `frontend/` 中执行；Docker Compose
命令从仓库根目录执行。三个目录内都提供了各自的简短 README。

本项目是在 LangGraph 101 示例基础上二次开发的 IT 智能工单 Agent。目前包含：

- 工单分类、优先级判断和支持组分派
- PostgreSQL 工单持久化和工具审计日志
- 本地 SOP/FAQ 知识库检索
- 高风险操作识别、提示词注入防护和人工审批
- FastAPI 统一 Agent 受理、审批恢复、工单查询和更新接口
- PostgreSQL LangGraph 检查点与 Alembic 数据库迁移
- React 工单工作台、JWT 身份认证和角色权限控制
- Redis 限流、Prometheus 指标、请求 ID、结构化日志和 GitHub Actions
- 60 条黄金评测工单、离线工作流测试和质量指标统计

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

工作流采用“模型理解自然语言，代码执行确定性规则”的边界：大模型给出初步分类，
支持组映射、人工审核、安全拦截和工具白名单由 Python 代码强制控制。

## 阶段 7：测试与评测

当前基线为 52 项自动化测试、85% 分支覆盖率；CI 的最低覆盖率门槛为 80%。

### 测试分层

| 层级 | 主要文件 | 是否调用模型/数据库 | 验证目标 |
| --- | --- | --- | --- |
| 数据契约 | `tests/test_schemas.py` | 否 | 必填字段、分类、优先级、置信度 |
| 业务与安全规则 | `tests/test_rules.py`、`tests/test_security.py` | 否 | 分派、审核、提示词注入、工具白名单 |
| 知识库 | `tests/test_knowledge_base.py` | 否 | 索引、来源、章节、无证据转人工 |
| Agent 工作流 | `tests/test_graph_workflow.py` | 否，使用假模型和假工具 | 分类到建单、分类到审批 |
| PostgreSQL/FastAPI | `tests/test_ticket_tools.py`、`tests/test_api.py` | 使用测试数据库 | 持久化、状态流转、HTTP 接口 |
| 人工审批 | `tests/test_human_approval.py` | 使用测试数据库 | interrupt 暂停、恢复和审批审计 |
| 统一 Agent API | `tests/test_agent_api.py` | 假模型 + 测试数据库 | 原始问题受理、审批列表、跨连接恢复 |
| 认证与可观测性 | `tests/test_auth_observability.py` | 使用测试数据库 | JWT、RBAC、数据隔离、限流和指标 |

先运行完全离线且无费用的核心测试：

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

启动 PostgreSQL 后运行包含数据库和 API 的全部测试：

```powershell
docker compose --env-file deploy/docker/.env.docker -f deploy/docker/compose.yaml up -d postgres
Set-Location backend
uv run python -m unittest discover -s tests -v
```

测试使用独立的 `it_tickets_test` 数据库，不会清空开发库 `it_tickets`。

### 60 条黄金评测集

评测数据位于 `evaluation/tickets.json`，覆盖 6 个分类、P1~P4、知识库命中、
低置信度、高风险操作和提示词注入。先做免费数据校验：

```powershell
uv run python -m evaluation.run_evaluation --validate-only
```

正式调用当前配置的模型评测全部 60 条：

```powershell
$env:LANGSMITH_TRACING="false"
uv run python -m evaluation.run_evaluation
```

首次试跑建议限制为 5 条，确认模型和费用配置后再跑完整数据集：

```powershell
uv run python -m evaluation.run_evaluation --limit 5
```

结果写入 `evaluation/results/latest.json`，该目录已被 Git 忽略。报告包含：

- 分类准确率和优先级准确率
- 知识库引用准确率
- 实际转人工率、应转人工召回率和拒答决策准确率
- 平均延迟和 P95 延迟
- 估算输入/输出 Token 与估算美元成本

成本是字符数估算值，不等于供应商账单。模型价格变化时可显式传入价格：

```powershell
uv run python -m evaluation.run_evaluation `
  --input-price-per-million 0.435 `
  --output-price-per-million 0.87
```

### API 示例

健康检查：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

注册并登录后提交原始问题：

```powershell
$register = @{
  email = "zhangsan@example.com"
  password = "replace-with-a-strong-password"
  full_name = "张三"
  department = "研发部"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/auth/register `
  -ContentType "application/json" -Body $register

$login = @{ email = "zhangsan@example.com"; password = "replace-with-a-strong-password" } | ConvertTo-Json
$session = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/auth/login `
  -ContentType "application/json" -Body $login

$body = @{
  title = "VPN 无法连接"
  description = "客户端提示 VPN-1006，无法访问内部 Git。"
  department = "研发部"
  attachments = @()
} | ConvertTo-Json

Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/agent/tickets `
  -Headers @{ Authorization = "Bearer $($session.access_token)" } `
  -ContentType "application/json" `
  -Body $body
```

### 本地部署截图

FastAPI 自动生成的接口文档：

![FastAPI Swagger 接口文档](docs/images/api-docs.png)

Docker Desktop 中运行的 PostgreSQL：

![Docker PostgreSQL 容器](docs/images/docker-postgres.png)

### 开源基线与个人改造

本项目基于 `langchain-ai/langgraph-101` 的教学仓库学习和二次开发。简历和面试中应
明确说明来源，不把课程原始示例描述为个人原创。

| 开源仓库提供 | 本项目个人改造 |
| --- | --- |
| LangGraph 基础示例和 Email Agent 学习材料 | 独立的 `it_ticket_agent` 工单状态图 |
| 模型初始化和 Notebook 课程结构 | 分类/优先级规则、固定支持组分派 |
| LangGraph Studio 本地调试方式 | PostgreSQL、FastAPI、Docker Compose 服务化 |
| Agent 与工具调用基础模式 | BM25 知识库检索、引用、安全白名单和人工审批 |
| 基础项目依赖 | 分层自动化测试、60 条评测集和质量指标脚本 |

简历描述可使用以下事实性表述：

> 基于 LangGraph 二次开发 IT 智能工单 Agent，实现工单分类、优先级判断、知识库
> 检索、人工审批与 PostgreSQL 持久化；使用 FastAPI 和 Docker Compose 完成服务化，
> 建立 60 条黄金评测集以及分类、引用、安全转人工、延迟和成本评测流程。

## 阶段 6：启动服务

### 方式一：本机启动 Python 服务，数据库使用 Docker PostgreSQL

先启动 PostgreSQL：

```powershell
cd C:\Users\wbc94\Desktop\projects\it-service-agent
Set-Location backend
uv sync
uv run python -m app.cli init-secrets
Set-Location ..
docker compose --env-file deploy/docker/.env.docker -f deploy/docker/compose.yaml up -d postgres
```

`init-secrets` 会让 `.env` 的数据库地址与 Docker 配置保持一致，然后启动 Python 服务：

```powershell
cd C:\Users\wbc94\Desktop\projects\it-service-agent
Set-Location backend
uv sync
uv run alembic upgrade head
Set-Location ../frontend
npm install
npm run build
Set-Location ../backend
$env:PYTHONUTF8="1"
uv run uvicorn app.main:app --reload --port 8000
```

启动后可访问：

- 工单工作台：http://127.0.0.1:8000/app/
- API 文档：http://127.0.0.1:8000/docs
- 健康检查：http://127.0.0.1:8000/health
- Prometheus 指标：http://127.0.0.1:8000/metrics

本地 Agent 和 FastAPI 共用 `DATABASE_URL` 指向的 PostgreSQL 数据库。

### 方式二：Docker Compose 同时启动 API 和 PostgreSQL

电脑已经安装并启动 Docker Desktop 后，在项目根目录运行：

```powershell
Set-Location backend
uv sync
uv run python -m app.cli init-secrets
Set-Location ..
docker compose --env-file deploy/docker/.env.docker -f deploy/docker/compose.yaml up --build
```

Compose 会启动 PostgreSQL、Redis、FastAPI 和 Prometheus：

- 工单工作台：http://127.0.0.1:8000/app/
- API 文档：http://127.0.0.1:8000/docs
- 健康检查：http://127.0.0.1:8000/health
- Prometheus：http://127.0.0.1:9090

工作人员账号不允许从公开注册接口提升权限，使用交互式管理命令创建：

```powershell
Set-Location backend
uv run python -m app.cli create-user --email approver@example.com `
  --name "安全审批人" --role approver
```

停止服务：

```powershell
docker compose --env-file deploy/docker/.env.docker -f deploy/docker/compose.yaml down
```

如需同时删除演示数据库数据：

```powershell
docker compose --env-file deploy/docker/.env.docker -f deploy/docker/compose.yaml down -v
```

### 工单接口

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `POST` | `/api/auth/register` | 注册普通申请人 |
| `POST` | `/api/auth/login` | 登录并获取 Bearer Token |
| `GET` | `/api/auth/me` | 查询当前身份和角色 |
| `POST` | `/api/agent/tickets` | 提交原始问题并执行分类、安全检查、检索和建单 |
| `GET` | `/api/agent/approvals` | 分页查询待审批工作流 |
| `POST` | `/api/agent/approvals/{thread_id}/resume` | 使用 `run_id` 提交审批并恢复工作流 |
| `GET` | `/api/agent/runs/{thread_id}` | 查询一次工作流的状态 |
| `POST` | `/api/tickets` | 写入已经完成分类的工单 |
| `GET` | `/api/tickets` | 分页查询，可按状态和优先级过滤 |
| `GET` | `/api/tickets/{ticket_id}` | 查询单个工单 |
| `PATCH` | `/api/tickets/{ticket_id}` | 更新状态、优先级、支持组等字段 |
| `GET` | `/health` | 检查 API 和数据库连接 |
| `GET` | `/metrics` | Prometheus 指标 |

创建工单示例：

```json
{
  "title": "VPN 无法连接",
  "description": "客户端提示 VPN-1006，无法访问内部 Git。",
  "department": "研发部",
  "attachments": []
}
```

`POST /api/agent/tickets` 是推荐的统一入口，客户端只提交原始问题。原有
`POST /api/tickets` 继续保留，供内部系统写入已经完成分类的工单。

统一受理请求示例：

```json
{
  "title": "VPN 无法连接",
  "description": "客户端提示 VPN-1006，无法访问内部 Git。",
  "department": "研发部",
  "attachments": []
}
```

待审批响应会包含 `thread_id`、`run_id` 和 `interrupt`。审批恢复时提交：

```json
{
  "run_id": "响应中的 run_id",
  "decision": "approve",
  "comment": "已核验申请，批准进入处理。"
}
```

申请人和审批人身份都来自服务端验证后的 JWT，不能通过请求体冒充。申请人只能查询
自己的工单；`support_agent`、`approver` 和 `admin` 按职责获得不同接口权限。

所有错误使用统一结构：

```json
{
  "error": {
    "code": "ticket_not_found",
    "message": "工单不存在",
    "details": null
  }
}
```

应用业务表由 Alembic 管理，启动前运行 `uv run alembic upgrade head`。Docker 镜像会在
启动 API 前自动执行该命令。LangGraph checkpointer 的内部表由官方 `setup()` 独立管理。

### 继续运行 LangGraph Agent

FastAPI 已经是业务统一入口；LangGraph Studio 继续作为图的可视化调试入口：

```powershell
Set-Location backend
uv run langgraph dev
```

LangGraph 默认使用 `2024` 端口，FastAPI 使用 `8000` 端口，两者可以同时启动。

如果 FastAPI 使用 Docker PostgreSQL，而 LangGraph Agent 在 Windows 本机启动，先在
`.env` 中配置同一个数据库：

```env
DATABASE_URL=postgresql+psycopg://it_agent:你在.env.docker中设置的密码@127.0.0.1:5432/it_tickets
```

`deploy/docker/compose.yaml` 只把 PostgreSQL 端口绑定到 `127.0.0.1`，不会暴露给局域网中的其他电脑。

## 原始课程说明

Welcome to LangGraph 101! 

## Introduction
This repository contains hands-on tutorials for learning LangChain, LangGraph, and Deep Agents, organized into two learning tracks:

- **101**: Fundamentals of building agents with LangChain and LangGraph
- **201**: Advanced patterns including multi-agent systems, deep agents, and production workflows

To understand how these frameworks relate to each other, see [LangChain vs LangGraph vs Deep Agents](https://docs.langchain.com/oss/python/concepts/products).

This is a condensed version of LangChain Academy, intended to be run in a session with a LangChain engineer. If you're interested in going into more depth, or working through tutorials on your own, check out [LangChain Academy](https://academy.langchain.com/courses/intro-to-langgraph)! LangChain Academy has helpful pre-recorded videos from our LangChain engineers.

## What's Inside

### 101 - Fundamentals (`notebooks/101/`)
- **101_langchain_langgraph.ipynb**: Build your first agent with models, tools, memory, and streaming
- **102_middleware.ipynb**: Middleware, human-in-the-loop patterns, and guardrails

### 201 - Production Patterns (`notebooks/201/`)
- **email_agent.ipynb**: Build a stateful email triage and response agent
- **multi_agent.ipynb**: Multi-agent systems with supervisors and specialized sub-agents
- **research_agent.ipynb**: Deep research agent with parallel sub-researchers
- **deepagents.ipynb**: Build a research agent from scratch with DeepAgents -- covers AGENTS.md, skills, backends, long-term memory, HITL, and more

### Agents (`agents/`)
Standalone agent implementations that run in LangGraph Studio via `langgraph dev`:
- **`agents/101/`** - Simple weather agent from the 101 notebook
- **`agents/email_agent/`** - Email triage agent
- **`agents/music_store/`** - Multi-agent music store (supervisor + subagents)
- **`agents/researcher/`** - Deep research agent with parallel sub-researchers
- **`agents/deep_agent/`** - DeepAgents research agent with AGENTS.md, skills (LinkedIn post, Twitter/X post), long-term memory, and HITL

All notebooks use the latest **LangChain**, **LangGraph**, and **DeepAgents** primitives, including `create_agent()`, `create_deep_agent()`, middleware, and interrupt patterns.

## Original Course Project Structure

The tree below is retained from the upstream LangGraph 101 course documentation. The current
IT Service Agent layout is documented in the "目录划分" section at the top of this README.

```
langgraph-101/
├── notebooks/
│   ├── 101/                          # Fundamentals
│   │   ├── 101_langchain_langgraph.ipynb
│   │   └── 102_middleware.ipynb
│   └── 201/                          # Production Patterns
│       └── deep_agents.ipynb
│       ├── email_agent.ipynb
│       ├── multi_agent.ipynb
│       ├── research_agent.ipynb

├── agents/                           # Standalone agents for LangGraph Studio
│   ├── 101/agent.py
│   ├── email_agent/graph.py
│   ├── music_store/                  # Multi-agent supervisor + subagents
│   ├── researcher/                   # Deep research agent
│   └── deep_agent/                   # DeepAgents research agent
│       ├── agent.py                  # Agent definition
│       ├── AGENTS.md                 # Agent identity & instructions
│       └── skills/                   # On-demand capabilities
│           ├── linkedin-post/SKILL.md
│           └── twitter-post/SKILL.md
├── utils/
│   ├── models.py                     # Centralized model configuration
│   └── utils.py                      # Shared utilities
├── langgraph.json                    # Agent registry for langgraph dev
└── .env                              # API keys (not committed)
```

## Context

At LangChain, we aim to make it easy to build LLM applications. One type of LLM application you can build is an agent. There's a lot of excitement around building agents because they can automate a wide range of tasks that were previously impossible. 

In practice though, it is incredibly difficult to build systems that reliably execute on these tasks. As we've worked with our users to put agents into production, we've learned that more control is often necessary. You might need an agent to always call a specific tool first or use different prompts based on its state.

To tackle this problem, we've built [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) — a framework for building agent and multi-agent applications. Separate from the LangChain package, LangGraph's core design philosophy is to help developers add better precision and control into agent workflows, suitable for the complexity of real-world systems.

For complex, multi-step tasks that require planning, filesystem access, and delegation, we've built [Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview) — an agent harness on top of LangGraph that provides built-in tools, context management, and skills out of the box.

## Pre-work

### Clone the LangGraph 101 repo
```
git clone https://github.com/langchain-ai/langgraph-101.git
```


### Create an environment 
Ensure you have a recent version of pip and python installed
```
$ cd langgraph-101
# Copy the .env.example file to .env
cp .env.example .env
```
If you run into issues with setting up the python environment or acquiring the necessary API keys due to any restrictions (ex. corporate policy), contact your LangChain representative and we'll find a work-around!

### Package Installation
Ensure you have a recent version of pip and python installed
```
# Install uv if you haven't already
pip install uv

# Install the package, allowing for pre-release 
uv sync

# Activate the virtual environment
source .venv/bin/activate
```

### Running Agents Locally

You can run the agents in this repository locally using `langgraph dev`. This gives you:
- A local API server for your agents
- LangGraph Studio UI for testing and debugging
- Hot-reloading during development

```bash
# From the root directory, start the LangGraph development server
langgraph dev

# This will start a local server and provide:
# - API endpoint for your agents (typically http://localhost:2024)
# - LangGraph Studio UI link
```

The `langgraph.json` configuration file defines which agents are available. You can interact with agents via the API or through LangGraph Studio's visual interface.

For more details, see the [LangGraph CLI documentation](https://docs.langchain.com/langsmith/cli#langgraph-cli).

### Model Configuration

This repository uses a **centralized utils module** (`utils/`) to avoid code duplication. All model configurations and shared utilities are defined here:
- **`utils/models.py`** - LLM model initialization (OpenAI, Anthropic, Azure, Bedrock, Vertex AI)
- **`utils/utils.py`** - Shared utility functions (`show_graph`, `get_engine_for_chinook_db`)

**Default**: OpenAI with `o3-mini` model. To switch providers, edit `utils/models.py` following the instructions below.

**Note**: Notebooks automatically add the project root to Python's path, so they can import from `utils` regardless of which subdirectory they're in.

### Azure OpenAI Instructions

If you are using Azure OpenAI instead of OpenAI, follow these steps:

1. **Set environment variables** in your `.env` file:
   ```
   AZURE_OPENAI_API_KEY=your_api_key
   AZURE_OPENAI_ENDPOINT=your_endpoint
   AZURE_OPENAI_API_VERSION=2024-03-01-preview
   ```

2. **Update `utils/models.py`**:
   - Comment out the "Default Models" section (lines 20-28)
   - Uncomment the "AZURE OpenAI Version" section (lines 31-57)
   - Configure the `azure_deployment` name to match your deployment

3. **Done!** All agents and notebooks will automatically use the Azure model

### AWS Bedrock Instructions

If you are using AWS Bedrock instead of OpenAI, follow these steps:

1. **Set environment variables** in your `.env` file:
   ```
   AWS_ACCESS_KEY_ID=your_access_key
   AWS_SECRET_ACCESS_KEY=your_secret_key
   AWS_REGION_NAME=us-east-1
   AWS_MODEL_ARN=your_model_arn
   ```

2. **Update `utils/models.py`**:
   - Comment out the "Default Models" section (lines 20-28)
   - Uncomment the "Bedrock Version" section (lines 60-78)
   - Configure the model settings as needed

3. **Done!** All agents and notebooks will automatically use the Bedrock model

### Google Vertex AI Instructions

If you are using Google Vertex AI instead of OpenAI, follow these steps:

1. **Set up Google Cloud credentials**
   - Create a service account in your Google Cloud project with Vertex AI permissions
   - Download the service account JSON key file
   - Save it as `vertexCred.json` in the project root directory

2. **Configure environment variables** in your `.env` file:
   ```
   GOOGLE_APPLICATION_CREDENTIALS=./vertexCred.json
   ```

3. **Update `utils/models.py`**:
   - Comment out the "Default Models" section (lines 20-28)
   - Uncomment the "Google Vertex AI version" section (lines 81-100)
   - The setup automatically handles credential paths using `Path(__file__)`

4. **Done!** All agents and notebooks will automatically use the Vertex AI model

**Note:** Make sure `vertexCred.json` is added to your `.gitignore` to avoid committing credentials.

## Getting Started

### Recommended Learning Path

1. **Start with 101** - `notebooks/101/`
   - Begin with `101_langchain_langgraph.ipynb` to learn LangChain + LangGraph fundamentals
   - Continue with `102_middleware.ipynb` for middleware and human-in-the-loop patterns

2. **Progress to 201** - `notebooks/201/`
   - Explore `email_agent.ipynb` for a complete stateful agent example
   - Build multi-agent systems with `multi_agent.ipynb`
   - Learn Deep Agents with `deepagents.ipynb` -- progressively build a research agent with AGENTS.md, skills, backends, memory, and HITL

3. **Run Agents in Studio**
   - Use `langgraph dev` to launch all agents in LangGraph Studio
   - Try the Deep Agent (`agents/deep_agent/`) -- ask it to research a topic and write a LinkedIn post

### Resources

- **[LangChain Documentation](https://docs.langchain.com/oss/python/langchain/overview)** - Complete LangChain reference
- **[LangGraph Documentation](https://docs.langchain.com/oss/python/langgraph/overview)** - LangGraph guides and API reference
- **[Deep Agents Documentation](https://docs.langchain.com/oss/python/deepagents/)** - Deep Agents harness reference
- **[LangChain vs LangGraph vs Deep Agents](https://docs.langchain.com/oss/python/concepts/products)** - How the frameworks relate
- **[LangChain Academy](https://academy.langchain.com/)** - Free courses with video tutorials
- **[LangSmith](https://smith.langchain.com)** - Debugging and monitoring for LLM applications
