# 校园便利店补货计划与缺货预警



> **在线体验**：[打开 Streamlit 交互看板](https://campus-replenishment-planner.streamlit.app)

**复合压力回测（84 天模拟，ABC-XYZ + VED 风险分层 vs 两条基线）**

- **对比固定 5 天覆盖**：关键 SKU 满足率从 **96.90% 提升到 98.73%**，未满足需求从 **88 件降到 60 件（-31.8%）**，高库存从 **9 降到 5 个 SKU 日**，平均库存金额从 **¥444.20 降到 ¥355.14（-20.0%）**，DOH 从 **6.05 降到 4.82 天**。
- **对比固定安全库存**：关键 SKU 满足率从 **98.12% 提升到 98.73%**，未满足需求从 **70 件降到 60 件（-14.3%）**，高库存从 **8 降到 5 个 SKU 日**，平均库存金额从 **¥391.94 降到 ¥355.14（-9.4%）**，DOH 从 **5.34 降到 4.82 天**。

| 补货工作台 | 策略回测 |
| --- | --- |
| [![补货工作台：缺货、高库存与周度 Excel](docs/images/workbench.png)](docs/images/workbench.png) | [![策略回测：满足率、Forecast Bias 和 DOH](docs/images/backtest.png)](docs/images/backtest.png) |

面向需求计划、补货计划和库存管理的零售规划项目。系统把日需求、在手库存、预计到货、供应商约束和采购资金放进同一套日计划中，给出**今天补什么、补多少、是否加急、哪些订单因预算推后**。

原始设想来自大学生管理生活费。这里把 **2,000 元**转化为每 28 天的采购预算，把其中 **100 元**留给符合条件的加急订单，把 **5 天**作为一套可比较的安全库存覆盖策略。用 **8 个 SKU、42 天预热、84 天评估**，在可重复生成的模拟数据上检验这些规则。

## 运行项目

需要 Python 3.10 或更新版本。进入本目录后执行以下命令。以 Windows PowerShell 为例，虚拟环境激活命令为 `.venv\Scripts\Activate.ps1`。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

打开终端给出的本地地址。看板提供四个页面。

| 页面 | 能做什么 |
| --- | --- |
| 补货工作台 | 同时查看缺货、延期、预算限配及高库存风险，也可下载当日采购单 CSV 和周度 Excel。 |
| 策略回测 | 在四种情景中对照三种策略，检查满足率、WAPE、Forecast Bias、DOH 和库存金额。 |
| ABC-XYZ 分类 | 对照九宫格及每个 SKU 的预热需求价值、累计占比、CV 和缓冲规则。 |
| 商品与订单 | 查看需求、预测和库存轨迹，回看订单承诺及仿真到货日期。下载逐日计划 CSV。 |

### 命令行与数据

回测默认导出 Excel。只需要 CSV 与 Markdown 时，可使用 python3 -m planner.cli backtest --no-excel，在安装看板依赖前运行。

```bash
python3 -m planner.cli backtest
python3 -m planner.cli backtest --budget 1600 --reserve 80 --cover-days 4 --output outputs/tight
python3 -m planner.cli backtest --week-start 2026-10-19 --delay-days 2 --overflow-days 14
python3 -m unittest discover -s tests -v
```

输出目录包括策略对比 `metrics.csv` 和 `report.md`、分类 `abc_xyz.csv`、仿真明细 `daily_plan.csv`、`budget_ledger.csv` 和 `orders.csv`，以及 `weekly_replenishment_pack.xlsx`。CLI 的 Excel 默认取最近七个评估日，也可用 `--week-start` 指定。明细使用复合压力情景下的风险分层策略，KPI 页采用整个评估期的同情景对照。可用 `python3 -m planner.cli generate` 重建内置数据。要回测自有数据，用同样列名准备两个 CSV 并传入 `--data 路径`。看板直接加载本项目的演示数据。

## 计划逻辑

```mermaid
flowchart TD
    D["需求历史和已知活动"] --> F["逐 SKU 滚动预测"]
    F --> P["逐日库存投影"]
    I["库存、在途和到货承诺"] --> P
    P --> A["计算常规采购和加急候选"]
    A --> B["按预算与包装规格分配"]
    B --> O["采购建议、异常和回测指标"]
```

| 能力 | 实现 |
| --- | --- |
| 需求计划 | 每个 SKU 比较 7 日移动平均与同星期移动平均，按最近 28 天的历史单步 MAE 选模型。已知活动单独入模。 |
| 库存计划 | 比较固定安全量、固定天数和风险分层。风险分层基于前 42 天 ABC-XYZ 分类调整覆盖底线与随活动倍数缩放的交期误差分位数，并对关键刚需品施加 VED 底线保护。 |
| 补货计划 | 按日期扣除需求、叠加在途到货。常规计划遵守整箱和最小起订量。 |
| 采购限配 | 分别对常规和加急计划解多选背包。在预算内考虑缺货时间、商品优先级、缺货件数与期末缓冲。 |
| 异常管理 | 同时抓取预计缺货、到货改期、预算限配和高库存。在承诺日未收到后，才更新仿真的延误信息。 |

### 这个项目的设计亮点

1. **以预计可挽回的缺货决定是否加急。** 单独预留的 100 元只用于次日加急。只有常规订单来不及覆盖、且加急到货后仍能挽回需求时，系统才考虑使用这笔钱。
2. **并行比较同一 SKU 的采购批量。** 在资金有限时，系统可以给多个商品各分配可执行的箱数。计算还比较多买一箱预计能减少多少未满足需求。
3. **给计划员一张可解释的行动表。** 每条建议能查到当时的在手、在途、安全库存、预计首次短缺、采购金额和预计减少的缺货件数。回测时另行核对真实仿真到货与实际需求。

进一步的公式、指标口径、数据字典与假设见 [方法说明](methodology.md)。

## 默认仿真结果

84 天复合压力情景的对照如下。固定安全量和固定天数作为基线。三种策略使用同样的需求、预算和采购限制。

| 安全库存策略 | 数量满足率 | 关键 SKU 满足率 | 未满足件数 | 高库存 SKU 日 | 平均库存金额 | DOH |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 固定安全库存 | 98.16% | 98.12% | 70 | 8 | ¥391.94 | 5.34 天 |
| 固定 5 天覆盖 | 97.69% | 96.90% | 88 | 9 | ¥444.20 | 6.05 天 |
| ABC-XYZ 风险分层（含 VED 保底） | **98.43%** | **98.73%** | **60** | **5** | **¥355.14** | **4.82 天** |

同一总预算下，风险分层规则保留 100 元加急金时失销 60 件，全部预算用于常规时失销 95 件（预留应急备用金减少 36.8% 缺货件数）。该情景三种库存策略的 WAPE 均为 26.46%，Bias 均为 +0.46%，因为它们使用同样的需求和预测器。本案例为模拟结果。完整结果和例外见 [可复现仿真结果](results.md)。

### Excel 业务交付

| Sheet | 业务用法 |
| --- | --- |
| PO_建议单 | 按供应商汇总金额、箱数和件数，再核对逐条常规或加急订单的 SKU、下单日与承诺 ETA。 |
| 异常预警清单 | 拉取缺货、延期、预算限配和高库存，并带上覆盖天数、现货和采购动作。 |
| 策略复盘KPI | 比较同一情景完整评估期的满足率、WAPE、Bias、DOH、库存资金和异常。 |

## MySQL 分析

在 MySQL 8.0.19 或更新版本创建独立数据库 `campus_supply_plan`。仿真和看板本身可直接以 CSV 运行。

```bash
python3 -m planner.cli backtest
python3 sql/export_mysql.py
mysql -u root -p < sql/schema.sql
mysql -u root -p < outputs/import.sql
mysql -u root -p < sql/planner_queries.sql
```

使用 Sequel Ace 时，按同样顺序执行三个 SQL 文件。SKU 和全店 KPI 分别位于 `sku_service_kpi`、`store_service_kpi`。已有旧表时可以重跑建表脚本升级；旧运行的新增分类和高库存字段保留为空。每组仿真用不同的 `--run-id` 导入，并在查询脚本中选择该编号。商品编码代表同一商品。若需要用同一编码保存多套互相冲突的商品主数据，请分别使用独立库。

## 参考

- 参考咖啡店项目的「需求预测 → 库存策略 → 仿真验证」结构。[Café Demand Forecasting & Reorder Simulator](https://github.com/AmirhosseinHonardoust/Cafe-Demand-Forecasting-Reorder-Simulator)
- 参考英国零售项目将采购规格、最小起订量和建议下单量放在同一工作台的思路。[UK Online Retail Inventory Optimization](https://github.com/Aryansgit-web/Demand-Forecasting-Inventory-Optimization-Using-Machine-Learning)
- 安全库存的覆盖天数法与零售约束补货参考。[Oracle Replenishment Planning](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/25d/faurp/how-safety-stock-is-calculated-in-oracle-replenishment-planning.html) · [Oracle Retail Inventory Planning](https://docs.oracle.com/en/industries/retail/retail-inventory-planning-optimization-cloud/24.1.101.0/ipoug/ch-Introduction.htm)
- 规划工作台、异常处理与库存策略对照的行业背景。[BCG Supply Chain Planning 2026](https://web-assets.bcg.com/31/d1/7fb969734ac58329d8df571006e9/supply-chain-planning-2026-report-feb-2026.pdf)
