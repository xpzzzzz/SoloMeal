# AGENTS.md

给在本仓库工作的编码助手（Claude Code、Codex 等）看的说明。`CLAUDE.md` 只是引用本文件，规则只写在这里。

## 项目是什么

SoloMeal 是一个中文的一人食厨房管理 Web 应用：库存批次、菜谱、推荐、报价采购、做饭扣减与撤销、小票识别、主动提醒和一个单 Agent 助手。产品介绍见 [README](README.md)，**当前状态和待办见 [docs/status.md](docs/status.md)**。

| 目录 | 内容 |
| --- | --- |
| `backend/` | FastAPI + SQLAlchemy 2 + Alembic。`app/api` 路由，`app/services` 业务规则，`app/models` 表，`app/schemas` 契约，`app/jobs` Celery 任务，`migrations/` 迁移，`scripts/` 评测与工具脚本，`tests/` pytest |
| `frontend/` | React 19 + TypeScript + Vite。`src/` 页面，`tests/` 单测（`node --test`），`e2e/` Playwright 流程 |
| `deploy/` | Dockerfile、Nginx、`manage.py`（init/backup/restore）、部署验证脚本 |
| `compose.yaml` | 完整栈：MySQL、迁移、API、Web、RabbitMQ、Worker、OCR 权重准备 |
| `evaluation/` | Agent 评测场景与冻结协议 |
| `docs/` | 设计说明；`docs/validation/` 是验证证据存档，`docs/history/` 是已完成阶段的计划与记录 |

## 常用命令

```bash
# 后端（在 backend/ 下）
python -m venv .venv && .venv/bin/pip install -r requirements.lock   # Windows: .venv\Scripts\python.exe
python -m pytest                       # 默认 SQLite，MySQL 专属用例自动跳过
python scripts/test_mysql.py           # 真实 MySQL，只允许名为 solomeal_test 的库
python -m alembic upgrade head         # 应用迁移；python -m alembic check 检查模型与迁移一致
ruff check app tests --select F,E9     # CI 跑的就是这一条

# 前端（在 frontend/ 下）
npm ci
npm test                               # 单测
npm run build                          # 类型检查 + 构建
npm run format                         # Prettier 格式化；CI 用 npm run format:check
npm run e2e                            # 构建后跑 Playwright（需要 npx playwright install chromium）
```

本地完整栈用 Docker Compose，步骤见 [deploy/README.md](deploy/README.md)。

## 必须遵守的规则

1. **不调用付费模型**，除非用户在当前对话里明确同意。测试、e2e 和 CI 都用脚本模型或本地 Mock；模型相关开关默认关闭。
2. **不碰用户本机正在使用的环境**：`127.0.0.1:18080`（Compose 项目 `solomeal-acceptance-0916a`）和 `127.0.0.1:18088`（`solomeal-features-0921`）。验证时另起新的 Compose 项目名和端口，不要对含数据的项目执行 `down -v`。
3. **`main` 只走 PR**：分支 → PR → `ci-complete` 通过 → 合并。仓库没有开启分支保护，这是约定而不是强制，所以更要自觉遵守。合并、删远程分支、关 PR 前先问用户。
4. **CI 约定**：`.github/workflows/tests.yml` 里新增的作业必须加进 `ci-complete` 的 `needs:`；Action 必须钉到完整 commit SHA 并在行尾注释版本号。两条都由 `backend/tests/test_ci_workflow.py` 检查。
5. **冻结文件不改字节**：`evaluation/` 下的 `scenarios-v1.json`、`protocol-v1.json`、`README.md`、`amendments-*.json`、`freeze-*.json` 被 `backend/tests/test_evaluation.py` 等按 sha256 校验；`.gitattributes` 里标了 `-text` 的路径按原字节存档，不要改换行符。助手考试 `evaluation/exam-v2/` 和它的评分规则（`backend/scripts/exam_checks.py`、`exam_kitchen.py`）由 `backend/tests/test_exam.py` 校验；封存题只在最后考试时打开，改正评分规则要先记进 `freeze.json` 的 `amendments`，并对所有版本重新评分。
6. **历史记录只增不改**：`docs/validation/` 和 `docs/history/` 是当时的记录，不要回头改写其中的数字和结论；新的验证写新报告。
7. **密钥不进仓库**：`backend/.env`、部署用的 env 文件、备份和 `credentials.json` 都放在仓库外或已被忽略的位置。
8. **MySQL 测试只连 `solomeal_test`**，不要指向开发库 `solomeal`；共享数据库的测试不能并行。

## 写代码和文档的习惯

- 代码、注释和标识符用英文；文档、提交信息和 PR 描述用中文。
- 后端：业务写入走 `services/` 里的短事务；需要幂等的写接口使用 `Idempotency-Key`，版本化对象校验 `expected_version`。模型调用期间不持有数据库锁。新表或改表一定配迁移。
- 前端：用 Prettier 保持格式（配置在 `frontend/.prettierrc.json`），不要把 JSX 压成一行。错误码到中文提示的映射集中在 `src/errorText.ts`。
- 修 bug 先补能复现它的测试；不要靠放宽断言、加长超时或跳过测试让 CI 变绿。
- **状态只记在 `docs/status.md`，保持简短**。不要在 README、AGENTS.md、CLAUDE.md 或各模块 README 顶部追加带日期的进度横幅；一次验证的细节写进 `docs/validation/` 的新报告，再在 `docs/status.md` 里更新一行。
- F9（日历统计）按用户意愿暂缓，不要主动开始。
