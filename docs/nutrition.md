# 个人营养助手

营养助手是「库存 → 菜谱 → 做饭」闭环上的一层估算：给食材挂上营养参考数据，算出菜谱每份大约含多少营养，之后再记录每天吃了什么、对照目标看还差什么。全部是规则计算，不调用模型。完整设计见 [设计方案](https://claude.ai/artifact/Jog9JaQuakZsupXJPZ95TH)，本文记录已经实现的部分。

所有数值都是估算，界面写「约」并附带数据覆盖率。它不是医疗或营养建议，不覆盖疾病饮食、孕期、婴幼儿等场景。

## 实现进度

| 阶段 | 内容 | 状态 |
| --- | --- | --- |
| P0 | 内置参考库、食材营养设置、菜谱每份营养（后端） | 已实现 |
| P1 | 每日目标、饮食记录、今日与近 7 天缺口、首页卡片 | 未开始 |
| 前端 | 食材营养设置、菜谱每份营养、营养页 | 等前端按页面拆分合入后再做 |

## 参考库

参考库是随代码发布的只读文件 `backend/app/data/nutrition/reference-foods-v1.json`，进程内加载，不进数据库，所以不需要装载命令，也不会和仓库里的版本不一致。设计方案里原计划建 `reference_foods` 表，实现时改成了文件：参考数据不按用户区分，也不会被用户修改。

- **数据来源**：USDA FoodData Central 的 SR Legacy（2018 年 4 月版），CC0 1.0 公有领域。引用：U.S. Department of Agriculture, Agricultural Research Service. FoodData Central, 2019. fdc.nal.usda.gov。
- **不使用**《中国食物成分表》：它受著作权保护，项目不打包也不抓取。
- **中文映射**：`mapping-v1.csv` 是本项目自己整理的 168 条常见食材（167 个 FDC 条目），包括中文名、别名、食物类别、按个计的份量和体积换算用的份量、可食部比例。部分条目是近似（例如干面条用干意面、油麦菜用罗马生菜），在 `note` 列注明。
- **营养素**：能量、蛋白质、脂肪、碳水化合物、膳食纤维、总糖、钠、饱和脂肪、钙、铁、钾、维生素 C、维生素 A（RAE），均为每 100 g 可食部。FDC 没有的值就是未知，不当作 0。唯一的例外是虾和虾仁的膳食纤维：动物性食物不含膳食纤维，映射表用 `assume_zero` 明确记为 0。

### 重新生成

`fdc-sr-legacy-2018-04-subset/` 是原始发布包里用到的那部分数据（只保留用到的列），测试按 sha256 校验它没有被手改，并检查用它重新生成的 JSON 与提交的一致：

```bash
cd backend
python scripts/build_reference_foods.py           # 用子集重新生成 JSON
python scripts/build_reference_foods.py --check   # 只检查是否一致
python scripts/build_reference_foods.py --fdc-dir <解压后的完整 SR Legacy 目录>
```

完整发布包是 `FoodData_Central_sr_legacy_food_csv_2018-04.zip`（sha256 `b80817294b8850530aaedf2e515c02593b1824f763a0ff356e5c2081643e6fd0`）。带骨、带壳食材的可食部比例取自 SR28 的 `FOOD_DES` 废弃率（`sr28asc.zip`，sha256 `8308fd1d224ef1e5331093748007180da01a7ac713cbac6a1f5bc2a03e1ee70a`）。

## 食材营养设置

表 `ingredient_nutrition`，每个用户食材最多一行，复合外键指向 `ingredients`。

- **没有行**：按食材名精确匹配参考库的名称和别名，找不到再试这个食材的用户别名。匹配上是「自动匹配」（`auto`），否则是「未匹配」（`unmatched`）。读取时匹配，所以小票、示例菜谱、菜谱发现等任何途径新建的食材都适用，参考库升级后也会自动用上新名字。
- **有行**：`reference`（确认或改选参考食物，状态 `confirmed`）、`custom`（按包装营养成分表填每 100 g 或每 100 ml）、`skip`（水这类不计营养的食材）。
- 每个重量 `grams_per_piece`、密度 `g_per_ml`、可食部比例 `edible_fraction`、食物类别 `food_group` 可以单独覆盖，留空就用参考库的值。
- 保存是整份提交，带 `Idempotency-Key` 和 `expected_version`（还没有行时为 0）。

## 计算规则

代码在 `backend/app/services/nutrition.py`，全部用 Decimal。

- **换算成克**：g 直接用；ml 乘密度；piece 乘每个重量。缺密度或每个重量就是未知，程序不猜。
- **可食部**：按克或毫升记的量理解为购买时的状态，乘可食部比例（默认 1；排骨 0.70、鸡腿 0.73、鸡翅 0.62、鸭肉 0.72、带壳虾 0.87）。按个计的重量本身就是可食部重量，不再乘。
- **烹调**：不计烹调损失和吸油，油、盐、酱油按用量全部计入。
- **菜谱每份**：各配料之和 ÷ 菜谱份数 × `portion`；可选配料由 `include_optional` 决定。
- **覆盖率**：某项营养素的覆盖率 = 这项有数据的配料克数 ÷ 全部配料克数（不计营养的配料不算）。只要有一项配料换算不出克数，就无法加权，覆盖率为空。界面在覆盖率低于 80% 时只写「数据不足」。
- **食物类别**：按可食部克数汇总，供以后的「蔬菜、水果、奶类够不够」使用。

## 接口

都在 `/api/v1` 下，需要登录。

| 接口 | 用途 |
| --- | --- |
| `GET /nutrition/foods?q=` | 搜索参考库，完全匹配排在前面 |
| `GET /nutrition/ingredients` | 当前用户全部食材的营养设置和匹配状态（分页） |
| `GET /ingredients/{id}/nutrition` | 单个食材的营养设置 |
| `PUT /ingredients/{id}/nutrition` | 保存营养设置；参考食物不存在时返回 `NUTRITION_REFERENCE_UNKNOWN` |
| `GET /recipes/{id}/nutrition?portion=1&include_optional=false` | 菜谱每份营养、覆盖率、食物类别克数和每项配料的状态 |
