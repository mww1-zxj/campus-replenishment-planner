from dataclasses import replace

import altair as alt
import pandas as pd
import streamlit as st

from planner.data import DEMO_DIR, read_data
from planner.segmentation import BUFFER_RULES
from planner.workbook import weekly_pack
from planner.simulation import POLICIES, SCENARIOS, Settings, simulate

st.set_page_config(page_title="校园补货计划", page_icon="📦", layout="wide")
st.markdown(
    """
    <style>
    .stApp {background:#f6f8fc}
    .hero {background:#152b3c; color:#e9f1f8; padding:24px 32px;
           border-radius:16px; margin:4px 0 20px}
    .hero h1 {color:#ffffff; margin:0; font-size:2.15rem; line-height:1.3}
    .hero p {margin:10px 0 0; color:#c9dfed}
    [data-testid="stMetric"] {background:white; border:1px solid #dde6ee;
                              border-radius:12px; padding:10px 14px}
    </style>
    <div class="hero"><h1>校园便利店补货计划</h1>
    <p>查看未来缺货风险、安排采购，并比较预算有限时的保供效果。</p></div>
    """,
    unsafe_allow_html=True,
)

TABLE_COLUMNS = {
    "sku": "SKU", "name": "商品", "priority": "保供优先级", "supplier": "供应商",
    "stock_open": "期初现货", "open_order_units": "已下单未到货", "coverage_days": "预计覆盖天数",
    "lead_days": "常规到货天数", "safety_stock": "安全库存", "reorder_point": "补货点",
    "first_shortage_in_days": "预计首次短缺（天后）", "forecast_today": "当日预计需求",
    "forecast_model": "预测方法", "regular_units": "常规采购", "rush_units": "加急采购",
    "order_cost_yuan": "采购金额（元）", "projected_avoided_loss": "预计避免缺货（件）",
    "rush_avoided_early_loss": "加急预计避免到货前缺货（件）",
    "abc_xyz": "ABC-XYZ", "alerts": "异常或动作", "received": "本日实收", "day": "日期",
}
ORDER_COLUMNS = {
    "day": "下单日期", "sku": "SKU", "mode": "采购方式", "quantity": "数量",
    "cost_yuan": "金额（元，含加急费）", "original_eta": "原承诺到货日期",
}


@st.cache_data(show_spinner=False)
def run_plans(scenario: str, settings: Settings):
    products, demand = read_data(DEMO_DIR)
    alternatives = {policy: simulate(products, demand, policy, scenario, settings)
                    for policy in POLICIES}
    without_reserve = simulate(products, demand, "adaptive", scenario,
                               replace(settings, reserve_cents=0))
    without_reserve.policy = "adaptive_no_reserve"
    return alternatives, without_reserve


def download_csv(label: str, table: pd.DataFrame, name: str) -> None:
    st.download_button(label, table.to_csv(index=False).encode("utf-8-sig"), name, "text/csv")


with st.sidebar:
    st.header("仿真设置")
    scenario = st.selectbox("需求与供应情景", SCENARIOS, format_func=SCENARIOS.get, index=3)
    strategy = st.selectbox("查看补货策略", POLICIES, format_func=POLICIES.get, index=2)
    budget = st.slider("28 天周期采购预算（元）", 600, 4000, 2000, step=50)
    reserve = st.slider("其中加急备用金（元）", 0, 500, 100, step=10)
    cover_days = st.slider("固定覆盖策略的安全天数", 1, 14, 5)
    delay_days = st.slider("情景中的部分常规订单延迟（天）", 0, 7, 2)
    overflow_days = st.slider("高库存覆盖门槛（天）", 7, 35, 14)
    st.caption("数据为可复现的模拟数据。所有策略使用相同的需求、初始库存和采购规则。")

settings = Settings(budget * 100, reserve * 100, cover_days, delay_days=delay_days, overflow_days=overflow_days)
with st.spinner("计算补货计划与对照回测…"):
    all_plans, no_reserve = run_plans(scenario, settings)
selected = all_plans[strategy]
days = pd.DataFrame(selected.days)
items = pd.DataFrame(selected.items)
orders = pd.DataFrame(selected.orders, columns=[*ORDER_COLUMNS, "simulated_arrival"])
operations, review, segmentation, audit = st.tabs(["补货工作台", "策略回测", "ABC-XYZ 分类", "商品与订单"])

