# 校园便利店补货计划与缺货预警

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

打开终端给出的本地地址。看板提供三个页面。

| 页面 | 能做什么 |
| --- | --- |
| 补货工作台 | 按日期查看采购动作、预计首次短缺、在途库存、限配原因和当日剩余预算。下载采购单 CSV。 |
| 策略回测 | 切换四种需求与供应情景，比较三套安全库存策略。调整预算、备用金、覆盖天数和供应延迟。 |
| 商品与订单 | 查看需求、预测和库存轨迹，回看订单承诺及仿真到货日期。下载逐日计划 CSV。 |

### 命令行与数据

回测命令仅使用 Python 标准库，可在安装看板依赖前运行。

```bash
python3 -m planner.cli backtest
python3 -m planner.cli backtest --budget 1600 --reserve 80 --cover-days 4 --output outputs/tight
python3 -m unittest discover -s tests -v
```

输出目录含 `metrics.csv`、`report.md`、`daily_plan.csv`、`budget_ledger.csv` 和 `orders.csv`。后面三个文件默认导出复合压力情景下风险分层策略的明细。可用 `python3 -m planner.cli generate` 重建内置数据。要回测自有数据，用同样列名准备两个 CSV 并传入 `--data 路径`。看板直接加载本项目的演示数据。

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
| 库存计划 | 比较固定安全量、固定天数和风险分层。风险分层用历史提前期累计预测低估分位数，并为高优先级 SKU 留更高的最低覆盖。 |
| 补货计划 | 按日期扣除需求、叠加在途到货。常规计划遵守整箱和最小起订量。 |
| 采购限配 | 分别对常规和加急计划解多选背包。在预算内考虑缺货时间、商品优先级、缺货件数与期末缓冲。 |
| 异常管理 | 展示预计缺货、到货改期、预算限配和启用备用金。在承诺日未收到后，才更新仿真的延误信息。 |

### 这个项目的设计亮点

1. **以预计可挽回的缺货决定是否加急。** 单独预留的 100 元只用于次日加急。只有常规订单来不及覆盖、且加急到货后仍能挽回需求时，系统才考虑使用这笔钱。
2. **并行比较同一 SKU 的采购批量。** 在资金有限时，系统可以给多个商品各分配可执行的箱数。计算还比较多买一箱预计能减少多少未满足需求。
3. **给计划员一张可解释的行动表。** 每条建议能查到当时的在手、在途、安全库存、预计首次短缺、采购金额和预计减少的缺货件数。回测时另行核对真实仿真到货与实际需求。

进一步的公式、指标口径、数据字典与假设见 [方法说明](methodology.md)。

## 默认仿真结果

以下是 84 天复合压力情景，部分商品需求突然上升且部分常规订单晚到 2 天。三套策略使用同样的订单、预算规则，其采购决策分别由各自安全库存生成。

| 安全库存策略 | 数量满足率 | 关键 SKU 满足率 | 未满足件数 | 平均库存金额 |
| --- | ---: | ---: | ---: | ---: |
| 固定安全库存 | 98.16% | 98.12% | 70 | ¥391.94 |
| 固定 5 天覆盖 | 97.69% | 96.90% | 88 | ¥444.20 |
| 风险分层缓冲 | **98.64%** | **99.72%** | **52** | **¥343.53** |

风险分层相较固定 5 天覆盖少 36 件未满足需求，平均库存金额低 22.7%。同一总预算下，风险分层把 100 元留给加急时短缺 52 件，将全部预算开放给常规采购时短缺 80 件。单独的延迟情景中，两个基线均无短缺，风险分层短缺 1 件且平均库存金额最低。完整数据和全部情景见 [可复现仿真结果](results.md)。这些数字来自模拟案例。

## MySQL 分析

在 MySQL 8.0.19 或更新版本创建独立数据库 `campus_supply_plan`。仿真和看板本身可直接以 CSV 运行。

```bash
python3 -m planner.cli backtest
python3 sql/export_mysql.py
mysql -u root -p < sql/schema.sql
mysql -u root -p < outputs/import.sql
mysql -u root -p < sql/planner_queries.sql
```

使用 Sequel Ace 时，按同样顺序执行三个 SQL 文件。每组仿真用不同的 `--run-id` 导入，并在查询脚本中选择该编号。商品编码代表同一商品。若需要用同一编码保存多套互相冲突的商品主数据，请分别使用独立库。

## 参考

- 参考咖啡店项目的「需求预测 → 库存策略 → 仿真验证」结构。[Café Demand Forecasting & Reorder Simulator](https://github.com/AmirhosseinHonardoust/Cafe-Demand-Forecasting-Reorder-Simulator)
- 参考英国零售项目将采购规格、最小起订量和建议下单量放在同一工作台的思路。[UK Online Retail Inventory Optimization](https://github.com/Aryansgit-web/Demand-Forecasting-Inventory-Optimization-Using-Machine-Learning)
- 安全库存的覆盖天数法与零售约束补货参考。[Oracle Replenishment Planning](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/25d/faurp/how-safety-stock-is-calculated-in-oracle-replenishment-planning.html) · [Oracle Retail Inventory Planning](https://docs.oracle.com/en/industries/retail/retail-inventory-planning-optimization-cloud/24.1.101.0/ipoug/ch-Introduction.htm)
- 规划工作台、异常处理与库存策略对照的行业背景。[BCG Supply Chain Planning 2026](https://web-assets.bcg.com/31/d1/7fb969734ac58329d8df571006e9/supply-chain-planning-2026-report-feb-2026.pdf)
