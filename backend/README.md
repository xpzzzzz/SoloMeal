# SoloMeal 后端

FastAPI + SQLAlchemy 2 + Alembic，正式数据库为 MySQL 8，测试默认用 SQLite。小票解析通过 Celery + RabbitMQ 异步执行。

## 目录

| 位置 | 内容 |
| --- | --- |
| `app/main.py` | 应用工厂 `create_app`，健康检查 `/health/live`、`/health/ready`（比较数据库版本与迁移 head） |
| `app/api/` | 路由，统一前缀 `/api/v1` |
| `app/services/` | 业务规则：库存与做饭（`food.py`）、推荐（`planning.py`）、方案（`plans.py`）、采购（`shopping.py`、`combined_shopping.py`）、小票（`receipt_*.py`）、菜谱发现（`recipe_discovery.py`）、首页（`home.py`）、营养（`nutrition.py`、`meals.py`、`nutrition_report.py`）、个性化与用时估计、主动提醒、Agent（`agent*.py`、`tool_protocol.py`）、Mem0 记忆（`memory*.py`） |
| `app/models/`、`app/schemas/` | 数据表与请求/响应契约 |
| `app/jobs/` | Celery 应用、小票任务、outbox 派发、OCR 权重准备 |
| `app/commands/` | 命令行入口：`tick`（主动提醒）、`reconcile_memory` |
| `migrations/` | Alembic 迁移，当前 head 为 `e7b3d9a52c41` |
| `scripts/` | 助手考试 `exam_agent.py`（题目和规则在 [`evaluation/exam-v2/`](../evaluation/exam-v2/README.md)）、早期的 Agent 评测（`evaluate_agent.py`、`cohort_*.py`、`review_*.py` 等）、浏览器测试夹具 `browser_fixture.py`、`test_mysql.py` 等工具 |
| `tests/` | pytest |

## 本地开发

在 `backend/` 下：

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.lock          # Windows: .venv\Scripts\python.exe -m pip ...
cp .env.example .env                                # 填写自己的数据库连接；不要提交 .env
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

启动不会自动建表，先跑迁移。API 文档在 `http://127.0.0.1:8000/docs`。前端开发服务器把 `/api` 代理到 8000 端口，见 [前端说明](../frontend/README.md)。

开发机上用的是专用 MySQL 容器 `solomeal-dev-mysql`（`127.0.0.1:13316`），开发库 `solomeal`、测试库 `solomeal_test`；不要使用机器上原有的 MySQL80 服务。

所有配置都是 `SOLOMEAL_` 前缀的环境变量，定义在 `app/core/config.py`，示例见 `.env.example`。模型相关开关（Agent、视觉、菜谱发现、Mem0）默认全部关闭；关闭时库存、菜谱、手工小票、做饭和撤销都照常可用。本地 OCR 依赖单独锁在 `requirements-ocr.lock`，只装进 Docker Worker 镜像。

## 接口约定

- 认证使用 Bearer 令牌，身份由服务端会话绑定，数据库只保存令牌摘要。
- 网页端登录时（带 `X-SoloMeal-Client: web` 头）额外下发一个 HttpOnly、SameSite=Strict、只在 `/api/v1/auth` 路径可见的会话 Cookie；刷新页面后 `POST /api/v1/auth/refresh` 用它换一个新的页面令牌，过期时间不延长。业务接口只认 Bearer 令牌，不认 Cookie。站点走 HTTPS 时设置 `SOLOMEAL_SESSION_COOKIE_SECURE=true`。
- 需要幂等的写接口带 `Idempotency-Key`（8～80 位字母、数字、下划线或连字符）；同一逻辑重试复用同一个 key，同 key 不同参数返回 409。
- 版本化对象（方案、批次、清单等）的修改校验 `expected_version`。
- 列表接口接受 `limit`（默认 100，1～200）和 `offset`，返回数组。
- 错误统一为带错误码的 JSON；前端在 `frontend/src/errorText.ts` 里把错误码映射成中文。

主要路由：`auth`、`me`、`ingredients`、`inventory`、`recipes`、`cooking`、`recommendations`、`plans`、`quotes`、`shopping`、`receipts`、`recipe-drafts`、`recipe-discoveries`、`home`、`proactivity`、`agent/sessions`、`agent/runs`。业务细节见 [推荐与方案](../docs/planning.md)、[小票](../docs/receipts.md)、[Agent](../docs/agent.md)、[主动提醒](../docs/proactivity.md)、[数据模型](../docs/data-model.md)。

## 测试

```bash
.venv/bin/python -m pytest                    # SQLite，MySQL 专属的并发用例会跳过
.venv/bin/python scripts/test_mysql.py        # 用 .env 里的 MySQL 实例，强制切到 solomeal_test 库
.venv/bin/python -m alembic check             # 模型与迁移是否一致
ruff check app tests --select F,E9
```

- MySQL 测试每个用例都会降级/升级迁移并清空 `solomeal_test`，不要把它指向开发库，也不要并行跑。
- 有一个注册测试会检查前端构建产物，先在 `frontend/` 下 `npm run build`。
- 浏览器测试用的夹具可以单独启动：`python scripts/browser_fixture.py --port 8010 --model-delay 3`，它使用临时 SQLite 和脚本模型，不需要密钥。
- Agent 评测脚本会调用真实模型，**未经用户明确同意不要运行**；评测协议见 [`evaluation/`](../evaluation/)。
