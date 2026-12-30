# 项目状态

最后更新：2026-12-24。本文件是项目当前状态的唯一入口，保持简短；验证细节放在 `docs/validation/` 的报告里。

## 总览

当前版本 **v1.0.0**（2026-12-09）。所有已规划的功能都已合入 `main`（最后一次功能提交 `b6fae29`，2026-10-30）；2026-12-09 做了一次仓库整理（[PR #6](https://github.com/xpzzzzz/SoloMeal/pull/6)：移除旧插件、精简文档、前端统一格式），没有改变产品行为。F9（日历统计）按用户意愿暂缓。

| 模块 | 状态 | 说明 |
| --- | --- | --- |
| 核心闭环：库存、菜谱、推荐、报价采购、做饭与撤销 | 完成 | 日期统一按北京时间；做完的饭可以按实际用量记，缺料也能记；用完的食材自动收起（[记录](validation/kitchen-day-and-cooked-amounts-1223.md)）。新用户自带 60 道一人份家常菜，常备调料不再算缺（[记录](validation/starter-recipes-1224.md)）。设计见 [推荐与方案](planning.md)、[数据模型](data-model.md) |
| 功能扩展 F1～F8 | 完成 | 菜谱发现、收藏与口味反馈、做饭模式与计时、个人用时估计、推荐场景、合并采购、今天首页；记录见 [功能执行记录](history/feature-expansion-progress.md) |
| 后端工程增强 M0～M5 | 完成 | 推荐与首页 SQL 批量化、PaddleOCR + 视觉模型三种识别模式、Celery/RabbitMQ 异步小票任务、联合备份恢复；见 [交付说明](history/backend-engineering-delivery-1015.md) |
| 主动提醒 M1 | 完成 | 临期、采购滞留和营养缺口（需单独打开）信号、首页提醒与恢复、定时 tick；见 [主动提醒](proactivity.md) |
| Mem0 长期偏好 | 完成，默认关闭 | 见 [Mem0 集成说明](mem0-personalization.md) |
| 单 Agent 助手 | 完成，默认关闭 | 菜谱多（试到 80 道）或库存记录多时不再失败，推荐改成卡片加一句核对过的理由（[记录](validation/agent-large-kitchen-1222.md)）；v23 把提示词从约 120 条压到 23 条，换算、核对和追问交给程序；封存考试一次成功率 93.0%（旧版 82.0%），达标（[报告](validation/agent-exam-v23-1223.md)） |
| 助手页面 | 重做（2026-12-24） | 普通聊天版面，每一步用人话写出来，运行中能停止，等确认时能直接改口，答错了点一下就记住并能导出成考题（[记录](validation/assistant-page-1224.md)）；一次买的几样东西一起确认入库，没登记过的食材跟着建好（[记录](validation/stock-list-1224.md)） |
| 按需求安排几顿饭 | 第一版（2026-12-24） | 一句话说清哪几天、几个人、预算、想吃什么，助手一次排好；库存和预算合在一起算，能接着改、没做能顺延，确认才保存；配米饭、早餐像早餐、两个人两道菜；只用脚本模型测过（[记录](validation/meal-schedule-1224.md)、[改进](validation/meal-schedule-table-1224.md)） |
| 用户视角走查 | 2026-12-10 一轮完成 | 新用户从注册走到做饭、营养、采购和手机端，修了 14 处，随后补完剩下的 4 处；见 [走查报告](validation/ux-walkthrough-1210.md)、[补做记录](validation/ux-walkthrough-followup-1210.md) |
| 界面简化 | 三轮完成（2026-12-22） | 首页只留推荐、营养、要处理，推荐卡片改成插画加菜名，营养入口常驻导航（[第一轮](validation/ui-simplification-1222.md)）；库存改成带小图的食材卡片，菜谱库、采购、营养、做饭、设置、用餐记录去掉说明文字，次要字段收起（[第二轮](validation/ui-simplification-round2-1222.md)）；小票录入和发现菜谱去掉说明和版本号（[第三轮](validation/ui-simplification-round3-1222.md)） |
| 做饭语音 | 第一版（2026-12-24） | 念步骤，听「下一步」「上一步」「再说一遍」「用料」，识别在浏览器里完成，不联网；只用合成人声测过；手机在家里 Wi-Fi 上用要叠加 HTTPS 入口（[部署说明](../deploy/README.md)），还没在真手机上试过（[记录](validation/voice-cooking-1224.md)） |
| 手机做饭页 | 重做（2026-12-24） | 做饭占满手机屏幕，一次一步、大字，这一步的用料画成图，「下一步」即算完成；还没在真手机上试过（[记录](validation/cooking-page-1224.md)） |
| 个人营养助手 | P0～P2 完成，默认关闭 | 参考库、食材营养设置、菜谱每份营养、每日目标、饮食记录、单日/近 7 天对照、营养页和首页块；推荐的「补营养」场景和营养标签、「加一样」、助手的营养工具（P2）；营养缺口的下午提醒（需单独打开）；每周食物类别提醒和按缺口补采购未做。见 [营养助手](nutrition.md)，验证见 [P0/P1 报告](validation/nutrition-assistant-1210.md)、[P2 报告](validation/nutrition-p2-1210.md)、[提醒报告](validation/nutrition-gap-reminder-1210.md) |

## 最近一次验证

v1.0.0 之前，[PR #6](https://github.com/xpzzzzz/SoloMeal/pull/6) 的 CI 全部通过，规模与 `main` @ `b6fae29` 的 [CI 运行](https://github.com/xpzzzzz/SoloMeal/actions/runs/41030898319)一致：

- 后端：真实 MySQL 869 通过；SQLite 848 通过、21 个 MySQL 专属用例跳过
- 前端单测 68 通过；浏览器流程 47 通过、4 个条件跳过
- 完整 Compose 流水线：从零构建 API/Worker/Web，迁移、演示数据、CPU OCR 三模式、Broker/Worker 重启，再把 SQL、私有图片和未发布任务恢复到新项目

## 已知缺口

1. **没有在真实的新机器上部署过**。CI 的 `receipt-pipeline` 作业每次都在干净的 runner 上从零构建并做备份恢复，覆盖了大部分「新主机」步骤；但 HTTPS、公网访问控制、主机断电和 MySQL 数据盘写满都没有做过。
2. **助手的最新修正没有真实模型成绩**：v23 封存考试里答不好的几种问法（一共还剩多少、几天内到期、为什么做不了）在 v24 里按原因修了，v25 加了多顿安排，v26 改成几样食材一起入库，都只用免费的测试验证过，见 [Agent 运行机制](agent.md)最后两节。题目是编的，没有真实用户的数据；独立人工清晰度评价已由用户取消，不算通过。见 [v23 考试报告](validation/agent-exam-v23-1223.md)。
3. **浏览器测试偶发失败**：压力复验 180 次场景运行里有 4 次首个页面导航超过 30 秒，根因没有查清。见 [压力复验](validation/e2e-stress-0918.md)。现在首次打开页面失败时会把请求时间线、页面状态和截图存到 `frontend/.tmp-e2e/first-load-*`，CI 失败时作为 `browser-e2e-first-load` 产物上传，等下一次出现时据此定位。
4. **小票识别样本少**：真实小票只验证过 3 张（且已用于调试），没有独立留出样本；OCR/视觉的准确率没有通用结论。
5. **大数据量边界**：前端列表一次最多读 10000 条；会话中的嵌套历史没有总量上限。

## 建议的下一步（按优先级）

1. **继续拆分大文件**：前端已按页面拆出库存、用餐记录、偏好、登录和菜谱编辑，并用 URL hash 记住当前页；剩下的菜谱页和 `App.tsx` 共用约 30 个状态，下一步把这些状态收进一个 hook 或 context 再拆。后端最大的 `services/recipe_discovery.py`、`services/food.py`、`services/agent.py` 在 650～830 行，各自职责单一，暂时不值得拆。
2. **依赖更新**：Dependabot 每月对 GitHub Actions 和前端 npm 依赖各开一个分组 PR，需要人看一眼 CI 后合并。Python 的 `backend/requirements*.lock` Dependabot 读不了，仍需手动升级。
3. **如果要用于展示**：部署一个带 HTTPS 和演示账号的公网实例，比 README 更直观。
4. **助手效果**：下次大改时另出一套封存题再考；这次的封存题已经开过卷，以后只能当练习题。