with operations:
    st.subheader("逐日采购建议")
    selected_day = st.selectbox("计划日期", days["day"].tolist(), index=0, format_func=str)
    day_row = days.loc[days["day"] == selected_day].iloc[0]
    selected_items = items.loc[items["day"] == selected_day].copy()
    has_order = (selected_items["regular_units"] + selected_items["rush_units"]) > 0
    columns = st.columns(5)
    columns[0].metric("建议采购 SKU", int(has_order.sum()))
    columns[1].metric("当日采购承诺", f"¥{day_row['buy_yuan']:,.2f}")
    columns[2].metric("常规采购余额（下单后）", f"¥{day_row['regular_left_yuan']:,.2f}")
    columns[3].metric("加急剩余额度（下单后）", f"¥{day_row['reserve_left_yuan']:,.2f}")
    columns[4].metric("高库存 SKU", int(selected_items["high_inventory"].sum()))
    exceptions_only = st.checkbox("仅显示有异常或采购动作的商品", value=True)
    display = selected_items.loc[has_order | (selected_items["alerts"] != "正常")] if exceptions_only else selected_items
    display = display.sort_values(["first_shortage_in_days", "priority"], ascending=[True, False])
    visible = ["sku", "name", "abc_xyz", "alerts", "stock_open", "open_order_units", "coverage_days",
               "safety_stock", "first_shortage_in_days", "regular_units", "rush_units",
               "order_cost_yuan", "projected_avoided_loss"]
    st.dataframe(display[visible].rename(columns=TABLE_COLUMNS), hide_index=True, width="stretch")
    st.caption("预计短缺基于下单前的在手和已知在途。高库存按未来 7 天日均预测覆盖门槛判断，有现货但未来 7 天预测为零也预警。")
    day_orders = orders.loc[orders["day"] == selected_day, list(ORDER_COLUMNS)]
    actions = st.columns([1, 2])
    with actions[0]:
        download_csv("下载当日采购单 CSV", day_orders.rename(columns=ORDER_COLUMNS), f"orders-{selected_day}.csv")
    with actions[1]:
        st.download_button(
            "下载周度补货 Excel",
            weekly_pack(selected, [*all_plans.values(), no_reserve], settings, selected_day),
            "weekly_replenishment_pack.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    st.caption("Excel 明细从所选日期开始取最多七个评估日；复盘 KPI 使用完整评估期。")

with review:
    st.subheader("同一情景下的策略对照")
    metrics = pd.DataFrame([value.metrics() for value in all_plans.values()])
    metrics["policy"] = metrics["policy"].map(POLICIES)
    labels = {
        "policy": "策略", "fill_rate": "数量满足率", "critical_fill_rate": "关键 SKU 满足率",
        "forecast_wape": "预测 WAPE", "forecast_bias": "Forecast Bias", "doh": "DOH（天）",
        "lost_units": "未满足件数", "stockout_sku_days": "SKU 缺货天数",
        "high_inventory_sku_days": "高库存 SKU 天数",
        "avg_inventory_yuan": "平均库存金额", "buy_yuan": "采购总额",
        "rush_yuan": "加急采购额", "rush_orders": "加急订单数", "budget_limited_sku_days": "预算限配 SKU 天数",
    }
    current = all_plans[strategy].metrics()
    kpis = st.columns(3)
    kpis[0].metric("数量满足率", f"{current['fill_rate']:.2%}" if current["fill_rate"] is not None else "—")
    bias = current["forecast_bias"]
    bias_label = "高估" if bias and bias > 0 else "低估" if bias else "持平"
    kpis[1].metric("Forecast Bias", "—" if bias is None else f"{bias:+.2%} · {bias_label}")
    kpis[2].metric("DOH（天）", "—" if current["doh"] is None else f"{current['doh']:.2f}")
    left, right = st.columns(2)
    for container, metric, axis, fmt in (
        (left, "avg_inventory_yuan", "平均库存金额（元）", ".0f"),
        (right, "lost_units", "未满足需求（件）", "d"),
    ):
        with container:
            chart = alt.Chart(metrics).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
                x=alt.X("policy:N", title=None, axis=alt.Axis(labelAngle=0)),
                y=alt.Y(f"{metric}:Q", title=axis),
                color=alt.Color("policy:N", legend=None, scale=alt.Scale(
                    domain=list(POLICIES.values()), range=["#758ba8", "#1c7581", "#1555aa"],
                )),
                tooltip=[alt.Tooltip("policy:N", title="策略"), alt.Tooltip(f"{metric}:Q", title=axis, format=fmt)],
            ).properties(height=240)
            st.altair_chart(chart, width="stretch")
    formatted = metrics[list(labels)].copy()
    for field in ("fill_rate", "critical_fill_rate", "forecast_wape"):
        formatted[field] = formatted[field].map(lambda v: "—" if pd.isna(v) else f"{v:.2%}")
    formatted["forecast_bias"] = formatted["forecast_bias"].map(lambda v: "—" if pd.isna(v) else f"{v:+.2%}")
    formatted["doh"] = formatted["doh"].map(lambda v: "—" if pd.isna(v) else f"{v:.2f}")
    for field in ("avg_inventory_yuan", "buy_yuan", "rush_yuan"):
        formatted[field] = formatted[field].map(lambda v: f"¥{v:,.2f}")
    st.dataframe(formatted.rename(columns=labels), hide_index=True, width="stretch")
    baseline = no_reserve.metrics()
    adaptive = all_plans["adaptive"].metrics()
    st.markdown("**加急备用金对照 · 风险分层策略**")
    st.write(
        f"在 ¥{budget:,} 相同总预算下，预留 ¥{reserve:,} 时有 **{adaptive['lost_units']} 件**"
        f"未满足需求。全部预算开放给常规采购时有 **{baseline['lost_units']} 件**。"
    )
    st.caption("Bias 为正表示系统性高估，为负表示低估。DOH＝日均期末库存金额 ÷ 日均实际销货成本；区别于工作台的前瞻覆盖天数。")
    download_csv("下载策略指标 CSV", metrics, "strategy-metrics.csv")

