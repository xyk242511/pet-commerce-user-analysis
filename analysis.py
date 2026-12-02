"""清洗模拟订单，计算指标并生成分析报告。"""
from pathlib import Path

import pandas as pd

from reporting import make_charts, write_report


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output"
WINDOW_START = pd.Timestamp("2025-01-01")
ANALYSIS_DATE = pd.Timestamp("2025-06-30")
MAX_AMOUNT = 100_000  # 模拟数据的单笔校验阈值，单位为元
ORDER_FIELDS = [
    "order_id", "user_id", "order_date", "category",
    "amount", "quantity", "is_paid", "user_register_date",
]
STEPS = ["访问", "加入购物车", "创建订单", "支付成功"]
SEGMENTS = {
    "111": "近期·高频·高消费",
    "110": "近期·高频·低消费",
    "101": "近期·低频·高消费",
    "100": "近期·低频·低消费",
    "011": "沉寂·高频·高消费",
    "010": "沉寂·高频·低消费",
    "001": "沉寂·低频·高消费",
    "000": "沉寂·低频·低消费",
}


def load_data():
    orders = pd.read_csv(
        DATA_DIR / "orders.csv", dtype={col: "string" for col in ORDER_FIELDS}, keep_default_na=False
    )
    return orders, pd.read_csv(DATA_DIR / "funnel.csv")


def clean_orders(df):
    """输出唯一有效订单，并记录各步骤首次命中的剔除原因。"""
    missing = set(ORDER_FIELDS).difference(df.columns)
    if missing:
        raise ValueError(f"订单表缺少字段：{', '.join(sorted(missing))}")
    df = df[ORDER_FIELDS].copy()
    raw_count = len(df)
    audit = {}

    def discard(reason, invalid):
        nonlocal df
        rejected = invalid.fillna(True)
        audit[reason] = int(rejected.sum())
        df = df.loc[~rejected].copy()

    discard("完全重复", df.duplicated())
    for col in ["order_id", "user_id", "category"]:
        df[col] = df[col].astype("string").str.strip().replace("", pd.NA)
    discard("订单号、用户号或品类缺失", df[["order_id", "user_id", "category"]].isna().any(axis=1))

    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    discard("金额缺失或不可解析", df["amount"].isna())
    discard("金额不在有效范围", ~df["amount"].between(0, MAX_AMOUNT) | df["amount"].eq(0))
    cents = (df["amount"] * 100).round()
    discard("金额超过两位小数", (df["amount"] * 100 - cents).abs().gt(1e-6))
    df["amount_cents"] = cents.loc[df.index].astype("int64")

    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce")
    discard("数量不是正整数", ~(df["quantity"].gt(0) & df["quantity"].mod(1).eq(0)))
    df["is_paid"] = pd.to_numeric(df["is_paid"], errors="coerce")
    discard("支付状态无效", ~df["is_paid"].isin([0, 1]))

    for col in ["order_date", "user_register_date"]:
        df[col] = pd.to_datetime(df[col], format="%Y-%m-%d", errors="coerce")
    discard("订单或注册日期无效", df[["order_date", "user_register_date"]].isna().any(axis=1))
    discard("下单早于注册", df["order_date"].lt(df["user_register_date"]))
    discard("有效记录的订单号冲突", df["order_id"].duplicated(keep=False))
    discard("订单在分析期外", ~df["order_date"].between(WINDOW_START, ANALYSIS_DATE))

    df["is_paid"] = df["is_paid"].astype("int64")
    df.attrs["quality"] = {"raw": raw_count, "clean": len(df), "rejected": audit}
    return df


def overall_metrics(paid):
    orders = len(paid)
    users = paid["user_id"].nunique()
    gmv = int(paid["amount_cents"].sum()) / 100
    repeat_users = int(paid.groupby("user_id").size().ge(2).sum())
    return {
        "orders": orders,
        "gmv": gmv,
        "aov": gmv / orders if orders else None,
        "users": users,
        "arppu": gmv / users if users else None,
        "repeat_users": repeat_users,
        "repeat_rate": repeat_users / users if users else None,
    }


def category_analysis(paid):
    categories = paid.groupby("category").agg(
        orders=("order_id", "size"), cents=("amount_cents", "sum")
    )
    categories["gmv"] = categories["cents"] / 100
    categories["aov"] = categories["gmv"] / categories["orders"]
    categories["share"] = categories["cents"] / categories["cents"].sum()
    return categories.sort_values("cents", ascending=False, kind="stable")


def monthly_gmv(paid):
    months = pd.period_range(WINDOW_START, ANALYSIS_DATE, freq="M")
    cents = paid.groupby(paid["order_date"].dt.to_period("M"))["amount_cents"].sum()
    return cents.reindex(months, fill_value=0) / 100


