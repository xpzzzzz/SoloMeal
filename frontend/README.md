# SoloMeal 前端

React 19 + TypeScript + Vite，没有使用路由库或状态管理库。

## 开发

先按 [后端说明](../backend/README.md) 在 `127.0.0.1:8000` 启动 API，然后在本目录：

```bash
npm ci
npm run dev        # http://127.0.0.1:5173，/api 和 /health 代理到 8000 端口
```

首次使用时注册账号即可，菜谱里会有 60 道自带的家常菜，库存是空的；以前的账号可以在菜谱页把它们加进来。

## 代码结构

| 文件 | 内容 |
| --- | --- |
| `src/main.tsx`、`src/App.tsx` | 入口；`App` 持有登录会话和各页面共享的数据，负责导航，菜谱页目前也还在里面 |
| `src/route.ts` | 每个页面对应一个 URL hash（如 `#/inventory`），刷新和浏览器后退都停留在对应页面 |
| `src/LoginScreen.tsx` | 登录、注册和「正在恢复登录」 |
| `src/InventoryPage.tsx`、`src/HistoryPage.tsx`、`src/PreferencesPanel.tsx` | 食材库存、用餐记录、厨房偏好 |
| `src/RecipeEditor.tsx`、`src/kitchen.ts` | 菜谱编辑表单；共享的数据类型和小工具 |
| `src/HomePanel.tsx` | 「今天」首页与主动提醒 |
| `src/NutritionPage.tsx`、`src/MealLogForm.tsx`、`src/IngredientNutritionPanel.tsx`、`src/NutritionSettings.tsx`、`src/RecipeNutrition.tsx`、`src/NutritionTargets.tsx`、`src/nutritionText.ts` | 营养助手：营养页、记一餐、食材营养数据、营养目标设置、菜谱每份营养、目标进度和文案（默认关闭，在厨房偏好里打开） |
| `src/RecommendationPanel.tsx`、`src/CookingMode.tsx` | 推荐与做饭模式（步骤、计时、实际用时） |
| `src/ShoppingPanel.tsx`、`src/CombinedShoppingPanel.tsx` | 报价与采购清单 |
| `src/ReceiptPanel.tsx`、`src/DiscoveryPanel.tsx` | 小票草稿核对、菜谱候选生成 |
| `src/AgentPanel.tsx`、`src/AgentSteps.tsx`、`src/AgentConfirm.tsx`、`src/AgentFeedback.tsx`、`src/AgentMemory.tsx`、`src/agentSteps.ts`、`src/agentMessages.ts`、`src/sse.ts`、`src/agent.css` | 一人食助手：对话、每一步在做什么、确认、标记答错、长期口味，以及运行状态的 SSE 同步 |
| `src/session.ts` | 请求边界：登录代次隔离、离线识别、分页读取完整列表 |
| `src/errorText.ts` | 服务端错误码到中文提示的映射 |

页面令牌只保存在内存里；刷新页面时用 HttpOnly 会话 Cookie 换一个新令牌，所以不用重新登录（会话默认 24 小时有效，不会因刷新而延长）。需要幂等的写操作（入库、做饭、采购确认等）在重试时复用同一个 `Idempotency-Key`。

## 测试与格式

```bash
npm test               # src/ 里纯逻辑模块的单测（tests/*.test.mjs）
npm run build          # tsc 类型检查 + 生产构建
npm run format         # Prettier 格式化 src/、tests/、e2e/
npm run format:check   # CI 用的格式检查
npm run e2e            # 构建后串行运行 e2e/*.test.mjs
```

首次运行 e2e 前安装浏览器：`npx playwright install chromium`（Linux 上加 `--with-deps`）。每个 e2e 文件会在空闲端口上启动一个隔离的后端夹具（`../backend/scripts/browser_fixture.py`，临时 SQLite、脚本模型、只监听 127.0.0.1），不调用真实模型。夹具默认用 `../backend/.venv` 里的 Python，也可以用 `SOLOMEAL_PYTHON` 指定。截图写到被忽略的 `.tmp-e2e/`。

README 里的截图用 `node e2e/readme-shots.mjs` 重新拍（先 `npm run build`）：它起一个临时夹具，填演示数据，写到 `../docs/images/`。

`e2e/deployed-*.mjs` 和 `e2e/deployment-smoke.mjs` 不属于自动套件，是针对已部署环境手动运行的检查；`receipt-*-live` 几个用例只在提供真实部署地址时运行，否则跳过。
