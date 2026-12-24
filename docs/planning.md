# 推荐与方案

> 本文按实现先后记录设计要点，后面的小节会更新前面的说法；当前状态以[项目状态](status.md)为准。

POST /api/v1/recommendations，Bearer认证，body可为{}。
默认使用个人份数、时间、厨具；请求可显式覆盖前三项。请求忌口与已保存忌口取并集，通过用户内标准名/别名解析，不会自动放宽。2026-12-23 起，忌口里写「海鲜」「蛋」这类统称，对应的食材都会排除。

可输入budget（本次补购金额），quotes列表每项包含ingredient_id、package_quantity（规范单位）、package_price、source、observed_on。
整包装数量向上取整；无报价或报价超过30天标unknown/stale，未来日期和重复食材报价拒绝。
当前金额约定人民币元，无实时商品服务；30天是项目可调整策略，不是市场有效期保证。
known_purchase_cost只是已知部分。budget_status为not_requested/unknown/within_estimate，已知部分超预算即拒绝。
within_estimate只表示输入估计下可行；unknown绝不作为预算满足。

库存覆盖与三天内临期覆盖按每种食材需求比例平均，避免把克/毫升/个数相加。score=60*库存覆盖+40*临期覆盖-10*近7天已完成同菜次数。
排序先区分预算未知，再按评分、价格完整性、完整补购成本、recipe_id稳定排序。默认权重如上；请求可配置权重并随方案快照保存，详见下文。
份数缩放和做饭使用相同向上取整规则（个数取整、g/ml至0.001）。不改动库存、不预留、不保存方案。
返回约束、分项评分、缺料、报价来源日期、不可行原因及advisory_only=true。
2026-09-10：每个候选新增required_ingredients，按候选servings输出本次总需求量（仅包含选用食材）。recipe.ingredients仍是recipe.servings份原配方；展示本次用量应使用required_ingredients，不再乘份数。该字段使用做饭共用数量算法，包含piece向上取整及g/ml三位精度。

推荐端点保持只读；可以通过以下方案端点持久化。可选食材与权重配置已实现。报价持久化与采购编辑入库已实现，详见下文；Agent自动重规划仍待验收。


## 方案生命周期（已实现）

- POST /plans：recipe_id+constraints，重新计算规则后保存版本1。
- GET /plans、GET /plans/{id}：当前用户方案及当前版本快照。
- POST /plans/{id}/revisions：recipe_id+constraints+expected_version；只允许pending版本修改，生成不可变新快照并递增版本。
- POST /plans/{id}/confirm：expected_version；显式用户确认做完，按快照份数扣减。写入带Idempotency-Key。

同一key同参数重试返回原结果；不同key不能再次完成已完成方案。库存、日期、偏好、菜谱改变返回409 PLAN_STALE；修订后原版本返回PLAN_CONFLICT。相关批次新增也视作变化，保守要求重新确认。
确认再检查当前别名解析后的忌口，防止别名新增导致快照外约束变化。预算unknown返回BUDGET_UNKNOWN；缺料仍由原库存事务整体拒绝。
撤销用餐保留方案completed以防同方案重扣，用户需新建方案；取消方案和历史版本API/UI已实现，详见下文。

## 2026-09-06 可选配料更新

include_optional默认false，可选项不参与需求、忌口过滤或扣减；true时全部纳入。方案快照保存此选择，确认不得更改。规划与扣减共用quantities.py；常备标记的规则见文末 2026-12-24 一节。

## 2026-09-06 生命周期与评分补充

GET /plans/{id}/revisions按版本返回历史；POST /plans/{id}/cancel接受expected_version和幂等key，pending才能取消，取消后不能修订或确认。同键重试返回原结果；不同键取消终态返回PLAN_CONFLICT。取消不改历史版本、不改库存。菜谱删除导致确认返回PLAN_STALE。

PlanningInput.score_weights包含inventory(60)、expiry(40)、repetition(10)、purchase_cost(0)，每项0~100整数且至少一项正数。score=inventory*覆盖率+expiry*临期覆盖-repetition*重复次数-purchase_cost*完整补购估计元数。无完整报价时成本分项为null；启用成本权重后，未知报价排在完整报价之后。硬约束和预算检查不受权重影响。配置保存在方案request和候选，UI可改排序权重；报价持久化见下文。


## 2026-09-07 保存报价与采购（已实现）

GET /quotes查询当前用户报价；POST /quotes接受PriceQuote、currency=CNY与expected_version（新建0，更新当前版本），需要Idempotency-Key。每用户每食材一条当前报价，不保存独立价格历史；单位取标准食材单位，piece包装必须为整数，未来日期拒绝。

PlanningInput.use_saved_quotes默认true；本次quotes逐食材覆盖保存报价，包括过期的显式报价也不自动改用其他价格。false只采用本次报价。超过30天的报价仍显示来源/日期，但不计为有效价格。方案快照及Agent待批准方案冻结当时相关报价，use_saved_quotes=false；已有历史方案也按旧请求解释，不补入后来价格。按当前库存修订会保留原报价；如需最新报价，重新生成推荐并保存新方案，或API修订时显式传use_saved_quotes=true、quotes=[]。