def rfm_analysis(paid):
    rfm = paid.groupby("user_id").agg(
        last_order=("order_date", "max"),
        frequency=("order_id", "size"),
        monetary_cents=("amount_cents", "sum"),
    )
    rfm["recency"] = (ANALYSIS_DATE - rfm["last_order"]).dt.days
    rfm["R"] = rfm["recency"].le(rfm["recency"].median()).astype(int)
    rfm["F"] = rfm["frequency"].ge(rfm["frequency"].median()).astype(int)
    rfm["M"] = rfm["monetary_cents"].ge(rfm["monetary_cents"].median()).astype(int)
    rfm["score"] = rfm["R"].astype(str) + rfm["F"].astype(str) + rfm["M"].astype(str)
    rfm["segment"] = rfm["score"].map(SEGMENTS)
    return rfm


def segment_summary(rfm):
    summary = rfm.groupby("score").agg(
        users=("segment", "size"), cents=("monetary_cents", "sum")
    ).reindex(SEGMENTS.keys(), fill_value=0)
    summary.insert(0, "segment", list(SEGMENTS.values()))
    summary["user_share"] = summary["users"] / summary["users"].sum()
    summary["gmv_share"] = summary["cents"] / summary["cents"].sum()
    return summary


def funnel_analysis(funnel):
    if {"step", "users"}.difference(funnel.columns):
        raise ValueError("漏斗表需要 step 和 users 字段。")
    if len(funnel) != len(STEPS) or set(funnel["step"]) != set(STEPS):
        raise ValueError("漏斗需要四个规定阶段，每个阶段一行。")

    users = pd.to_numeric(funnel.set_index("step").loc[STEPS, "users"], errors="coerce")
    if not (users.ge(0) & users.mod(1).eq(0)).all() or not users.is_monotonic_decreasing:
        raise ValueError("漏斗人数须为非负整数，且不得随步骤上升。")
    users = users.astype("int64")
    previous = users.shift()
    result = users.to_frame()
    result["overall"] = users.div(users.iloc[0] or float("nan"))
    result["step_rate"] = users.div(previous.where(previous.gt(0)))
    return result


def retention_analysis(paid):
    """按期内首次观测到的购买月分组；未来月份留空，已观测的零回购记 0。"""
    users = paid[["user_id", "order_date"]].copy()
    users["month"] = users.pop("order_date").dt.to_period("M")
    users["cohort"] = users.groupby("user_id")["month"].transform("min")
    sizes = users.groupby("cohort")["user_id"].nunique()
    cutoff_month = ANALYSIS_DATE.to_period("M")
    offsets = range(cutoff_month.ordinal - WINDOW_START.to_period("M").ordinal + 1)
    if sizes.empty:
        return pd.DataFrame(index=sizes.index, columns=offsets, dtype=float), sizes
    users["offset"] = users["month"].astype("int64") - users["cohort"].astype("int64")
    counts = users.groupby(["cohort", "offset"])["user_id"].nunique().unstack(fill_value=0)
    rates = counts.reindex(columns=offsets, fill_value=0).divide(sizes, axis=0)
    observed = [[cohort + offset <= cutoff_month for offset in offsets] for cohort in rates.index]
    return rates.where(observed), sizes


def main():
    orders, funnel_data = load_data()
    clean = clean_orders(orders)
    paid = clean.loc[clean["is_paid"].eq(1)]
    metrics = overall_metrics(paid)
    categories = category_analysis(paid)
    monthly = monthly_gmv(paid)
    rfm = rfm_analysis(paid)
    segments = segment_summary(rfm)
    funnel = funnel_analysis(funnel_data)
    retention, cohort_sizes = retention_analysis(paid)
    quality = clean.attrs["quality"]

    OUTPUT_DIR.mkdir(exist_ok=True)
    sql_columns = ["order_id", "user_id", "order_date", "category", "amount_cents", "is_paid"]
    clean[sql_columns].to_csv(OUTPUT_DIR / "orders_clean.csv", index=False, date_format="%Y-%m-%d")
    make_charts(OUTPUT_DIR, monthly, categories, segments, funnel, retention, cohort_sizes)
    write_report(
        OUTPUT_DIR, WINDOW_START, ANALYSIS_DATE, quality, metrics,
        monthly, categories, rfm, segments, funnel, retention, cohort_sizes,
    )
    print(f"原始 {quality['raw']:,} 行，有效 {quality['clean']:,} 行，已支付 {metrics['orders']:,} 单。")
    print(f"已生成 {OUTPUT_DIR / 'report.html'}")


if __name__ == "__main__":
    main()
