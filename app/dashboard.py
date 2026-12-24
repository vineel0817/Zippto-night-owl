"""Interactive business analytics dashboard for Zippto Night Owl.

Connects read-only to ``zippto.duckdb`` via ``app/data_access.py`` and renders
all seven executive and operational analysis sections using Streamlit and Plotly.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from data_access import (  # noqa: E402
    ALL_CITIES,
    get_city_net_gmv,
    get_city_night_contribution_margin,
    get_contribution_margin_night_vs_day,
    get_executive_kpis,
    get_experiment_analysis,
    get_hourly_profile,
    get_night_repeat_analysis,
    get_night_vs_day_performance,
    get_refund_analysis,
    get_weekly_trend,
    load_phase2_audit_summary,
)


st.set_page_config(
    page_title="Zippto Night Owl — Night Delivery Profitability",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Subtle executive styling for KPI cards and negative margin callouts.
st.markdown(
    """
    <style>
    .block-container { padding-top: 1.5rem; padding-bottom: 2.5rem; }
    .kpi-card {
        background: #ffffff;
        border: 1px solid #e5e7eb;
        border-radius: 10px;
        padding: 14px 16px;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
    }
    .kpi-label {
        font-size: 0.80rem;
        color: #4b5563;
        font-weight: 600;
        margin-bottom: 4px;
    }
    .kpi-value {
        font-size: 1.55rem;
        font-weight: 700;
        color: #111827;
        line-height: 1.2;
    }
    .kpi-value-neg {
        color: #c81e1e;
    }
    .kpi-value-pos {
        color: #047857;
    }
    .kpi-sub {
        font-size: 0.78rem;
        color: #6b7280;
        margin-top: 4px;
    }
    .alert-neg {
        background-color: #fef2f2;
        border-left: 4px solid #dc2626;
        padding: 12px 16px;
        border-radius: 6px;
        color: #7f1d1d;
        margin: 8px 0 14px 0;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


NIGHT_COLOR = "#1e3a8a"
DAY_COLOR = "#0ea5e9"
POS_COLOR = "#059669"
NEG_COLOR = "#dc2626"
REFUND_COLOR = "#f59e0b"


def format_inr(amount: float, decimals: int = 2, compact: bool = False) -> str:
    """Format an amount in Indian Rupees with proper Indian grouping or compact Cr/L."""
    sign = "-" if amount < 0 else ""
    val = abs(float(amount))

    if compact:
        if val >= 1e7:
            return f"{sign}₹{val / 1e7:.2f} Cr"
        if val >= 1e5:
            return f"{sign}₹{val / 1e5:.2f} L"

    formatted = f"{val:,.{decimals}f}"
    # Convert standard 3-digit grouping to Indian numbering (e.g., 32,123,771.74 -> 3,21,23,771.74)
    if "." in formatted:
        int_part, dec_part = formatted.split(".")
    else:
        int_part, dec_part = formatted, ""
    digits = int_part.replace(",", "")
    if len(digits) > 3:
        last3 = digits[-3:]
        rest = digits[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        int_indian = ",".join(reversed(groups)) + "," + last3
    else:
        int_indian = digits

    if decimals > 0:
        return f"{sign}₹{int_indian}.{dec_part}"
    return f"{sign}₹{int_indian}"


def render_kpi_card(label: str, value: str, subtext: str = "", tone: str = "neutral") -> None:
    """Render a styled KPI card with optional positive/negative value emphasis."""
    val_cls = "kpi-value"
    if tone == "negative":
        val_cls += " kpi-value-neg"
    elif tone == "positive":
        val_cls += " kpi-value-pos"
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{label}</div>
            <div class="{val_cls}">{value}</div>
            <div class="kpi-sub">{subtext}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def apply_period_filter(df: pd.DataFrame, period_choice: str, period_col: str = "order_period") -> pd.DataFrame:
    """Optionally filter a Night/Day table based on the sidebar period selector."""
    if period_choice == "Night Only (00:00–04:00 IST)":
        return df[df[period_col].str.startswith("Night")].copy()
    if period_choice == "Day Only (04:00–24:00 IST)":
        return df[df[period_col].str.startswith("Day")].copy()
    return df


# ---------------------------------------------------------------------------
# Sidebar Controls
# ---------------------------------------------------------------------------
with st.sidebar:
    st.title("🦉 Zippto Night Owl")
    st.caption("Night Delivery Profitability Analysis (Weeks 1–16, IST)")

    selected_cities = st.multiselect(
        "Filter Cities",
        options=ALL_CITIES,
        default=ALL_CITIES,
        help="Filter all charts and KPIs by one or more operating cities.",
    )
    if not selected_cities:
        st.warning("No city selected — showing all 4 cities.")
        selected_cities = list(ALL_CITIES)

    period_focus = st.radio(
        "Period Focus (for Trend & Hourly Views)",
        options=[
            "Both Night & Day (Comparison)",
            "Night Only (00:00–04:00 IST)",
            "Day Only (04:00–24:00 IST)",
        ],
        index=0,
    )

    st.divider()
    st.markdown("**Business Rules Applied**")
    st.markdown(
        "- **Night Window:** `00:00–04:00 IST`\n"
        "- **Launch Date:** `28 Sep 2026 00:00 IST`\n"
        "- **Net Revenue:** `22% × (GMV − Discount) + Delivery Fee`\n"
        "- **Night Store Cost:** `₹2,300 / night-enabled store / night`\n"
        "- **Packaging Cost:** `₹7.00 / order`\n"
        "- **Refunds:** Linked to parent order period"
    )

    audit_data = load_phase2_audit_summary()
    ver_df = audit_data["verification"]
    passed = int(ver_df["match"].sum())
    total_checks = len(ver_df)
    st.success(f"Phase 2 SQL vs Pandas Audit: {passed}/{total_checks} passed")


# ---------------------------------------------------------------------------
# Load Filtered Data from DuckDB
# ---------------------------------------------------------------------------
kpis = get_executive_kpis(selected_cities)
weekly_df = get_weekly_trend(selected_cities)
perf_df = get_night_vs_day_performance(selected_cities)
hourly_df = get_hourly_profile(selected_cities)
city_gmv_df = get_city_net_gmv(selected_cities)
cm_period_df = get_contribution_margin_night_vs_day(selected_cities)
cm_city_df = get_city_night_contribution_margin(selected_cities)
repeat_summary_df, repeat_buckets_df = get_night_repeat_analysis(selected_cities)
refund_period_df, refund_city_df = get_refund_analysis(selected_cities)
exp_overall_df, exp_city_df = get_experiment_analysis(selected_cities)

night_cm_row = cm_period_df[cm_period_df["is_night"] == True].iloc[0]
day_cm_row = cm_period_df[cm_period_df["is_night"] == False].iloc[0]
total_net_gmv = float(city_gmv_df["net_gmv_inr"].sum())
worst_city_row = cm_city_df.iloc[0]
repeat_row = repeat_summary_df.iloc[0]
free_row = exp_overall_df[exp_overall_df["experiment_group"] == "free_delivery"].iloc[0]
ctrl_row = exp_overall_df[exp_overall_df["experiment_group"] == "control"].iloc[0]


# ---------------------------------------------------------------------------
# Header & 1. Executive Overview
# ---------------------------------------------------------------------------
st.title("Zippto Night Owl — Night Delivery Profitability Dashboard")
st.caption(
    f"Cities selected: **{', '.join(selected_cities)}** | "
    "Data source: `zippto.duckdb` (cleaned IST orders, parent-attributed refunds, zero-order store-nights included)"
)

st.header("1. Executive Overview")

c1, c2, c3, c4, c5 = st.columns(5)
with c1:
    render_kpi_card(
        "Delivered Orders (16 Weeks)",
        f"{kpis['delivered_16w']:,}",
        f"Since launch: {kpis['total_since_launch']:,} | Cancel rate: {kpis['cancel_rate_pct']:.2f}%",
    )
with c2:
    render_kpi_card(
        "Net GMV (Since Launch)",
        format_inr(total_net_gmv, decimals=2, compact=True),
        f"Exact: {format_inr(total_net_gmv, decimals=2)}",
    )
with c3:
    render_kpi_card(
        "Night Order Share",
        f"{kpis['night_share_pct']:.2f}%",
        f"{kpis['night_orders']:,} night / {kpis['total_since_launch']:,} orders",
    )
with c4:
    night_cm_val = float(night_cm_row["contribution_margin_per_order_inr"])
    day_cm_val = float(day_cm_row["contribution_margin_per_order_inr"])
    render_kpi_card(
        "Night Margin / Order",
        format_inr(night_cm_val, decimals=2),
        f"vs Day: {format_inr(day_cm_val, decimals=2)} / order",
        tone="negative" if night_cm_val < 0 else "positive",
    )
with c5:
    lift_val = float(free_row["pct_lift_vs_control"])
    render_kpi_card(
        "Free-Delivery Night Lift",
        f"+{lift_val:.2f}%" if lift_val >= 0 else f"{lift_val:.2f}%",
        f"{free_row['night_orders_per_assigned_user']:.4f} vs {ctrl_row['night_orders_per_assigned_user']:.4f} orders/user",
        tone="positive" if lift_val > 0 else "negative",
    )

st.markdown(
    f"""
    <div class="alert-neg">
        <strong>Key Profitability Takeaway:</strong> While Night Owl drives strong repeat demand
        (<strong>{repeat_row['night_repeat_rate_pct']:.2f}%</strong> repeat customers) and higher on-time speed
        (<strong>{perf_df[perf_df['is_night'] == True].iloc[0]['on_time_pct']:.2f}%</strong> vs
        <strong>{perf_df[perf_df['is_night'] == False].iloc[0]['on_time_pct']:.2f}%</strong> Day),
        night deliveries currently lose <strong>{format_inr(abs(night_cm_val))}</strong> per order
        (total night loss: <strong>{format_inr(float(night_cm_row['total_contribution_margin_inr']))}</strong>).
        <strong>{worst_city_row['city']}</strong> has the deepest night loss at
        <strong>{format_inr(float(worst_city_row['contribution_margin_per_night_order_inr']))}</strong> per order.
    </div>
    """,
    unsafe_allow_html=True,
)

# Weekly trend chart (Weeks 1-16)
weekly_filtered = apply_period_filter(weekly_df, period_focus)
fig_weekly = px.bar(
    weekly_filtered,
    x="week_start",
    y="delivered_orders",
    color="order_period",
    barmode="stack",
    color_discrete_map={"Night (00:00-04:00 IST)": NIGHT_COLOR, "Day (04:00-24:00 IST)": DAY_COLOR},
    title="Weekly Delivered Order Volume (Weeks 1–16) — Night Owl Launch on 28 Sep 2026",
    labels={"week_start": "Week Starting (IST)", "delivered_orders": "Delivered Orders", "order_period": "Period"},
)
fig_weekly.add_vline(x="2026-09-28", line_dash="dash", line_color="#dc2626")
fig_weekly.add_annotation(
    x="2026-09-28",
    y=1.04,
    yref="paper",
    text="Night Owl Launch (Week 9)",
    showarrow=False,
    font=dict(color="#dc2626", size=12),
)
fig_weekly.update_layout(height=360, legend_title_text="", margin=dict(t=55, b=30))
st.plotly_chart(fig_weekly, width="stretch")

st.caption(
    f"Data Quality Audit (Full Dataset): Removed **{kpis['duplicates_removed']:,}** duplicate order rows "
    f"and converted **{kpis['raw_utc_rows']:,}** raw UTC timestamps to IST."
)

st.divider()

# ---------------------------------------------------------------------------
# 2. Night vs Day Performance
# ---------------------------------------------------------------------------
st.header("2. Night vs Day Performance (Since Launch)")

col_p1, col_p2 = st.columns(2)
with col_p1:
    fig_aov = px.bar(
        perf_df,
        x="order_period",
        y="avg_order_value_inr",
        color="order_period",
        text=perf_df["avg_order_value_inr"].map(lambda v: format_inr(v, 2)),
        color_discrete_map={"Night (00:00-04:00 IST)": NIGHT_COLOR, "Day (04:00-24:00 IST)": DAY_COLOR},
        title="Average Order Value (GMV): Night vs Day",
        labels={"order_period": "", "avg_order_value_inr": "Average Order Value (₹)"},
    )
    fig_aov.update_traces(textposition="outside")
    fig_aov.update_layout(showlegend=False, height=340, yaxis_range=[0, perf_df["avg_order_value_inr"].max() * 1.18])
    st.plotly_chart(fig_aov, width="stretch")

with col_p2:
    fig_ot = px.bar(
        perf_df,
        x="order_period",
        y="on_time_pct",
        color="order_period",
        text=perf_df["on_time_pct"].map(lambda v: f"{v:.2f}%"),
        color_discrete_map={"Night (00:00-04:00 IST)": NIGHT_COLOR, "Day (04:00-24:00 IST)": DAY_COLOR},
        title="On-Time Delivery Rate (% Within Promised Minutes)",
        labels={"order_period": "", "on_time_pct": "On-Time %"},
    )
    fig_ot.update_traces(textposition="outside")
    fig_ot.update_layout(showlegend=False, height=340, yaxis_range=[0, 100])
    st.plotly_chart(fig_ot, width="stretch")

hourly_filtered = apply_period_filter(hourly_df, period_focus, period_col="order_period")
fig_hourly = go.Figure()
fig_hourly.add_trace(
    go.Bar(
        x=hourly_filtered["order_hour_ist"],
        y=hourly_filtered["delivered_orders"],
        name="Delivered Orders",
        marker_color=[NIGHT_COLOR if p == "Night" else DAY_COLOR for p in hourly_filtered["order_period"]],
        hovertemplate="Hour %{x}:00 IST<br>Orders: %{y:,}<extra></extra>",
    )
)
fig_hourly.add_trace(
    go.Scatter(
        x=hourly_filtered["order_hour_ist"],
        y=hourly_filtered["rider_cost_per_order"],
        name="Rider Cost / Order (₹)",
        yaxis="y2",
        mode="lines+markers",
        line=dict(color=NEG_COLOR, width=2.5),
        hovertemplate="Hour %{x}:00 IST<br>Rider Cost: ₹%{y:.0f}<extra></extra>",
    )
)
fig_hourly.update_layout(
    title="Hourly Order Volume vs Rider Cost per Order (IST)",
    xaxis=dict(title="Hour of Day (IST)", dtick=1),
    yaxis=dict(title="Delivered Orders"),
    yaxis2=dict(title="Rider Cost per Order (₹)", overlaying="y", side="right", range=[0, 75]),
    height=360,
    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
)
st.plotly_chart(fig_hourly, width="stretch")

st.divider()

# ---------------------------------------------------------------------------
# 3. City-wise Net GMV
# ---------------------------------------------------------------------------
st.header("3. City-wise Net GMV (Since Launch)")

col_g1, col_g2 = st.columns([3, 2])
with col_g1:
    fig_gmv = px.bar(
        city_gmv_df,
        x="city",
        y="net_gmv_inr",
        color="city",
        text=city_gmv_df["net_gmv_inr"].map(lambda v: format_inr(v, compact=True)),
        title="Net GMV (Gross GMV Minus Refunds) Ranked by City",
        labels={"city": "City", "net_gmv_inr": "Net GMV (₹)"},
    )
    fig_gmv.update_traces(textposition="outside")
    fig_gmv.update_layout(showlegend=False, height=360, yaxis_range=[0, city_gmv_df["net_gmv_inr"].max() * 1.18])
    st.plotly_chart(fig_gmv, width="stretch")

with col_g2:
    gmv_display = city_gmv_df.copy()
    gmv_display["Gross GMV"] = gmv_display["gross_gmv_inr"].map(lambda v: format_inr(v, 2))
    gmv_display["Refunds"] = gmv_display["refunded_gmv_inr"].map(lambda v: format_inr(v, 2))
    gmv_display["Net GMV"] = gmv_display["net_gmv_inr"].map(lambda v: format_inr(v, 2))
    st.dataframe(
        gmv_display[["city_rank", "city", "delivered_orders", "Gross GMV", "Refunds", "Net GMV"]].rename(
            columns={"city_rank": "Rank", "city": "City", "delivered_orders": "Orders"}
        ),
        hide_index=True,
        width="stretch",
    )

st.divider()

# ---------------------------------------------------------------------------
# 4. Contribution Margin Analysis
# ---------------------------------------------------------------------------
st.header("4. Contribution Margin Analysis (Negative Margins Highlighted)")

col_m1, col_m2 = st.columns(2)
with col_m1:
    cm_colors = [NEG_COLOR if v < 0 else POS_COLOR for v in cm_period_df["contribution_margin_per_order_inr"]]
    fig_cm_period = go.Figure(
        go.Bar(
            x=cm_period_df["order_period"],
            y=cm_period_df["contribution_margin_per_order_inr"],
            marker_color=cm_colors,
            text=cm_period_df["contribution_margin_per_order_inr"].map(lambda v: format_inr(v, 2)),
            textposition="outside",
        )
    )
    fig_cm_period.add_hline(y=0, line_color="#111827", line_width=1.5)
    fig_cm_period.update_layout(
        title="Contribution Margin per Order: Night vs Day",
        yaxis_title="Contribution Margin / Order (₹)",
        yaxis_range=[
            min(cm_period_df["contribution_margin_per_order_inr"].min() * 1.4, -40),
            max(cm_period_df["contribution_margin_per_order_inr"].max() * 1.2, 20),
        ],
        height=370,
    )
    st.plotly_chart(fig_cm_period, width="stretch")

with col_m2:
    city_cm_colors = [NEG_COLOR if v < 0 else POS_COLOR for v in cm_city_df["contribution_margin_per_night_order_inr"]]
    fig_cm_city = go.Figure(
        go.Bar(
            x=cm_city_df["city"],
            y=cm_city_df["contribution_margin_per_night_order_inr"],
            marker_color=city_cm_colors,
            text=cm_city_df["contribution_margin_per_night_order_inr"].map(lambda v: format_inr(v, 2)),
            textposition="outside",
        )
    )
    fig_cm_city.add_hline(y=0, line_color="#111827", line_width=1.5)
    fig_cm_city.update_layout(
        title="Night Contribution Margin per Order by City (Worst to Best)",
        yaxis_title="Night Contribution Margin / Order (₹)",
        yaxis_range=[min(cm_city_df["contribution_margin_per_night_order_inr"].min() * 1.25, -10), 10],
        height=370,
    )
    st.plotly_chart(fig_cm_city, width="stretch")

# Per-night-order unit economics waterfall
n_orders = int(night_cm_row["delivered_orders"])
rev_po = float(night_cm_row["total_net_revenue_inr"]) / n_orders
rider_po = -float(night_cm_row["total_rider_cost_inr"]) / n_orders
pkg_po = -float(night_cm_row["total_packaging_cost_inr"]) / n_orders
store_po = -float(night_cm_row["total_night_store_cost_inr"]) / n_orders
net_po = float(night_cm_row["contribution_margin_per_order_inr"])

fig_waterfall = go.Figure(
    go.Waterfall(
        orientation="v",
        measure=["relative", "relative", "relative", "relative", "total"],
        x=["Net Revenue / Order", "Rider Cost", "Packaging Cost", "Night Store Fixed Cost", "Night Margin / Order"],
        y=[rev_po, rider_po, pkg_po, store_po, net_po],
        text=[format_inr(rev_po), format_inr(rider_po), format_inr(pkg_po), format_inr(store_po), format_inr(net_po)],
        textposition="outside",
        increasing={"marker": {"color": POS_COLOR}},
        decreasing={"marker": {"color": NEG_COLOR}},
        totals={"marker": {"color": NEG_COLOR if net_po < 0 else POS_COLOR}},
    )
)
fig_waterfall.add_hline(y=0, line_color="#6b7280", line_dash="dot")
fig_waterfall.update_layout(
    title="Night Order Unit Economics Breakdown (Per Delivered Night Order)",
    yaxis_title="INR (₹) per Night Order",
    yaxis_range=[min(net_po * 1.5, -45), rev_po * 1.25],
    height=370,
)
st.plotly_chart(fig_waterfall, width="stretch")

cm_city_display = cm_city_df.copy()
cm_city_display["Net Revenue"] = cm_city_display["total_net_revenue_inr"].map(lambda v: format_inr(v, 2))
cm_city_display["Rider + Pkg Cost"] = (
    cm_city_display["total_rider_cost_inr"] + cm_city_display["total_packaging_cost_inr"]
).map(lambda v: format_inr(v, 2))
cm_city_display["Night Store Cost"] = cm_city_display["total_night_store_cost_inr"].map(lambda v: format_inr(v, 2))
cm_city_display["Total Margin"] = cm_city_display["total_contribution_margin_inr"].map(lambda v: format_inr(v, 2))
cm_city_display["Margin / Order"] = cm_city_display["contribution_margin_per_night_order_inr"].map(lambda v: format_inr(v, 2))
st.dataframe(
    cm_city_display[
        ["worst_margin_rank", "city", "night_orders", "store_nights_billed", "Net Revenue", "Rider + Pkg Cost", "Night Store Cost", "Total Margin", "Margin / Order"]
    ].rename(columns={"worst_margin_rank": "Worst Rank", "city": "City", "night_orders": "Night Orders", "store_nights_billed": "Store-Nights"}),
    hide_index=True,
    width="stretch",
)

st.divider()

# ---------------------------------------------------------------------------
# 5. Customer Repeat Analysis & 6. Refund Analysis
# ---------------------------------------------------------------------------
col_r1, col_r2 = st.columns(2)

with col_r1:
    st.header("5. Customer Repeat Analysis")
    r_k1, r_k2, r_k3 = st.columns(3)
    with r_k1:
        render_kpi_card("Night Customers", f"{int(repeat_row['customers_with_1plus_night_order']):,}", "Placed 1+ night order")
    with r_k2:
        render_kpi_card("Repeat Customers", f"{int(repeat_row['repeat_night_customers']):,}", "Placed 2+ night orders")
    with r_k3:
        render_kpi_card("Night Repeat Rate", f"{repeat_row['night_repeat_rate_pct']:.2f}%", "Strong night stickiness", tone="positive")

    fig_repeat = px.bar(
        repeat_buckets_df,
        x="order_bucket",
        y="customer_count",
        text="customer_count",
        color_discrete_sequence=[NIGHT_COLOR],
        title="Distribution of Night Orders per Customer (Since Launch)",
        labels={"order_bucket": "Night Order Frequency", "customer_count": "Customers"},
    )
    fig_repeat.update_traces(texttemplate="%{text:,}", textposition="outside")
    fig_repeat.update_layout(height=340, yaxis_range=[0, repeat_buckets_df["customer_count"].max() * 1.18])
    st.plotly_chart(fig_repeat, width="stretch")

with col_r2:
    st.header("6. Refund Analysis (Parent-Order Attributed)")
    night_ref = refund_period_df[refund_period_df["is_night"] == True].iloc[0]
    day_ref = refund_period_df[refund_period_df["is_night"] == False].iloc[0]
    rf_k1, rf_k2, rf_k3 = st.columns(3)
    with rf_k1:
        render_kpi_card("Night Refund Rate", f"{night_ref['refund_rate_gmv_pct']:.2f}%", format_inr(float(night_ref["refunded_gmv_inr"]), 0), tone="negative")
    with rf_k2:
        render_kpi_card("Day Refund Rate", f"{day_ref['refund_rate_gmv_pct']:.2f}%", format_inr(float(day_ref["refunded_gmv_inr"]), 0))
    with rf_k3:
        ratio = float(night_ref["refund_rate_gmv_pct"]) / float(day_ref["refund_rate_gmv_pct"])
        render_kpi_card("Night vs Day Ratio", f"{ratio:.2f}×", "Higher night refund incidence")

    fig_refund = px.bar(
        refund_city_df,
        x="city",
        y="refund_rate_gmv_pct",
        color="order_period",
        barmode="group",
        text=refund_city_df["refund_rate_gmv_pct"].map(lambda v: f"{v:.2f}%"),
        color_discrete_map={"Night (00:00-04:00 IST)": REFUND_COLOR, "Day (04:00-24:00 IST)": DAY_COLOR},
        title="Refund Rate (% of Gross GMV) by City and Period",
        labels={"city": "City", "refund_rate_gmv_pct": "Refund Rate (%)", "order_period": ""},
    )
    fig_refund.update_traces(textposition="outside")
    fig_refund.update_layout(height=340, yaxis_range=[0, refund_city_df["refund_rate_gmv_pct"].max() * 1.25], legend=dict(orientation="h", y=1.08))
    st.plotly_chart(fig_refund, width="stretch")

st.divider()

# ---------------------------------------------------------------------------
# 7. Free Delivery Experiment Analysis
# ---------------------------------------------------------------------------
st.header("7. Free Delivery Experiment Analysis (All Assigned Users)")

col_e1, col_e2 = st.columns([2, 3])
with col_e1:
    fig_exp = px.bar(
        exp_overall_df,
        x="experiment_group",
        y="night_orders_per_assigned_user",
        color="experiment_group",
        text=exp_overall_df["night_orders_per_assigned_user"].map(lambda v: f"{v:.4f}"),
        color_discrete_map={"free_delivery": POS_COLOR, "control": "#64748b"},
        title=f"Night Orders per Assigned User (+{float(free_row['pct_lift_vs_control']):.2f}% Lift)",
        labels={"experiment_group": "Experiment Group", "night_orders_per_assigned_user": "Night Orders / Assigned User"},
    )
    fig_exp.update_traces(textposition="outside")
    fig_exp.update_layout(showlegend=False, height=340, yaxis_range=[0, exp_overall_df["night_orders_per_assigned_user"].max() * 1.22])
    st.plotly_chart(fig_exp, width="stretch")

with col_e2:
    fig_exp_city = px.bar(
        exp_city_df,
        x="city",
        y="night_orders_per_assigned_user",
        color="experiment_group",
        barmode="group",
        text=exp_city_df["night_orders_per_assigned_user"].map(lambda v: f"{v:.3f}"),
        color_discrete_map={"free_delivery": POS_COLOR, "control": "#64748b"},
        title="Experiment Performance by City (Includes 0-Order Assigned Users)",
        labels={"city": "City", "night_orders_per_assigned_user": "Night Orders / Assigned User", "experiment_group": "Group"},
    )
    fig_exp_city.update_traces(textposition="outside")
    fig_exp_city.update_layout(height=340, yaxis_range=[0, exp_city_df["night_orders_per_assigned_user"].max() * 1.22])
    st.plotly_chart(fig_exp_city, width="stretch")

st.dataframe(
    exp_overall_df.rename(
        columns={
            "experiment_group": "Group",
            "assigned_users": "Assigned Users",
            "users_with_night_orders": "Users with Night Orders",
            "total_night_orders": "Total Night Orders",
            "night_orders_per_assigned_user": "Orders / Assigned User",
            "night_ordering_user_pct": "Ordering Users %",
            "pct_lift_vs_control": "% Lift vs Control",
        }
    ),
    hide_index=True,
    width="stretch",
)

# ---------------------------------------------------------------------------
# Phase 2 Reference Audit Table
# ---------------------------------------------------------------------------
with st.expander("Phase 2 Official 12 Answers & DuckDB-vs-Pandas Verification Audit"):
    st.dataframe(audit_data["summary"], hide_index=True, width="stretch")
    st.dataframe(audit_data["verification"], hide_index=True, width="stretch")