with segmentation:
    st.subheader("ABC-XYZ 盘点矩阵")
    st.caption("使用开盘前的 42 天历史。ABC 依据需求件数 × 采购单价；XYZ 依据需求变异系数 CV。")
    matrix = {}
    for xyz in "XYZ":
        matrix[xyz] = []
        for abc in "ABC":
            code = abc + xyz
            floor, quantile = BUFFER_RULES[code]
            names = "、".join(sku for sku, seg in selected.segments.items() if seg.code == code)
            matrix[xyz].append(f"{floor} 天 / P{quantile * 100:.0f}  |  {names or '无商品'}")
    st.dataframe(pd.DataFrame(matrix, index=list("ABC")), width="stretch")
    priorities = items.drop_duplicates("sku").set_index("sku")["priority"].to_dict()
    details = []
    for sku, seg in selected.segments.items():
        priority = int(priorities[sku])
        eff_floor, eff_quantile = seg.effective_buffer_rule(priority)
        rule_text = f"{eff_floor} 天 / P{eff_quantile * 100:.0f}"
        if (eff_floor, eff_quantile) != seg.buffer_rule:
            rule_text += "（VED 保底）"
        details.append({
            "SKU": sku, "保供优先级": priority, "分层": seg.code,
            "暖机价值（元）": round(seg.value_cents / 100, 2),
            "价值贡献": f"{seg.share:.2%}", "累计贡献": f"{seg.cumulative_share:.2%}",
            "CV": "—" if seg.cv is None else f"{seg.cv:.3f}",
            "实际缓冲规则": rule_text,
        })
    st.dataframe(pd.DataFrame(details), hide_index=True, width="stretch")
    st.caption("A/B/C 按价值累计 70% / 90% 分界，跨界 SKU 留在较高一档。X≤0.30，Y≤0.60，其他为 Z。"
               "风险分层采用矩阵的最低天数与预测低估分位数，并对关键刚需品（保供优先级 ≥ 3）施加至少 2 天 / P95 的 VED 底线保护。")

with audit:
    st.subheader("商品库存和供需变化")
    sku = st.selectbox("选择商品", items["sku"].unique().tolist(),
                       format_func=lambda value: items.loc[items["sku"] == value, "name"].iloc[0])
    series = items.loc[items["sku"] == sku]
    plot = series.set_index("day")[["stock_close", "safety_stock", "demand", "forecast_today"]]
    plot.columns = ["日末库存", "安全库存", "实际需求", "预计需求"]
    st.line_chart(plot, x_label="日期", y_label="件数", height=315)
    st.caption("实际需求是仿真事后数据，包含缺货时未成交的需求。库存图使用日末库存。")
    st.markdown("**订单到货记录 · 事后核对**")
    order_history = orders.loc[orders["sku"] == sku].rename(columns={
        **ORDER_COLUMNS, "simulated_arrival": "仿真实际到货日期",
    })
    st.dataframe(order_history, width="stretch", hide_index=True)
    download_csv("下载逐日计划明细 CSV", items, "daily-plan.csv")
