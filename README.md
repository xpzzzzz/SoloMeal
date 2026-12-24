# SoloMeal

面向一人食场景的厨房管理 Web 应用，把「家里有什么、这顿吃什么、缺什么、做完后还剩什么」串成一个可追踪的闭环。

前端 React + TypeScript，后端 FastAPI + MySQL。规则引擎负责推荐与计算，数据库事务负责真实的库存变化；模型只用于理解自然语言、提取小票字段和生成菜谱候选，并且默认关闭。用餐记录、实际用时和口味反馈会回到下一次推荐。

当前状态、已知缺口和下一步建议见 [项目状态](docs/status.md)。

![今天首页：上面是排好的三天晚饭和要买的菜，下面按库存和临期情况推荐三道菜，旁边是今日营养和要处理的食材](docs/images/home.png)

![菜谱库：新用户自带 60 道一人份家常菜](docs/images/recipes.png)

手机上也能用：

| 几天的饭 | 做饭 | 菜谱 | 库存 | 营养 |
| --- | --- | --- | --- | --- |
| ![手机上排好的三天晚饭](docs/images/phone-home.png) | ![手机上的做饭步骤，大字加这一步的用料](docs/images/phone-cooking.png) | ![手机上的菜谱库](docs/images/phone-recipes.png) | ![手机上的食材库存](docs/images/phone-stock.png) | ![手机上的今日营养](docs/images/phone-nutrition.png) |

截图里都是演示数据，配图由程序按食材画出，不是照片。

## 1. 要解决的问题

| 业务问题 | 系统需要做到什么 |
| --- | --- |
| 买完菜后忘了家里还有什么，小票又需要逐项录入 | 汇集手动录入和小票信息，保留批次、数量、位置与到期提醒 |
| 菜谱看起来合适，实际却缺材料、厨具或时间 | 结合库存、忌口、厨具、可用时间与补购预算筛选，解释推荐原因 |
| 缺一点食材却要买一整包，预算容易算错 | 按真实缺口与包装报价计算采购量，区分已知费用和未知报价 |
| 做完饭后库存没有变化，点错或重试又可能重复扣减 | 确认做完才记账；库存与用餐记录一起提交，支持按实际消耗撤销 |
| 每次推荐都从零开始，忽略做饭速度和口味反馈 | 用历史用时、收藏、喜欢／不喜欢和近期用餐记录调整后续推荐 |

## 2. 功能

| 环节 | 已实现的行为 |
| --- | --- |
| **今天首页** | 汇集优先处理、今天推荐、待采购、最近做过四块内容，以及主动提醒；支持局部失败和单块重试 |
| **录入与库存** | 手动管理食材、批次与别名；小票图片生成可编辑草稿，逐行核对后整单入库；不明确的量保留为待确认信息 |
| **菜谱与发现** | 新用户自带 60 道一人份家常菜，可以改也可以删；手工维护菜谱；用户触发模型生成候选，编辑并校验后加入个人菜谱 |
| **推荐与选择** | 先检查忌口、厨具、时间和预算，再按库存、临期、近期重复和偏好排序；支持清库存、快速做、少采购、换口味等场景及「换一道」 |
| **报价与采购** | 使用保存的包装报价按缺口向上取整；支持多菜合并采购、已买勾选、整单确认入库 |
| **做饭与撤销** | 展示步骤、计时并记录实际用时；开启语音后自动念步骤，说「下一步」就翻页，识别在本机完成；确认做完后一次性扣库存并写历史，撤销按批次消耗明细恢复 |
| **反馈与个性化** | 收藏、喜欢／不喜欢、个人用时估计；可选的 Mem0 长期饮食偏好（默认关闭） |
| **主动提醒** | 定时规则发现临期食材和滞留采购，在首页给出可一键继续的建议；不调用模型 |
| **按需求安排几顿饭** | 用一句话说清哪几天、几个人、多少预算、想吃什么或想用掉什么，助手一次排好；库存和预算合在一起算，缺的合成一张采购清单；换一道、少一顿、没做成往后顺延，都先看再确认 |
| **一人食助手** | 单 Agent 查询真实库存、菜谱、报价和历史，调用受控工具给建议；任何写入都先预览、再由用户确认 |

## 3. 技术方案

| 技术 | 用途 |
| --- | --- |
| React 19 + TypeScript + Vite | 页面与状态管理，类型检查约束前后端数据交互 |
| FastAPI + Pydantic | 把数量、单位、份数、约束和工具参数定义成明确契约；模型输出与用户输入都要经过校验 |
| MySQL 8 + SQLAlchemy 2 + Alembic | 多用户业务数据、方案版本和执行状态；事务与锁处理库存扣减，迁移管理结构演进 |
| 确定性推荐与统计规则 | 库存覆盖、临期优先、重复惩罚、包装费用和个性化分数可以解释、复算和测试 |
| 可配置的聊天／视觉模型 | OpenAI 兼容接口，支持 native／JSON 两种工具协议；结构化结果交给服务端校验 |
| 显式单 Agent 状态机 + SSE | 保存执行轮次、待确认动作、租约和终态；事件按游标补收，断线后不会用旧状态覆盖新状态 |
| Celery + RabbitMQ + MySQL 任务表 | 小票解析异步执行：202 受理、outbox 派发、有限重试与执行租约，数据库是任务状态的事实来源 |
| PaddleOCR CPU（可选） | 本地提取小票文字，按需再请求视觉模型；三种识别模式，所有结果都要人工确认 |
| Docker Compose + Nginx | 统一启动顺序；同源入口、分组限流和独立持久化卷 |

