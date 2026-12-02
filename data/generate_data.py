"""生成模拟电商订单数据，供分析练习使用。

运行方式（在项目根目录执行）：
    python data/generate_data.py

会在 data/ 目录下生成：
    orders.csv   订单明细表（故意含脏数据，用来练习清洗）
    funnel.csv   转化漏斗数据
"""
import os

import numpy as np
import pandas as pd

# 数据规模
N_USERS = 500      # 用户数

# 品类及对应整单金额区间（人民币），数量单独模拟。
CATEGORIES = {
    "宠物食品": (20, 200),
    "宠物用品": (30, 300),
    "宠物玩具": (10, 100),
    "宠物保健": (50, 500),
}


def main():
    np.random.seed(42)  # 在入口重置随机种子，便于重复运行
    # 1. 生成用户注册日期（分布在最近 180 天内）
    today = pd.Timestamp("2025-06-30")
    register_days_ago = np.random.randint(1, 180, size=N_USERS)
    register_dates = today - pd.to_timedelta(register_days_ago, unit="D")

    # 2. 为每个用户随机分配下单次数（多数人少买、少数人多买，模拟真实分布）
    order_counts = np.random.exponential(scale=4.0, size=N_USERS).astype(int)
    order_counts = np.clip(order_counts, 0, 30)  # 限制每人最多 30 单

    # 3. 按用户逐条生成订单
    rows = []
    for i in range(N_USERS):
        user_id = f"u{i:04d}"
        reg_date = register_dates[i]
        for _ in range(order_counts[i]):
            category = np.random.choice(list(CATEGORIES.keys()))
            low, high = CATEGORIES[category]
            amount = np.round(np.random.uniform(low, high), 2)
            quantity = np.random.randint(1, 4)
            # 下单日期不早于注册日
            days_after = np.random.randint(0, (today - reg_date).days + 1)
            order_date = reg_date + pd.Timedelta(days=days_after)
            rows.append({
                "order_id": None,  # 稍后统一编号
                "user_id": user_id,
                "order_date": order_date.strftime("%Y-%m-%d"),
                "category": category,
                "amount": amount,
                "quantity": quantity,
                "is_paid": 1,
                "user_register_date": reg_date.strftime("%Y-%m-%d"),
            })

    df = pd.DataFrame(rows)
    df["order_id"] = [f"o{i:05d}" for i in range(1, len(df) + 1)]

    # 4. 人为制造"脏数据"，用来练习数据清洗
    rng = np.random.default_rng(7)
    # 4.1 复制 5 行，制造重复数据
    dup_idx = rng.choice(len(df), size=5, replace=False)
    df = pd.concat([df, df.iloc[dup_idx]], ignore_index=True)

    # 4.2 随机让 15 个 amount 变成空值（NaN）
    nan_idx = rng.choice(len(df), size=15, replace=False)
    df.loc[nan_idx, "amount"] = np.nan

    # 4.3 造 3 个极端异常值
    df.loc[rng.choice(len(df), size=3, replace=False), "amount"] = 999999.0

    # 4.4 造 2 个负数数量
    df.loc[rng.choice(len(df), size=2, replace=False), "quantity"] = -1

    # 5. 打乱顺序后保存
    df = df.sample(frac=1.0, random_state=1).reset_index(drop=True)

    data_dir = os.path.dirname(os.path.abspath(__file__))
    orders_path = os.path.join(data_dir, "orders.csv")
    df.to_csv(orders_path, index=False)
    print(f"已生成 {len(df)} 条订单 -> {orders_path}")

    # 6. 生成漏斗数据（访问 -> 加入购物车 -> 创建订单 -> 支付成功）
    funnel = pd.DataFrame({
        "step": ["访问", "加入购物车", "创建订单", "支付成功"],
        "users": [100000, 45000, 18000, 12000],
    })
    funnel_path = os.path.join(data_dir, "funnel.csv")
    funnel.to_csv(funnel_path, index=False)
    print(f"已生成漏斗数据 -> {funnel_path}")


if __name__ == "__main__":
    main()