POST /shopping传plan_id+expected_version，从当前pending方案生成草稿；GET /shopping及/{id}恢复当前用户清单。同一方案版本再次准备返回原清单（含取消/完成状态），需要另一笔时先修订方案。

POST /shopping/{id}/edit传expected_version+items完整替换明细；items含ingredient_id、quantity、unit、actual_cost（本项实际总金额或null）、currency=CNY、location、expires_on/expiry_source。可去掉不购买的条目；至少一项，重复食材拒绝。未知日期和来源必须配对。原需求、估价、来源及预算保存在origin，不随编辑变化。

POST /shopping/{id}/confirm和/cancel均传expected_version，所有写接口需Idempotency-Key。确认整单在owner锁+operations事务内复用add_batch，不执行嵌套commit；任意条目失败全回滚。预算存在时未知实际金额或实际合计超预算拒绝；无预算时金额允许未知。确认是用户记录已购，不下单、不向商店付款。实际价格不会自动变成新报价。

采购草稿生成后独立于方案修订/取消；不自动追随缺料变化。采购确认不确认做饭，入库后需更新原方案再做饭。当前清单不能撤销采购；误录库存通过现有盘点操作更正，并保留事件。界面支持预算输入、报价保存、采购编辑和显式整单确认。验证见validation/shopping-0907.md。

## 2026-12-23 做完的方案照实记下

页面上点「确认做完」时，这一餐已经做好了，`POST /plans/{id}/confirm` 带 `already_cooked: true`，可以附 `used`（和菜谱不同的实际用量）。保存方案之后库存、日期、偏好、报价或预算有变化，都不再拦住记录；库存有多少扣多少，规则见 [数据模型](data-model.md) 的通用规则。菜谱改过或删除仍返回 PLAN_STALE，因为方案里写的已经不是做的那道菜，更新方案后再确认。不带这个字段的请求保持上文的严格检查。

开始做饭前，页面按做饭人数列出库存还差什么，仍可以直接开始，也可以把这道菜加入采购组合。标了常备的食材不算缺。

## 2026-12-24 自带菜谱与常备食材

新用户在页面上注册时带 `starter_recipes: true`，厨房里就有 50 道一人份家常菜和默认厨具（炒锅、煮锅、蒸锅、电饭锅）；不带这个字段的注册和以前一样是空的。菜谱写在 `backend/app/data/recipes/starter-v1.json`，加入后就是用户自己的菜谱，可以改、可以删。`GET /recipes/starter` 返回一共几道、还差几道，`POST /recipes/starter`（需要 Idempotency-Key）只补没有的：

- 同名、按食材别名算同名，或者改过名的自带菜谱，都不重复加，也不覆盖。
- 食材先用厨房里已有的（名称、别名、参考库同义词），没有才新建；不增加库存。
- 厨房记这种食材的单位和菜谱换算不了时，这道菜不加，返回里点名；只是可选配料换算不了，就去掉这一样。

**标了常备的食材不再算缺。** 以前「常备」只是记号，盐没记库存，每道菜都会显示缺盐、要买盐。现在的规则是：家里有记数量就照常扣，没有或不够也不拦着推荐、方案、采购和做饭记录，也不进采购清单；推荐的库存覆盖率不数它们，除非它快到期。用量照常显示在菜谱里。盐用完了要买，手动加进采购即可。

分数和价格都一样时（比如新厨房什么都没记），自带菜谱按清单顺序排，最家常的在前。

## 2026-12-24 一次安排多顿

单顿推荐决定一道菜能不能做、单独看有多合适；`services/meal_planner.py` 在它上面把几顿饭放在一起挑，所有的饭共用一份库存和一个预算：

- 前一顿用掉的食材，后一顿就没有了；买来一整包剩下的，后面的饭接着用；食材只算到它到期那天。
- 同一道菜尽量不重复，前后两天尽量不用同样的食材；一顿两道菜时尽量一荤一素。
- 点名要吃的菜或食材优先满足，默认满足一顿就够，用户说「每顿都要」才顿顿有。
- 预算是硬上限。排不下时给出最省的排法要多少钱，由用户决定加钱还是少排几顿。没有报价的食材算不出钱，会明说。
- 忌口、厨具、用时和单顿推荐是同一套检查，不会因为排不满就放宽；哪一顿没排上，就说明是哪一条拦住的。

做法是按顺序保留最好的 24 个半成品方案往下排，再逐个换菜、两两对调各看几遍。7 天三餐共 21 顿、50 道菜，本地约 1.3 秒。

安排存在 `meal_schedules`，每个用户一份，按版本整份替换。接口：

- `GET /schedule`：还没做的和最近几天漏掉的，连同现在的库存够不够、还要买什么。一顿做没做，从做饭记录推出来，撤销做饭它就变回没做。
- `POST /schedule/preview`：在页面上换一道、去掉一顿、往后顺延，或者把做不成的换掉。只算不写。
- `POST /schedule`：保存，需要 Idempotency-Key 和 `expected_version`；别处改过就拒绝，页面重新读取。
- `POST /schedule/shopping`：把还缺的合成一张采购清单，安排没变时再点一次还是同一张。安排变了，旧清单作废换新的；旧清单已经勾了东西就先不动，提示去处理。

最多往后排 14 天、一共 21 顿。预算从用户说出口那一刻算起，之后按这个安排买的东西从里面扣。