```mermaid
flowchart LR
  Browser[React 页面] --> Nginx[Nginx 同源入口与限流]
  Nginx --> API[FastAPI]
  API --> DB[(MySQL)]
  API --> Uploads[(私有小票图片)]
  API --> Agent[单 Agent 状态机]
  Agent -.显式启用.-> Model[聊天/视觉模型]
  API --> MQ[RabbitMQ] --> Worker[Celery Worker: OCR/视觉解析]
  Worker --> DB
```

模型调用期间不持有数据库锁，库存修改由短事务完成；模型不能直接访问数据库或绕过工具白名单。设计细节见 [架构说明](docs/architecture.md)、[Agent 运行机制](docs/agent.md)、[推荐与方案](docs/planning.md)、[小票](docs/receipts.md) 和 [主动提醒](docs/proactivity.md)。

### 可靠性设计

- **事务与幂等**：做饭、撤销和采购确认绑定用户、请求与幂等键。服务端已提交但响应丢失时，同键重试返回原结果，不会重复扣减或入库。
- **版本与新鲜度**：方案保存约束和数据快照；库存、菜谱或条件变化后，旧方案不能直接确认，需要重新计算。
- **身份与文件边界**：用户身份取自服务端会话，跨用户访问被拒绝；小票图片保存在私有卷，经鉴权访问，密钥只在后端配置。
- **页面恢复**：未决请求在切页后保留原请求和幂等键；慢响应不会覆盖用户已编辑的内容或较新的结果。

## 4. 本地运行

### 用 Docker Compose 运行完整应用

需要 Docker Engine、Docker Compose 和 Python 3.12+。配置文件放在仓库外：

```bash
git clone https://github.com/xpzzzzz/SoloMeal.git
cd SoloMeal
python deploy/manage.py init --env-file ../solomeal-private/local.env --port 18090
docker compose --env-file ../solomeal-private/local.env -p solomeal-local up -d --build --wait --wait-timeout 180
```

打开 `http://127.0.0.1:18090`，注册账号即可使用。`init` 会生成数据库和 RabbitMQ 密码，并拒绝覆盖已有配置文件。

模型能力默认全部关闭，手动流程照常可用。需要时在私有配置里填 `SOLOMEAL_MODEL_BASE_URL`、`SOLOMEAL_MODEL_NAME`、`SOLOMEAL_MODEL_API_KEY`，再按需打开：

| 开关 | 能力 |
| --- | --- |
| `SOLOMEAL_AGENT_ENABLED` | 助手对话与工具执行（配置好以后页面才出现助手入口） |
| `SOLOMEAL_RECEIPT_VISION_ENABLED` | 小票视觉解析 |
| `SOLOMEAL_RECEIPT_OCR_ENABLED` | 本地 PaddleOCR（需先下载权重） |
| `SOLOMEAL_RECIPE_DISCOVERY_ENABLED` | 菜谱候选生成 |
| `SOLOMEAL_MEM0_ENABLED` | Mem0 长期偏好（会把确认过的偏好发到 Mem0） |

完整部署、限流、备份与恢复见 [部署指南](deploy/README.md)。

### 开发模式

后端和前端分开启动，见 [后端说明](backend/README.md) 与 [前端说明](frontend/README.md)。

## 5. 测试

| 位置 | 命令 | 内容 |
| --- | --- | --- |
| `backend/` | `python -m pytest` | 业务规则、接口、迁移；默认 SQLite，设置 `SOLOMEAL_TEST_DATABASE_URL` 后跑真实 MySQL |
| `frontend/` | `npm test` | 网络、会话、SSE 等前端逻辑单测 |
| `frontend/` | `npm run e2e` | Playwright 真实浏览器流程（临时 SQLite + 脚本模型，不调用真实模型） |

GitHub Actions（`.github/workflows/tests.yml`）对每个 PR 跑后端（MySQL 与 SQLite 各一遍）、前端、浏览器流程和完整 Compose 小票流水线，全部汇入 `ci-complete`；约定只有 `ci-complete` 通过才合并到 `main`。

## 6. 目录

| 位置 | 内容 |
| --- | --- |
| [`backend/`](backend/) | FastAPI 服务、业务规则、模型适配、数据库迁移、Agent 评测脚本 |
| [`frontend/`](frontend/) | React 页面、前端单测与 Playwright 流程 |
| [`deploy/`](deploy/) | Dockerfile、Nginx、部署管理与备份恢复工具、部署验证脚本 |
| [`docs/`](docs/) | 设计说明；[`docs/validation/`](docs/validation/) 是历次验证的证据存档，[`docs/history/`](docs/history/) 是已完成阶段的计划与执行记录 |
| [`evaluation/`](evaluation/) | Agent 评测场景与冻结协议（部分文件按字节冻结，不要改） |

## 来源与许可

SoloMeal 由 [sergiparpal/meal-manager](https://github.com/sergiparpal/meal-manager)（一个 Hermes 插件）演进而来，后来重写为独立 Web 应用；原插件代码已从当前版本移除，可在 git 历史中找到，复用关系见 [上游审查](docs/upstream.md)。项目沿用 **GPL-3.0** 许可，见 [LICENSE](LICENSE)。语音口令用的模型来自 [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)（Apache-2.0），见 [模型说明](frontend/src/voice/model/README.md)。
