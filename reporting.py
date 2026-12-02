"""为电商分析生成图表、HTML 报告和 Markdown 报告。"""
import base64
from html import escape
from pathlib import Path
from string import Template

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ticker import FuncFormatter, MaxNLocator, PercentFormatter
import numpy as np
import pandas as pd


INK = "#172e37"
MUTED = "#526773"
TEAL = "#087f75"
PALE = "#abd4ca"
GRID = "#dce7e4"
HIGHLIGHT = "#bc6239"

CHARTS = {
    "gmv_trend.png": "月度已支付 GMV 折线图",
    "category_sales.png": "各品类已支付 GMV 横向柱状图",
    "rfm_segments.png": "八个 RFM 分组人数柱状图",
    "funnel.png": "独立模拟漏斗各阶段人数与转化率",
    "retention.png": "各首购月份的后续购买率热力图",
}


def percent(value):
    return "—" if pd.isna(value) else f"{value:.1%}"


def yuan(value):
    return "—" if pd.isna(value) else f"¥{value:,.2f}"


def make_charts(out, monthly, categories, segments, funnel, retention, cohort_sizes):
    fonts = {font.name for font in font_manager.fontManager.ttflist}
    font_preference = ["Microsoft YaHei", "Noto Sans CJK SC", "PingFang SC", "SimHei", "Arial Unicode MS"]
    plt.rcParams.update({
        "font.sans-serif": [name for name in font_preference if name in fonts] + ["DejaVu Sans"],
        "axes.unicode_minus": False, "font.size": 10, "text.color": INK,
        "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
    })

    def chart(title, size=(8, 3.6), grid="x"):
        fig, ax = plt.subplots(figsize=size, layout="constrained")
        ax.set_title(title, loc="left", fontsize=13, fontweight="bold", pad=15)
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=7)
        ax.set_axisbelow(True)
        if grid:
            ax.grid(axis=grid, color=GRID, linewidth=0.8)
        return fig, ax

    def save(fig, file):
        fig.savefig(out / file, dpi=144, pad_inches=0.12, bbox_inches="tight", facecolor="white")
        plt.close(fig)

    def empty(ax, caption="分析期内无有效支付订单"):
        ax.set_xticks([])
        ax.set_yticks([])
        ax.text(0.5, 0.5, caption, transform=ax.transAxes, ha="center", color=MUTED)

    wan = FuncFormatter(lambda value, _: f"{value / 10000:g} 万")
    fig, ax = chart("每月已支付 GMV", grid="y")
    x = np.arange(len(monthly))
    ax.fill_between(x, monthly.to_numpy(), color=PALE, alpha=0.35)
    ax.plot(x, monthly.to_numpy(), color=TEAL, linewidth=2.4, marker="o", markersize=5)
    ax.set_xticks(x, [p.strftime("%m月") for p in monthly.index])
    ax.set_ylabel("人民币")
    ax.yaxis.set_major_formatter(wan)
    ax.set_ylim(0, max(1, monthly.max() * 1.23))
    if monthly.max() > 0:
        peak = int(monthly.to_numpy().argmax())
        ax.annotate(f"{monthly.iloc[peak] / 10_000:.2f} 万元",
                    (peak, monthly.iloc[peak]), xytext=(-1, 12), textcoords="offset points",
                    ha="center", color=TEAL, fontweight="bold")
    save(fig, "gmv_trend.png")

    fig, ax = chart("品类已支付 GMV")
    if categories.empty:
        empty(ax)
    else:
        bars = ax.barh(categories.index.to_list(), categories["gmv"],
                       color=[TEAL] + [PALE] * (len(categories) - 1), height=0.58)
        ax.bar_label(bars, labels=[f"{v / 10_000:.2f} 万" for v in categories["gmv"]], padding=7)
        ax.invert_yaxis()
        ax.set_xlim(0, categories["gmv"].max() * 1.25)
        ax.xaxis.set_major_formatter(wan)
    save(fig, "category_sales.png")

    fig, ax = chart("RFM 分组人数", size=(8, 4.4))
    if segments["users"].sum() == 0:
        empty(ax)
    else:
        ordered = segments.sort_values("users", ascending=False, kind="stable")
        colors = [{"111": TEAL, "011": HIGHLIGHT}.get(code, PALE) for code in ordered.index]
        bars = ax.barh(ordered["segment"].to_list(), ordered["users"], color=colors, height=0.61)
        ax.bar_label(bars, labels=[f"{n:,} 人" for n in ordered["users"]], padding=7)
        ax.invert_yaxis()
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        ax.set_xlim(0, ordered["users"].max() * 1.23)
    save(fig, "rfm_segments.png")

    fig, ax = chart("各阶段用户数", size=(8, 3.4))
    bars = ax.barh(funnel.index.to_list(), funnel["users"], color=[PALE, PALE, PALE, TEAL], height=0.56)
    ax.bar_label(bars, labels=[f"{n:,} 人 · {percent(rate)}" for n, rate in
                              zip(funnel["users"], funnel["overall"])], padding=7)
    ax.invert_yaxis()
    ax.set_xlim(0, max(1, funnel["users"].max() * 1.36))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 10000:g} 万"))
    save(fig, "funnel.png")

    fig, ax = chart("按期内首次购买月分组", size=(8, 4.2), grid=None)
    if retention.empty:
        empty(ax)
    else:
        matrix = retention.to_numpy(dtype=float)
        cmap = matplotlib.colormaps["BuGn"].with_extremes(bad="#ebeeef")
        scale = ax.imshow(matrix, cmap=cmap, vmin=0, vmax=1, aspect="auto")
        ax.set_xticks(range(len(retention.columns)), [f"M{n}" for n in retention.columns])
        ax.set_yticks(range(len(retention)), [f"{month} · {cohort_sizes.loc[month]:,} 人"
                                             for month in retention.index])
        for (i, j), value in np.ndenumerate(matrix):
            ax.text(j, i, percent(value), ha="center", va="center",
                    color="white" if value >= 0.67 else INK, fontsize=9)
        legend = fig.colorbar(scale, ax=ax, fraction=0.04, pad=0.03, format=PercentFormatter(1))
        legend.outline.set_visible(False)
        legend.ax.tick_params(length=0)
    save(fig, "retention.png")


