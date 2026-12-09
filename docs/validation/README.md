# 验证证据存档

这里保存 2026-09 至 2026-10 各次验证的报告和原始证据（日志、JSON、CSV、junit 等），文件名末尾的四位数字是日期（如 `0917` 指 9 月 17 日）。这些文件是当时的记录：不要修改其中的数字和结论，新的验证请新建报告。当前状态请看 [项目状态](../status.md)。

有几个文件仍被代码直接读取，不能移动或改名：`p8-purchase-contract-v2-protocol.json`（`backend/scripts/purchase_contract.py`）和 `p8-purchase-v21-diagnostic-protocol.json`（`backend/scripts/diagnose_purchase.py`）。

想快速了解结论，从这几份开始：

| 报告 | 内容 |
| --- | --- |
| [final-acceptance-checklist-0917.md](final-acceptance-checklist-0917.md) | 截至 2026-09 的验收总表：已收口、部分完成、未通过和对外表述边界 |
| [p8-cohort-v19-holdout-0914.md](p8-cohort-v19-holdout-0914.md) | Agent 合成留出评测（48/60，未达 85% 门槛） |
| [resume-agent-comparison-0923.md](resume-agent-comparison-0923.md) | 工具 Agent 与直接模型的配对比较 |
| [receipt-v5-acceptance-0909.md](receipt-v5-acceptance-0909.md) | 三张真实小票的视觉解析验收 |
| [deployment-restore-0916.md](deployment-restore-0916.md) | Compose 部署与数据库＋私有图片联合恢复 |
| [p9-weaknet-0917.md](p9-weaknet-0917.md)、[p9-agent-ui-weaknet-0917.md](p9-agent-ui-weaknet-0917.md) | 受控弱网下的幂等重试与 Agent 断线恢复 |
| [e2e-stress-0918.md](e2e-stress-0918.md) | 浏览器测试压力复验和 30 秒首导航超时分析 |
| [receipt-async/](receipt-async/)、[ocr/](ocr/) | 异步小票任务（M3/M4）与 OCR 三模式对照（M4.5） |

文件前缀的含义：`p3`～`p9` 对应 [总体计划](../history/solomeal-plan.md) 的阶段；`p8-*` 是 Agent 评测的各轮诊断（`v4`～`v21` 是提示/工具版本）；`backend-m*`、`receipt-async`、`ocr` 属于后端工程增强；`mysql-*` 是真实 MySQL 验证。
