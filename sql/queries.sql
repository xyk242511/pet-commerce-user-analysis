-- SQLite 对照查询。先运行 analysis.py 生成订单清洗层，再运行 sql/run_queries.py。
-- paid_orders 统一筛选分析窗口内的有效已支付订单。金额以分存储，展示时换算为元。
CREATE TEMP VIEW paid_orders AS
SELECT orders_clean.*
FROM orders_clean, analysis_window
WHERE is_paid = 1 AND order_date BETWEEN start_date AND end_date;

-- 1. 核心指标
WITH totals AS (
    SELECT COUNT(*) AS orders, COALESCE(SUM(amount_cents), 0) / 100.0 AS gmv,
           COUNT(DISTINCT user_id) AS users
    FROM paid_orders
)
SELECT orders, gmv, gmv / NULLIF(orders, 0) AS aov,
       users, gmv / NULLIF(users, 0) AS arppu
FROM totals;

-- 2. 品类表现
SELECT category, COUNT(*) AS orders, SUM(amount_cents) / 100.0 AS gmv,
       SUM(amount_cents) / 100.0 / COUNT(*) AS aov,
       SUM(amount_cents) * 1.0 / (SELECT SUM(amount_cents) FROM paid_orders) AS share
FROM paid_orders
GROUP BY category
ORDER BY gmv DESC, category;

-- 3. 月度 GMV（完整分析窗口，无交易月份补零）
WITH RECURSIVE months(month) AS (
    SELECT date(start_date, 'start of month') FROM analysis_window
    UNION ALL
    SELECT date(month, '+1 month')
    FROM months, analysis_window
    WHERE month < date(end_date, 'start of month')
), monthly AS (
    SELECT substr(order_date, 1, 7) AS month, SUM(amount_cents) AS cents
    FROM paid_orders
    GROUP BY 1
)
SELECT substr(months.month, 1, 7) AS month, COALESCE(monthly.cents, 0) / 100.0 AS gmv
FROM months
LEFT JOIN monthly ON monthly.month = substr(months.month, 1, 7)
ORDER BY months.month;

-- 4. RFM（R 越小越近，F、M 越大越高；等于中位数归 1）
WITH user_rfm AS (
    SELECT user_id,
           CAST(julianday((SELECT end_date FROM analysis_window)) - julianday(MAX(order_date)) AS INTEGER) AS recency,
           COUNT(*) AS frequency, SUM(amount_cents) AS monetary_cents
    FROM paid_orders
    GROUP BY user_id
), ranks AS (
    SELECT *, COUNT(*) OVER () AS n,
           ROW_NUMBER() OVER (ORDER BY recency, user_id) AS rank_r,
           ROW_NUMBER() OVER (ORDER BY frequency, user_id) AS rank_f,
           ROW_NUMBER() OVER (ORDER BY monetary_cents, user_id) AS rank_m
    FROM user_rfm
), medians AS (
    SELECT AVG(CASE WHEN rank_r BETWEEN (n + 1) / 2 AND (n + 2) / 2 THEN recency END) AS median_r,
           AVG(CASE WHEN rank_f BETWEEN (n + 1) / 2 AND (n + 2) / 2 THEN frequency END) AS median_f,
           AVG(CASE WHEN rank_m BETWEEN (n + 1) / 2 AND (n + 2) / 2 THEN monetary_cents END) AS median_m
    FROM ranks
)
SELECT user_id, recency, frequency, monetary_cents,
       CAST(recency <= median_r AS TEXT) ||
       CAST(frequency >= median_f AS TEXT) ||
       CAST(monetary_cents >= median_m AS TEXT) AS score
FROM user_rfm, medians
ORDER BY user_id;

-- 5. 期内复购
WITH order_counts AS (
    SELECT user_id, COUNT(*) AS orders FROM paid_orders GROUP BY user_id
)
SELECT COUNT(CASE WHEN orders >= 2 THEN 1 END) AS repeat_users,
       COUNT(*) AS users,
       COUNT(CASE WHEN orders >= 2 THEN 1 END) * 1.0 / NULLIF(COUNT(*), 0) AS repeat_rate
FROM order_counts;

-- 6. 首购后购买留存（长表仅包含已观察月份）
WITH RECURSIVE user_months AS (
    SELECT DISTINCT user_id, date(order_date, 'start of month') AS month FROM paid_orders
), cohort_users AS (
    SELECT user_id, MIN(month) AS cohort FROM user_months GROUP BY user_id
), sizes AS (
    SELECT cohort, COUNT(*) AS size FROM cohort_users GROUP BY cohort
), observed(cohort, month, offset, size) AS (
    SELECT cohort, cohort, 0, size FROM sizes
    UNION ALL
    SELECT cohort, date(month, '+1 month'), offset + 1, size
    FROM observed, analysis_window
    WHERE month < date(end_date, 'start of month')
), activity AS (
    SELECT cohort_users.cohort, user_months.month, COUNT(*) AS paying_users
    FROM cohort_users
    JOIN user_months USING (user_id)
    GROUP BY 1, 2
)
SELECT substr(observed.cohort, 1, 7) AS cohort,
       observed.offset, observed.size, COALESCE(activity.paying_users, 0) AS paying_users,
       COALESCE(activity.paying_users, 0) * 1.0 / observed.size AS retention
FROM observed
LEFT JOIN activity ON activity.cohort = observed.cohort AND activity.month = observed.month
ORDER BY observed.cohort, observed.offset;