def write_report(out, start, end, quality, metrics, monthly, categories,
                 rfm, segments, funnel, retention, cohort_sizes):
    """用同一套图表、数据和说明生成两种报告格式。"""
    period = f"{start:%Y.%m.%d} — {end:%Y.%m.%d}"
    kpis = [
        ("已支付 GMV", yuan(metrics["gmv"])),
        ("已支付订单", f"{metrics['orders']:,} 单"),
        ("付费用户", f"{metrics['users']:,} 人"),
        ("平均订单金额", yuan(metrics["aov"])),
        ("付费用户人均消费", yuan(metrics["arppu"])),
        ("期内复购率", percent(metrics["repeat_rate"])),
    ]
    order_note = (
        f"以有效已支付订单为准。平均订单金额（AOV）按订单计算，付费用户人均消费（ARPPU）"
        f"按去重付费用户计算。期内复购率的分子是至少支付两单的用户，共 {metrics['repeat_users']:,} 人。"
    )

    sales_note = "分析期内没有有效已支付订单。"
    if not categories.empty:
        leader = categories.iloc[0]
        peak = monthly.idxmax()
        sales_note = (
            f"{peak.month} 月已支付 GMV 最高，为 {yuan(monthly.max())}。"
            f"{categories.index[0]}贡献 {percent(leader['share'])} 的 GMV，居各品类首位。"
            "模拟数据的品类价格区间会影响销售额排名。订单日期在注册日与截止日之间抽取，这一规则也会影响月度曲线。"
        )

    rfm_note = "分析期内没有可分层的付费用户。"
    if not rfm.empty:
        rfm_note = (
            f"近期、高频、高消费组有 {segments.loc['111', 'users']:,} 人，贡献 "
            f"{percent(segments.loc['111', 'gmv_share'])} 的已支付 GMV。"
            f"沉寂、高频、高消费组有 {segments.loc['011', 'users']:,} 人，可作为唤回实验的候选。"
            f"本样本中位数为 {rfm['recency'].median():g} 天、{rfm['frequency'].median():g} 单、"
            f"{yuan(rfm['monetary_cents'].median() / 100)}。达到阈值计 1，R 取较近方向，"
            "F 和 M 取较高方向。等于中位数归入 1，人数因此可以不均分。"
        )

    retention_note = (
        "以分析期内首次观测到的已支付订单确定首购月。M0 为该批用户的基准，M1 为首购后第一个自然月。"
        "0.0% 表示该月已观察且无人复购，— 表示该月超出观察窗口。"
    )
    if 1 in retention.columns and retention[1].notna().any():
        mature_sizes = cohort_sizes.loc[retention[1].notna()]
        weighted = (retention.loc[mature_sizes.index, 1] * mature_sizes).sum() / mature_sizes.sum()
        retention_note = (
            f"有完整次月观察期的 {mature_sizes.sum():,} 位首购用户中，加权次月购买率为 "
            f"{percent(weighted)}。" + retention_note
        )

    funnel_note = (
        f"在独立的模拟漏斗中，访问至支付的整体转化为 {percent(funnel['overall'].iloc[-1])}。"
        "各阶段人数预先设定，适合演示转化计算，与订单样本不做人数对账。"
    )
    valid_rates = funnel["step_rate"].dropna()
    if not valid_rates.empty:
        lowest = valid_rates.idxmin()
        previous = funnel.index[funnel.index.get_loc(lowest) - 1]
        funnel_note += f"相邻阶段中，{previous}到{lowest}的转化率最低，为 {percent(valid_rates.min())}。"

    rejected = quality["raw"] - quality["clean"]
    quality_note = (
        f"原始 {quality['raw']:,} 行，剔除 {rejected:,} 行，有效订单 {quality['clean']:,} 行。"
        "剔除项按清洗顺序只计一次。单笔 10 万元上限是本项目的模拟校验规则。"
        "模拟金额字段已表示整单金额，数量用于有效性检查。"
    )
    scope_note = (
        "数据为模拟样本。GMV 采用已支付订单金额合计，样本未提供退款、折扣明细和全量注册用户表。"
        "RFM 只覆盖期内付费用户，分层和留存用于演示分析方法。"
    )

    sections = [
        ("sales", "成交与品类", sales_note, ["gmv_trend.png", "category_sales.png"],
         ["品类", "已支付订单", "GMV", "GMV 占比", "平均订单金额"],
         [[category, f"{int(row.orders):,}", yuan(row.gmv), percent(row.share), yuan(row.aov)]
          for category, row in categories.iterrows()]),
        ("rfm", "客户价值分层", rfm_note, ["rfm_segments.png"],
         ["分组", "RFM", "用户数", "用户占比", "GMV 占比"],
         [[row.segment, code, f"{int(row.users):,}", percent(row.user_share), percent(row.gmv_share)]
          for code, row in segments.iterrows()]),
        ("retention", "首购后购买留存", retention_note, ["retention.png"],
         ["期内首购月", "首购人数"] + [f"M{n}" for n in retention.columns],
         [[str(month), f"{cohort_sizes.loc[month]:,}"] + [percent(rate) for rate in row]
          for month, row in retention.iterrows()]),
        ("funnel", "独立模拟漏斗", funnel_note, ["funnel.png"],
         ["阶段", "用户数", "较访问", "较上一步"],
         [[step, f"{int(row.users):,}", percent(row.overall), percent(row.step_rate)]
          for step, row in funnel.iterrows()]),
        ("quality", "数据质量与口径", quality_note, [],
         ["剔除原因", "行数"],
         [[key, f"{value:,}"] for key, value in quality["rejected"].items() if value]),
    ]

    def markdown_table(headers, rows):
        def line(values):
            return "| " + " | ".join(value.replace("|", r"\|") for value in values) + " |"
        return "\n".join([line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)])

    def html_table(headers, rows):
        headings = "".join(f'<th scope="col">{escape(h)}</th>' for h in headers)
        body = "".join(
            f'<tr><th scope="row">{escape(row[0])}</th>'
            + "".join(f"<td>{escape(v)}</td>" for v in row[1:]) + "</tr>"
            for row in rows
        )
        return f'<div class="table-wrap"><table><thead><tr>{headings}</tr></thead><tbody>{body}</tbody></table></div>'

    md = ["# 宠物电商用户价值分析", f"{period} ｜ 模拟数据", "## 核心指标",
          markdown_table(["指标", "数值"], kpis), order_note]
    cards = "".join(
        f'<div><dt>{escape(name)}</dt><dd>{escape(value)}</dd></div>' for name, value in kpis
    )
    nav = "".join(f'<a href="#{sid}">{escape(title)}</a>' for sid, title, *_ in sections)
    blocks = []
    for sid, title, note, files, headers, rows in sections:
        md.extend([f"## {title}", note])
        md.extend(f"![{CHARTS[file]}]({file})" for file in files)
        if rows:
            md.append(markdown_table(headers, rows))
        images = []
        for file in files:
            encoded = base64.b64encode((out / file).read_bytes()).decode("ascii")
            images.append(f'<figure><img src="data:image/png;base64,{encoded}" alt="{CHARTS[file]}"></figure>')
        gallery = f'<div class="charts charts-{len(images)}">{"".join(images)}</div>' if images else ""
        table = html_table(headers, rows) if rows else ""
        blocks.append(
            f'<section id="{sid}"><h2>{escape(title)}</h2><p>{escape(note)}</p>{gallery}{table}</section>'
        )
    md.append(scope_note)
    (out / "report.md").write_text("\n\n".join(md) + "\n", encoding="utf-8")
    template = Template(Path(__file__).with_name("report_template.html").read_text(encoding="utf-8"))
    (out / "report.html").write_text(template.substitute(
        period=escape(period), cards=cards, order_note=escape(order_note),
        nav=nav, sections="".join(blocks), scope_note=escape(scope_note)
    ), encoding="utf-8")
