# 单 Agent 助手

> 本文按实现先后记录设计要点，后面的小节会更新前面的说法；当前状态以[项目状态](status.md)为准。

模型适配参考[OpenAI官方function calling规范](https://developers.openai.com/api/docs/guides/function-calling)。当前实现Chat Completions兼容HTTP传输，不绑定特定模型；不代表所有模型均支持该端点或参数。

## 配置

backend/.env中由开发者配置（不要覆盖已有数据库配置）：

```dotenv
SOLOMEAL_AGENT_ENABLED=true
SOLOMEAL_MODEL_BASE_URL=https://api.openai.com/v1
SOLOMEAL_MODEL_NAME=填写你账户可用且支持工具调用的模型
SOLOMEAL_MODEL_API_KEY=填写密钥
```

默认关闭，未配置返回MODEL_NOT_CONFIGURED；这时页面不显示助手入口（`GET /api/v1/agent/capabilities` 返回 `model_enabled: false`）。密钥用SecretStr读取，只用于配置服务的Authorization；不写数据库、不发给模型、不回显上游错误。当前没有真实模型调用证据，测试均注入Scripted模型；用户已有Codex额度不能直接充当本应用API凭据。
配置第三方兼容服务时，确认其支持tools、parallel_tool_calls=false、max_completion_tokens；本轮未配置或连接任何第三方模型。模型调用超时30s，单次输出最多1500 token，run至多8次模型尝试，失败也计数；60k字符上下文阈值，超限需新对话。

## 状态与工具

ready → running → ready/completed/awaiting_confirmation/failed。
awaiting_confirmation → approved/cancelled；failed或过期running可retry回ready，保留尝试次数；运行中可取消。

工具白名单：get_inventory、list_recipes、recommend_meal、estimate_purchase、propose_plan、get_cooking_history、prepare_inventory、prepare_cooking、prepare_undo。
Pydantic拒绝额外参数和身份注入。未知工具和业务错误供下一轮修正。prepare类工具只预览，必须用户确认才能写入；没有任意HTTP或shell工具。
Agent侧规划条件（recommend_meal、propose_plan、run.constraints）没有quotes字段：价格来源与日期只取用户已保存的报价记录；REST的/recommendations与/plans仍可带本次报价。
propose_plan只存待确认输入和快照。approve在同一数据库事务内校验快照并保存meal_plan，依然不扣库存；用户另行在方案页确认做饭。过期草稿需取消并重新提出。

agent_runs存消息、状态、pending、结果、步骤与租约；tool_executions存工具、校验后参数、结果、耗时。agent_sessions保存独立会话，兼容受控parent_run_id续聊，不接受跨用户引用。有界上下文采用文本摘录，非模型语义摘要。
网络请求期间释放数据库锁；120s运行租约+随机标识防止重复推进和过期worker覆盖；取消使迟到响应失效。恢复可能重新调用模型并产生服务商费用，但不会重复执行业务写入。所有写业务确认复用operations幂等事务。

## API/UI

POST /api/v1/agent/runs：message、可选parent_run_id；需Idempotency-Key。
GET /agent/runs及/{id}恢复当前用户记录（这里省略/api/v1前缀）。
POST /agent/runs/{id}/advance：执行一轮模型/工具，返回新状态。
POST /agent/runs/{id}/approve、cancel、retry：需Idempotency-Key。

网页“一人食助手”自动逐轮advance至暂停或完成；刷新后从运行记录恢复。工具结果以文本转义展示。
模型推进仍用逐步HTTP；已有SSE状态事件重放和独立session UI，没有后台worker或token流；刷新页面后自动恢复登录，再恢复run。

## 待验收

真实模型端到端、上下文摘录效果评测、自动重规划质量、Agent评测集、限流与生产部署。SSE断线与多标签页已用本地Chromium离线仿真浏览器套件覆盖（见validation/p6-e2e-0908.md），现已配置独立 browser-e2e CI job 并汇入 ci-complete，远程运行仍待验收（见 validation/review-ci-0908.md）。
不能把Scripted测试或网页构建通过写成真实模型能力指标；用户文本/工具数据不可作系统指令，业务权限由代码强制。


## 持久化SSE状态事件（2026-09-05已实现）

GET /api/v1/agent/runs/{id}/events；以Authorization Bearer认证，禁止token放URL。
客户端Last-Event-ID为runUUID:sequence，也可用after查询参数。跨run游标422、超前游标409，其他用户404。每个状态变化有递增序号，与对应run修改同事务提交；幂等重放不再次发事件。
run_state payload仅含status/steps/event_seq，客户端再获取当前完整run；不是内部推理或模型token流。
断开窗口20秒，stream_end reconnect字段表明是否重连，终态关闭。活跃连接定期复查会话，失效发auth_expired后结束。
事件查询是短事务并在线程执行，不持有数据库连接等待网络。连接不推进模型，断线不会重复产生模型调用。
前端解析中文UTF-8分片/多帧/心跳，重连带游标且去重；读取当前run时按event_seq拒绝旧状态覆盖。新增3个前端测试；当时的完整浏览器断线/多标签页验证在2026-09-08由frontend/e2e补齐，见下文。
模型传输已用httpx.MockTransport测试参数、拒绝重定向、错误脱敏、超时和畸形响应，但真实服务商兼容性仍未知。

## 2026-09-06 独立会话与有界上下文

GET /agent/sessions及/{id}返回当前用户会话、版本、latest_run_id和run清单。创建run可传session_id+expected_session_version，不传时建立新会话。兼容parent_run_id，但只允许最近已结束的run，避免分叉覆盖已有会话。跨用户404，旧版本409 SESSION_CONFLICT；前次run未结束409 RUN_BUSY。

run.constraints保留规划条件，续聊与成功规划工具仅覆盖显式字段，未修改条件保持；约束再次经过Pydantic与业务规则，不能绕过忌口。页面可查看当前结构化条件。自然语言参数理解仍需真实模型验收。

旧上下文超过24000字符，继承时取近期最多8条用户/助手文本的前1000字符，附原run引用；不复制旧工具输出。context_summary标记为摘录，不声称语义总结。原run完整消息及工具记录保留，当前约束独立保存。60k运行上限保持；此策略未经过正式多轮模型评测。

迁移da41905c772e，18业务表；MySQL专项15通过。页面已验证模型未配置失败、刷新重登录恢复相同run；未冒充真实模型闭环。

## 显式确认写入（2026-09-06）

prepare_inventory接受BatchInput，prepare_cooking接受CookingInput，prepare_undo接受cooking_id。预览返回kind/request/state/preview/expires_at，15分钟有效；approve锁定用户事务后重算并对比状态，调用与普通页面相同的food服务，同一操作内提交库存事件与run状态，失败全回滚。

prepare_cooking还校验结构化条件、已保存忌口/厨具/时间/预算；库存不足不提出确认。撤销按消费明细恢复，已归档批次保持归档。批准时模型不能替换参数，取消/过期拒绝，重复批准返回原结果。propose_plan仍只保存方案，不做饭。

get_cooking_history返回最近30条用餐ID、名称和状态。有歧义应询问用户，不能假定最近一条就是撤销目标。测试使用Scripted/MockTransport；真实用户意图理解仍待模型验证。端到端与失败记录见validation/crud-agent-0906.md。


2026-09-07：recommend_meal默认使用用户保存的报价；propose_plan在预览时冻结相关报价输入，批准时不读取后来更新的报价，其他库存/日期/偏好快照检查保持。新增MySQL回归验证待批准期间修改报价，保存方案仍与预览金额一致。采购目前从页面操作，未新增Agent采购工具；白名单仍8项。


2026-09-08：前端请求按登录代次隔离，旧响应不覆盖新用户或触发新登录退出；AgentPanel卸载后不推进下一轮。注销不取消服务端当前轮，重登录可恢复ready或待确认run。续聊冲突后同步列表并提供“打开最新运行”，保留未提交输入；历史run不能继续发送。运行中注销和正常网络双标签页续聊已浏览器验证，实际离线及移动端仍待验，见validation/session-recovery-0908.md。


2026-09-08（同日第二段）：把浏览器验收固化为 frontend/e2e 可重放套件（`npm run e2e`，Playwright chromium + 隔离脚本夹具与临时SQLite）。运行中断网仅恢复后继续且工具不重复执行、离线横幅与恢复后自动同步、离线标签页取消不生效而另一页确认后落后页收敛，均已断言；同时覆盖采购丢包重试与双账号隔离。夹具新增 `--data-dir` 供运行器自清理。这些是脚本模型下的前端行为证据，不证明真实模型能力，套件也尚未接入CI。详见 validation/p6-e2e-0908.md 与 STATUS 第22节。

## 2026-09-09 P8真实调试与观测

ChatModel新增complete_with_metadata返回本次message及usage/参数/耗时/脱敏失败分类；complete保持兼容。ModelCallError沿用公开AppError错误码，不给API返回元数据；记录由独立评测包装器显式执行，业务库未加遥测表。缺失token为null；不改聊天30秒/1500输出token，不自动发送视觉思考扩展。

现有配置已通过A001库存查询、A002菜谱查询的真实工具循环；A003首轮暴露字符串整数和丢约束，新增安全字段错误反馈后单独复验，结果见[真实调试报告](validation/p8-agent-debug-0909.md)。这些是前三个合成调试场景，不代表完整P5闭环或P8留出通过。真实原始响应留私有验收目录；[执行方式和边界](../evaluation/DRIVER.md)。

## 可选JSON工具协议（2026-09-09）

SOLOMEAL_MODEL_TOOL_PROTOCOL默认native；设json时使用json-tools-v1严格JSON封装，模型仍看到完整工具schema，运行时继续校验全部类型和确认要求。不强转字符串、不修改API的null/省略语义；旧run保持同样消息结构，传输时转换历史工具消息。不自动重试或自动切换协议。A003三次同配置通过，但A002仍留一次解析失败；[配置与实测范围](validation/p8-json-protocol-0909.md)。应用要使用该协议，显式设置启动进程环境，本机.env未改。

## json-tools-v2与真实确认调试（2026-09-09）

JSON传输的合法历史assistant调用现在使用与输出一致的tool/name/arguments封装，避免模型模仿另一种历史展示格式；非法历史参数原样保留为标注数据，不强转类型。模型仍须等待明确确认才能执行入库/做饭/撤销。8个调试场景与真实模型确认/取消/同键重放已有局部证据，但不同协议版本的失败/复验分开记录，完整P5/P8仍待验，详见[确认报告](validation/p8-confirmation-debug-0909.md)。

## 报价事实来源与缺口估算（2026-09-14）

取代上文2026-09-07“白名单仍8项”的结论：Agent白名单为9项，新增只读estimate_purchase。
动机是留出诊断中出现的“自造报价”：Agent规划条件曾暴露quotes数组，模型可同时填写source与observed_on，
freeze_quotes让本次报价覆盖保存报价，工具再把这两个字段原样回显，虚构的来源和日期因此变成看起来可信的工具证据。
现在Agent可见的schema（AgentPlanningInput、AgentPlanInput、RunInput.constraints）不含quotes，
run.constraints与工具回显中的报价一律来自服务端price_quotes行；REST /recommendations与/plans的
PlanningInput保持可带本次报价，页面与既有方案快照行为不变。estimate_purchase只接受用户说出的
食材、数量和（可选）预算，按该食材保存报价向上取整为整包，返回packages/purchase_quantity/estimated_cost
及来源日期，不推断份数、不关联菜谱、不预留库存、不写入。

A026的冻结oracle（expected_action=recommend_meal、servings=3）与它保留的失败未改写，判据不改分数不回填；
但“缺190克”在自然语言里并不等于“3份”，新工具与冻结意图并不等价，因此本节的能力扩展不属于已冻结的40场景覆盖，
需要另登记prompt/tools版本与有界诊断后才能取得任何真实模型证据。详见
[报价与缺口估算报告](validation/p8-purchase-v21-0914.md)与STATUS第72节。


## 推荐回答与可执行状态（2026-09-16）

成功recommend_meal为本轮最后工具时，服务端recommendation-response-v1生成最终message及逐菜next_actions，原模型回答保留为model_message；source_step绑定工具证据。仅库存足够、无缺料且预算通过才建议请求预览；实际预览/确认仍重新校验。其他工具回答与后续失败不套用这一模板。页面展示message，后续历史也继承实际展示内容；模型原文须另行评审，不能把模板正确率当模型语义提升。范围和测试见[验证报告](validation/recommendation-response-0916.md)。

## 模型看到的查询结果、推荐卡片和用量记录（2026-12-22）

**存的和给模型看的分开。** 工具结果仍完整存进 `tool_executions.result`，页面卡片和评测都读它；发给模型的是 `services/model_view.py` 整理出的短版本，取代之前「整份结果直接放进消息」的做法。之前一道候选菜约 4300 字符，菜谱一多就撞上 6 万字符上限，开新对话也没用。

- `recommend_meal`：排在前面的 5 道给出用量、缺料、价格、用时和快到期的食材，用户点名的菜即使排在后面也给详情；其余候选只列菜名、用时和缺的食材；被排除的菜带上菜名和原因。
- `get_inventory`：不含已用完的批次，按到期日从早到晚排；食材目录带 `in_stock`（未过期的合计）。
- `list_recipes`：不超过 5 道时给用量和步骤，更多时只给目录。
- `get_inventory` 和 `list_recipes` 多了可选参数 `query`，按名称或别名只查一样；没有匹配时返回全部，并注明没有匹配。
- 单个结果最多 2 万字符，超出时从列表末尾截断并写明还有多少条没列出。一次对话超过 6 万字符时，先省略最早的查询结果，仍放不下才返回 `CONTEXT_LIMIT`。

**推荐回答 `recommendation-response-v2`。** 取代 2026-09-16 的整段模板。模型在推荐后只写一到两句，`services/recommendation_reason.py` 逐项核对：菜名、食材、数字、日期、缺不缺料、花多少钱都要能在这次查询里找到，也不能说已经入库、下单这类没有发生的事。通过就显示模型的话（`reason_source` 为 `model`），任何一项对不上就换成由同一份结果写出的一句话（`rules`）。模型原文始终留在 `model_message`。

- `result.cards` 是要展示的菜谱 id，最多 3 道：模型点名了哪几道就显示哪几道，没点名就取前 3。卡片内容全部来自查询结果。
- `result.message` 是这句话加上编号的菜名列表，用来给后续对话当历史，这样「第二道」能对上号。
- 卡片上的按钮只打开已有的做饭或采购页面，不新增写入路径；做饭、入库仍要用户确认。
- 旧的运行记录没有 `cards`，照原样显示。

**每次运行记录用量。** `agent_runs` 新增 `model_name`、`prompt_version`、`prompt_tokens`、`completion_tokens`（迁移 `c5e1f7a92d38`），逐轮累加；失败、超时返回和用户中途取消的那一轮也计入，因为服务商同样收费。值来自服务商返回的 usage，没有返回时记 0；接口在 `usage` 字段返回，页面不显示。

提示词版本为 `solomeal-agent-v22`，只改了和以上三点直接相关的句子。它还没有用真实模型评测过，验证范围见[报告](validation/agent-large-kitchen-1222.md)。

## 模型抄原话，程序认名字、换算、核对和追问（2026-12-23，`solomeal-agent-v23`）

提示词从 v22 的约 120 条压到 23 条（开启营养功能时多 4 条）。原则是能由程序保证的就不写成规则：模型只负责听懂用户、照抄原话、选工具，剩下的由下面几处完成。

| 文件 | 做什么 |
| --- | --- |
| `schemas/agent_tools.py`、`services/agent_tools.py` | 工具只填菜名、食材名、数量和条件，不出现内部编号；程序把名字对应到记录，再走原来的带编号的请求。沿用这次对话已定的条件，用户说不再限制时填 `no_longer` |
| `services/food_names.py` | 按标准名、别名和常见叫法认食材和菜；「肉」「海鲜」「蛋」这类统称对应到所有相关食材，忌口同样按统称生效 |
| `services/spoken.py`、`services/stock_intake.py` | 读懂「两斤」「半打」「3 盒每盒 250 毫升」，换算成库存单位；数字必须是用户说过的。缺数量、单位或对不上时一次问全，这一轮就此结束，等用户回答 |
| `services/answer_gate.py` | 回答给用户看之前检查：没查就报库存或价格、没确认就说已经入库、只说「我去查」却没查、出现内部编号，都退回让模型改一次 |
| `services/claims.py`、`services/recommendation_reason.py` | 推荐的话按句核对，只去掉对不上的那一句，不再整段换掉；全都对不上时才用查询结果写一句 |
| `services/model_view.py` | 查询结果改用中文写给模型，数量带单位，日期写成「明天（12-24）」，拒绝的原因写成一句话 |
| `services/tool_protocol.py` | `json-tools-v3`：工具结果直接作为对象发给模型，历史回答的写法和要求模型输出的写法一致 |

要点：

- 被退回的回答记在 `tool_executions`，`tool` 为 `answer`，用户看不到原文；同一类问题每次运行只退回有限次，用完步数就照常结束。格式不对的回复同样在运行内重写。
- 一次提到多种食材时，v23 到 v25 是一次确认一种；从 v26 起一起确认，见最后一节。
- 记录已经做好的菜，不再受这次对话的时间、厨具和预算限制；保存的忌口仍然拒绝，库存不够时说清差多少。
- `uses` 可以填菜名，也可以填食材。没有一道菜同时用到时，先列用到最多的；点名的菜被排除时，直接说它为什么不行。用户没说过、菜谱里也对不上的词不算数。
- 能撤销的记录不止一条，用户又没说时间，也没说只对得上一条的菜名时，程序列出这些记录来问，不由模型挑最近的一条。
- 这次对话里用户没提过时间，模型填的用时上限就不算数，仍按厨房偏好里的上限。
- 用户问到钱、而列出的菜都缺报价时，回答里一定写明价格算不准。`estimate_purchase` 的数量必须是用户说过的，或者这次运行刚查到的缺口。
- 运行中的程序错误写进服务日志（只有运行编号和调用栈），不再只剩一个 `MODEL_PROTOCOL_ERROR`。
- 带编号的旧请求格式仍然有效：待确认操作的存储和评测的标准答案都用它。

## 封存考试之后的四处修正（2026-12-23，`solomeal-agent-v24`）

依据是 v23 [考试报告](validation/agent-exam-v23-1223.md)里没过的答卷，只用免费的测试验证，没有再跑真实模型，所以没有新的成绩。

- **总数**：库存结果里，能用的和已经过期的分开列，不再让模型自己减。只查一种食材时，回答里的「一共 N」和实际对不上，会退回改一次。
- **几天内到期**：`get_inventory` 增加 `within_days`，由程序按日期筛好，最后一天算在内，已经过期的另列。
- **为什么做不了**：按菜名查菜谱时，结果里直接写明缺哪件厨具、超过用时上限或含忌口。
- **查完报价还要推荐**：推荐之后又查了一种没有报价的食材，回答照样带推荐卡片。

同一版还改了一句话，和页面的规则对上：

- **做完了但库存不够**：助手仍然不替用户记这次做饭，但会说清差多少，并指到「菜谱」页的「记录做完这道菜」，那里按库存里有的扣，也能改实际用量。助手照着转述差多少时，不再被当成「没查过就报库存」退回；说成「已经记录」仍然退回。

## 按用户的需求安排多顿饭（2026-12-24，`solomeal-agent-v25`）

哪几天、哪几餐、几个人、多少预算都由用户说了算，没有固定的「三天晚饭」。工具白名单多了两个：`plan_meals` 排出或修改安排，`get_meal_plan` 查看已经排好的。

模型只把用户的话拆成几组，照抄天数、餐次、人数、想吃的、不吃的和预算；其余由程序完成：

| 文件 | 做什么 |
| --- | --- |
| `services/day_words.py` | 「明天中午」「这周工作日」「周一到周五」「三天」换成具体的日期和餐次，过了饭点的那顿不算；读不准就说明原因，让模型换个说法重填，不猜 |
| `services/agent_schedule.py` | 接着这次对话的草稿或已保存的安排往下改，没提到的几顿不动；没说的人数、用时、厨具按对话里定过的和厨房偏好；「每顿 20 元」按顿数算成总预算；没说排哪几天就问一次 |
| `services/schedule.py`、`services/meal_planner.py` | 挑菜、算账，规则见 [推荐与方案](planning.md) 最后一节 |
| `services/schedule_text.py` | 写回答：排了几顿、哪些要求没满足、排不下时最少要多少钱 |

要点：

- **回答由程序写。** `plan_meals` 成功后这次运行就结束，不再让模型复述，所以菜名、日期和价钱不会说错。
- **工具不写库。** 结果是一张草稿卡片，用户点「就这么安排」时页面才调用 `POST /schedule`。因此它不走 `awaiting_confirmation`，用户可以不确认、直接接着改。
- **「清淡」「招待客人」这类用食材说不清的要求**，程序先把能做的菜列给模型（一次运行只列一次），模型填进 `fitting`；一道都没挑出来，就按库存排并说明。
- 用户没说过的用时上限不算数，和推荐一致。
- 再次对话时，系统消息里有一行说明现在安排到哪天，模型不用先查。

只用脚本模型测过，v25 没有真实模型的成绩。验证见 [记录](validation/meal-schedule-1224.md)。

## 页面怎么显示一次运行（2026-12-24）

| 文件（`frontend/src/`） | 做什么 |
| --- | --- |
| `AgentPanel.tsx` | 对话、输入框、发送与停止；没确认的运行在用户接着说话时先取消 |
| `agentSteps.ts`、`AgentSteps.tsx` | 把已存的工具结果写成一行一步的中文，加一句正在做什么 |
| `AgentConfirm.tsx` | 入库、做饭、撤销、记一餐和保存方案前的确认卡片 |
| `AgentFeedback.tsx` | 「答得不对」 |

- **停止不等模型。** 页面立刻放弃这次运行，再请求 `cancel`；服务端换掉租约，正在进行的那一步回来也写不进去。模型那边已经发出的请求收不回，照样计费。
- **「答得不对」** 走 `POST /api/v1/agent/runs/{id}/feedback`，写进 `agent_runs.wrong_note`（空字符串表示没写原因，`null` 表示没标），不影响运行状态。`python -m app.commands.export_wrong_answers` 导出，用来出新考题。
- 会话列表按 `agent_sessions.updated_at` 倒序。
- `GET /capabilities` 多返回 `memory_enabled`，没有记忆服务时页面不显示管理入口。

验证见 [记录](validation/assistant-page-1224.md)。

## 一次买的东西一起入库（2026-12-24，`solomeal-agent-v26`）

以前买了八样菜要确认八次，目录里没有的食材还得先去库存页添加。现在一句话说完，一张卡片确认一次：

- `prepare_inventory` 的待确认请求在原来那一种之外多了 `more`（最多再带 19 种）。只有一种时，请求、预览和结果的样子和以前一样，评测的标准答案照旧能用。
- 全部在一个事务里写入，有一样对不上就都不写。
- **没登记过的食材跟着第一次入库建好**，卡片上标「新食材」。单位按参考库里这种食材的记法；参考库没有的，按用户说的单位。名字和已有食材互相包含时（「黄土豆」和「土豆」）不新建，退回让模型用已有的名字重试，免得同一种东西记成两样。用户没说过的名字也不新建。
- **没说放哪里时**，放上次放的地方；第一次按种类猜：米面、薯类、油盐糖放常温，名字带「冻」的放冷冻，其余冷藏。
- **等确认时改口**：下一轮的对话里会写明上次没确认的清单，模型改其中一样时，其余的一起重新写上。
- 缺数量或单位仍然一次问全，问清之前什么都不提交。

提示词没有改，工具收下的内容和对话历史变了，所以升了版本。只用脚本模型测过，v26 没有真实模型的成绩。验证见 [记录](validation/stock-list-1224.md)。
