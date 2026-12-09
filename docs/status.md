# 项目状态

最后更新：2026-12-09。本文件是项目当前状态的唯一入口，保持简短；验证细节放在 `docs/validation/` 的报告里。

## 总览

所有已规划的功能都已合入 `main`（最后一次功能提交 `b6fae29`，2026-10-30），之后没有新的开发。F9（日历统计）按用户意愿暂缓。

| 模块 | 状态 | 说明 |
| --- | --- | --- |
| 核心闭环：库存、菜谱、推荐、报价采购、做饭与撤销 | 完成 | 设计见 [推荐与方案](planning.md)、[数据模型](data-model.md) |
| 功能扩展 F1～F8 | 完成 | 菜谱发现、收藏与口味反馈、做饭模式与计时、个人用时估计、推荐场景、合并采购、今天首页；记录见 [功能执行记录](history/feature-expansion-progress.md) |
| 后端工程增强 M0～M5 | 完成 | 推荐与首页 SQL 批量化、PaddleOCR + 视觉模型三种识别模式、Celery/RabbitMQ 异步小票任务、联合备份恢复；见 [交付说明](history/backend-engineering-delivery-1015.md) |
| 主动提醒 M1 | 完成 | 临期和采购滞留信号、首页提醒与恢复、定时 tick；见 [主动提醒](proactivity.md) |
| Mem0 长期偏好 | 完成，默认关闭 | 见 [Mem0 集成说明](mem0-personalization.md) |
| 单 Agent 助手 | 完成，默认关闭 | 效果评测未达门槛，见下方缺口 3 |

## 最近一次验证

`main` @ `b6fae29` 的 [CI 运行](https://github.com/xpzzzzz/SoloMeal/actions/runs/41030898319)全部通过：

- 后端：真实 MySQL 869 通过；SQLite 848 通过、21 个 MySQL 专属用例跳过
- 前端单测 68 通过；浏览器流程 47 通过、4 个条件跳过
- 完整 Compose 流水线：从零构建 API/Worker/Web，迁移、演示数据、CPU OCR 三模式、Broker/Worker 重启，再把 SQL、私有图片和未发布任务恢复到新项目

## 已知缺口

1. **没有发布版本**：还没有 tag 或 GitHub Release。
2. **没有在真实的新机器上部署过**。CI 的 `receipt-pipeline` 作业每次都在干净的 runner 上从零构建并做备份恢复，覆盖了大部分「新主机」步骤；但 HTTPS、公网访问控制、主机断电和 MySQL 数据盘写满都没有做过。
3. **Agent 效果未达标**：历史 v19 合成留出评测 48/60（80%），低于预定的 85% 门槛；之后的修复只在已经暴露过的场景上回归，没有新的留出评测。独立人工清晰度评价已由用户取消，不算通过。见 [留出报告](validation/p8-cohort-v19-holdout-0914.md)。
4. **浏览器测试偶发失败**：压力复验 180 次场景运行里有 4 次首个页面导航超过 30 秒，根因没有查清。见 [压力复验](validation/e2e-stress-0918.md)。
5. **小票识别样本少**：真实小票只验证过 3 张（且已用于调试），没有独立留出样本；OCR/视觉的准确率没有通用结论。
6. **大数据量边界**：前端列表一次最多读 10000 条；会话中的嵌套历史没有总量上限。
7. **登录状态只在内存**：刷新页面需要重新登录。

## 仓库里的待处理项

- Dependabot [#5](https://github.com/xpzzzzz/SoloMeal/pull/5)（setup-python 7.1.0）：CI 通过，可以合并。
- Dependabot [#4](https://github.com/xpzzzzz/SoloMeal/pull/4)（setup-node 7.1.0）：10 月的 CI 在 `browser-e2e` 失败，基于旧 `main`，需要 rebase 后重跑。
- 远程分支 `codex/f1-f8-feature-sync`、`codex/backend-engineering-m5-1015`、`codex/mem0-personalization-safeguards`、`codex/proactivity-m1-1030` 都已完整合入 `main`，可以删除。

## 建议的下一步（按优先级）

1. **收个尾，发布 v1.0**：合并整理 PR 和 Dependabot，打 `v1.0.0` tag 并写一页 Release 说明。成本最低，让项目有一个明确的完成点。
2. **登录保持**：改成 HttpOnly Cookie 会话（或刷新令牌），刷新页面不掉登录。这是日常使用里最明显的体验问题。
3. **拆分大文件**：`frontend/src/main.tsx`（所有页面和偏好、菜谱编辑都在里面）按页面拆分，并加上路由让刷新后停留在当前页；后端 `services/recipe_discovery.py`、`services/food.py`、`services/agent.py` 按职责拆小。
4. **查清浏览器测试偶发超时**：在 CI 失败时保存 Playwright trace，用真实失败样本定位，而不是放宽超时。
5. **依赖更新**：Dependabot 目前只管 GitHub Actions。建议给 `backend/requirements*.lock` 和 `frontend/package-lock.json` 也开月度、分组的更新。
6. **如果要用于展示**：部署一个带 HTTPS 和演示账号的公网实例，比 README 更直观。
7. **如果还在意 Agent 效果**：需要一批新的、未见过的留出场景重新评测（要调用付费模型，需事先确认预算）。否则可以把 Agent 定位为可选的辅助功能，`backend/scripts/` 里的评测脚本归档。
