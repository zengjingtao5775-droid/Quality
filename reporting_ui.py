"""Smart Quality reporting in the existing bilingual Streamlit workspace."""

from datetime import datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import reporting_analysis as analysis
import reporting_list as listing
import reporting_metrics as m
from reporting_sources import SOURCES, build_evidence, inputs

REPORTING_UI_VERSION = "risk-list-v1"
BLUE, GREEN, RED = "#2855c5", "#087c70", "#c44435"
COLORS = [BLUE, "#128478", "#e09b37", "#8366bf"]
FILTERS = ("dpp", "community", "cc", "model", "supplier", "nature", "family", "process", "source", "role")
PAGES = {
    "overview": ("质量总览", "Overview"),
    "supplier": ("供应商风险", "Supplier risk"),
    "product": ("产品风险", "Product risk"),
    "evidence": ("证据与行动", "Evidence & actions"),
    "rules": ("规则设置", "Rule settings"),
}
CATEGORIES = {
    "factory": ["PQC", "End QC", "Rework"],
    "aql": ["AQL"],
    "customer": ["Component", "Customer"],
    "machine": ["Machine", "Lab"],
    "confidence": SOURCES,
    "period": SOURCES,
}


@st.cache_data(show_spinner=False, max_entries=1, ttl=86400)
def load(root, signature, today, _events):
    return m.prepare(build_evidence(root, _events), today)


def fmt(value, suffix="%", digits=2):
    return "—" if pd.isna(value) else f"{value:,.{digits}f}{suffix}"


def table(data, **kwargs):
    return st.dataframe(data, width="stretch", hide_index=True, **kwargs)


def chart(fig, height=300, **kwargs):
    fig.update_layout(
        height=height,
        margin={"t": 28, "b": 24, "l": 8, "r": 16},
        paper_bgcolor="white",
        plot_bgcolor="white",
        font={"color": "#374966", "size": 12},
        legend={"orientation": "h", "y": -0.2},
        hovermode="closest",
    )
    fig.update_yaxes(gridcolor="#edf1f8", automargin=True)
    st.plotly_chart(fig, use_container_width=True, config={"displaylogo": False}, **kwargs)


def go_to(page, kind=None, entity=None):
    st.query_params["report"] = page
    if kind:
        st.session_state.pop("rp_section", None)
        st.session_state.rp_kind = kind
        st.session_state.rp_entity = entity


def header(text, detail="", badge=""):
    st.html(
        f'<div class="rp-h"><strong>{escape(text)}</strong><small>{escape(detail)}'
        + (f"<em>{escape(badge)}</em>" if badge else "")
        + "</small></div>"
    )


def filters(f, t, page, tools=None):
    labels = [
        "Vendor DPP",
        "Community",
        t("款号 CC", "Conception code"),
        t("型号 / 料号", "Model / item"),
        t("供应商", "Supplier"),
        t("产品性质", "Item nature"),
        t("产品系列", "Product family"),
        t("工序", "Process"),
        t("数据来源", "Source type"),
        t("来源角色", "Source role"),
    ]

    def reset():
        for field in FILTERS:
            st.session_state.pop("rp_filter_" + field, None)
        st.session_state.pop("rp_entity", None)

    def choose(field, view):
        key = "rp_filter_" + field
        options = sorted(set(view[field]) - {""})
        st.session_state[key] = [v for v in st.session_state.get(key, []) if v in options]
        return st.multiselect(
            labels[FILTERS.index(field)],
            options,
            key=key,
            disabled=not options,
            placeholder=t("全部", "All") if options else "—",
        )

    selected = {}
    current = [str(v) for k in FILTERS for v in st.session_state.get("rp_filter_" + k, [])]

    def render_fields(fields, view):
        for col, field in zip(st.columns(len(fields), gap="small"), fields):
            with col:
                selected[field] = choose(field, view)
                if selected[field]:
                    view = view[view[field].isin(selected[field])]
        return view

    if tools:
        with tools[3]:
            view = f
            for i in (0, 2, 4):
                view = render_fields(FILTERS[i : i + 2], view)
            st.button(
                t("清除筛选", "Clear filters"), on_click=reset, key="rp_clear_inline", use_container_width=True
            )
    elif page == "overview":
        with st.container(key="rp_filters"):
            view = render_fields(FILTERS[:6], f)
    else:
        with st.container(key="rp_folded_filters"):
            label = t("筛选", "Filters") + ("　·　" + " / ".join(current) if current else "")
            with st.expander(label):
                view = render_fields(FILTERS[:6], f)
    with st.sidebar:
        with st.expander(
            t("更多筛选", "More filters"),
            expanded=any(st.session_state.get("rp_filter_" + k) for k in FILTERS[6:]),
        ):
            for field in FILTERS[6:]:
                selected[field] = choose(field, view)
                if selected[field]:
                    view = view[view[field].isin(selected[field])]
        st.button(
            t("重置筛选", "Reset filters"),
            icon=":material/filter_alt_off:",
            on_click=reset,
            use_container_width=True,
        )
    return selected, view


def card(page, title, value, text, sub, help_text, color=""):
    with st.container(key="rpc_" + page):
        st.html(
            f'<div class="rp-card {color}"><div class="label">{escape(title)}<span>↗</span></div>'
            f"<b>{escape(value)}</b><small>{escape(text)}</small></div>"
        )
        st.button(
            title,
            key="rp_open_" + page,
            on_click=go_to,
            args=(page,),
            help=sub + "\n\n" + help_text,
            use_container_width=True,
        )


def source_help(c, sources):
    return f"{c['id']} · v{c['version']}\n\n" + "\n\n".join(f"**{s}** · {c['required'][s]}" for s in sources)


def primary_measure(f, category):
    source = f[f.source.isin(CATEGORIES[category])]
    if category == "factory":
        source = source[
            source.source.isin(["PQC", "End QC"])
            & source.inspected.gt(0)
            & source.defects.ge(0)
            & ~source.note.str.contains("First-piece")
        ]
    if category == "aql":
        source = source[source.fail.notna()]
    return source


def overview(f, a, ranks, c, t):
    k = m.kpis(f)

    def trend(category, metric):
        views = m.time_views(primary_measure(f, category))
        out = []
        for period in ("WK", "YTD"):
            d = views.get(period)
            if d is not None:
                v = m.kpis(d).get(metric, np.nan)
                out.append((d.week.max().strftime("%G W%V") if period == "WK" else "YTD") + "  " + fmt(v))
        return "  ·  ".join(out) or "—"

    def help_for(cat, formula):
        return formula + "\n\n" + source_help(c, CATEGORIES[cat])

    with st.container(key="rp_cards"):
        cols = st.columns(4)
        with cols[0]:
            card(
                "factory",
                t("生产疵点率", "Factory defect rate"),
                fmt(k["Defect %"]),
                t("返工率 ", "Rework ") + fmt(k["Rework %"]),
                trend("factory", "Defect %"),
                help_for(
                    "factory",
                    t(
                        "PQC 与 End QC 有效配对行的疵点数或返工数合计 ÷ 检验数合计。无分母的记录单列。",
                        "PQC and End QC · sum of defects or rework / matched inspected quantity. Unpaired rows excluded.",
                    ),
                ),
            )
        with cols[1]:
            card(
                "aql",
                t("AQL 通过率", "AQL pass rate"),
                fmt(k["AQL pass %"]),
                t("疵点率 ", "Defects ") + fmt(k["AQL defect %"]),
                trend("aql", "AQL pass %"),
                help_for(
                    "aql",
                    t(
                        "通过次数 ÷ 有效结果数。疵点数 ÷ 对应检验数量。按验货来源展开。",
                        "Pass / valid decisions. Defects / corresponding inspected quantity. Open for inspector split.",
                    ),
                ),
                "ok" if k["AQL fail %"] < c["rules"]["AQL fail %"]["threshold"] else "",
            )
        with cols[2]:
            ppm = k["PPM"]
            card(
                "customer",
                t("客户与零部件", "Customer & component"),
                fmt(ppm, " PPM", 0) if pd.notna(ppm) else fmt(k["NC qty"], " NC", 0),
                "NQC  " + fmt(k["NQC"], "", 2),
                t("PO 覆盖不足 · 显示 NC 数量", "Missing PO coverage · NC quantity")
                if pd.isna(ppm) and pd.notna(k["NC qty"])
                else t("退货数 ", "Returns ") + fmt(k["Returns"], "", 0),
                help_for(
                    "customer",
                    t(
                        "PPM = 零部件 NC 数量 ÷ 匹配订单数量 × 100 万。NQC 使用源金额，演示按 NC 数量 × 单价计算。退货快照不计入 NC。",
                        "PPM = component NC / matched PO quantity × 1M. NQC from source. Undated returns excluded from NC.",
                    ),
                ),
            )
        with cols[3]:
            card(
                "machine",
                t("设备规格符合率", "Machine stability"),
                fmt(k["Stability %"]),
                "NG  " + fmt(k["Machine NG %"]) + "  ·  " + t("漂移 ", "Drift ") + fmt(k["Drift %"]),
                t("实验室未通过率 ", "Lab fail ") + fmt(k["Lab fail %"]),
                help_for(
                    "machine",
                    t(
                        "规格内实测数 ÷ 有效规格实测数。NG ÷ 有判定记录数。EWMA 独立计算。",
                        "Within spec / valid measurements with limits. NG / valid decisions. EWMA evaluated separately.",
                    ),
                ),
            )
        cols = st.columns(4)
        for i, kind in enumerate(m.KEYS):
            r = ranks[kind][0]
            n = int(r.High.sum())
            _, limited = analysis.coverage(r, kind, c)
            with cols[i]:
                card(
                    kind.lower(),
                    t("高风险供应商", "High-risk suppliers")
                    if i == 0
                    else t("高风险产品", "High-risk products"),
                    str(n),
                    (
                        f"FG  {sum(r.High & (r.index.get_level_values('nature') == 'FG'))}  ·  CPT  "
                        f"{sum(r.High & (r.index.get_level_values('nature') == 'CPT'))}"
                    )
                    if i == 0
                    else t(
                        f"{limited.sum():,} 受限 · {r.Score.isna().sum():,} 无评分",
                        f"{limited.sum():,} limited · {r.Score.isna().sum():,} unscored",
                    )
                    if r.Score.isna().any()
                    else t(f"{limited.sum():,} 项评分受限", f"{limited.sum():,} limited by coverage"),
                    t(
                        f"共 {len(r):,} 项 · {r.Score.isna().sum()} 项无评分",
                        f"{len(r):,} total · {r.Score.isna().sum()} unscored",
                    ),
                    t(
                        "评分受限表示现有来源即使满分也达不到分数门槛。权重",
                        "Limited coverage means the score cannot reach the threshold even at maximum source scores. Weights",
                    )
                    + " · "
                    + str(dict(zip(m.GROUPS, c["weights"][kind])))
                    + (
                        f" · ≥ {c['high']:g} / ≥ {c['count']} " + t("组异常", "abnormal groups")
                        if i == 0
                        else f" · ≥ {c['product_high']:g}"
                    )
                    + "\n\n"
                    + source_help(c, SOURCES),
                    "risk" if n else "",
                )
        with cols[2]:
            card(
                "confidence",
                t("数据置信度", "Data confidence"),
                fmt(a.Confidence, "%", 1),
                t("需验证数据", "Needs validation")
                if a.Confidence < c["low"]
                else t("目标 ", "Target ") + fmt(c["target"], "%", 0),
                t("必填项完整率 ", "Required fields ") + fmt(a.Mandatory, "%", 1),
                str(dict(zip(m.CONF, c["weights"]["Confidence"]))) + "\n\n" + source_help(c, SOURCES),
                "warn" if a.Confidence < c["low"] else "ok",
            )
        with cols[3]:
            dates = f.date.dropna()
            card(
                "period",
                t("数据覆盖期", "Data application period"),
                dates.max().strftime("%Y-%m-%d") if len(dates) else "—",
                t("起始 ", "From ") + (dates.min().strftime("%Y-%m-%d") if len(dates) else "—"),
                t(
                    f"{f.source.nunique()} 类来源 · {len(f):,} 条记录",
                    f"{f.source.nunique()} sources · {len(f):,} rows",
                ),
                t(
                    "筛选后各来源最早到最新有效日期。仅供查看。",
                    "Earliest to latest valid date per filtered source. Display only.",
                )
                + "\n\n"
                + source_help(c, SOURCES),
                "dates",
            )


def confidence_view(f, a, gaps, c, t):
    for col, name, weight, label in zip(
        st.columns(4),
        m.CONF,
        c["weights"]["Confidence"],
        [
            t("必填完整率", "Mandatory"),
            t("可追溯率", "Traceability"),
            t("来源覆盖率", "Coverage"),
            t("时效达标率", "Freshness"),
        ],
    ):
        col.metric(label, fmt(a[name], "%", 1), help=f"{weight}% × {a[name]:.2f}%")
        col.progress(min(1.0, max(0.0, a[name] / 100)))
        col.caption(
            t(
                f"权重 {weight:g}% · 缺口 {(100 - a[name]) * weight / 100:.2f} 分",
                f"Weight {weight:g}% · {(100 - a[name]) * weight / 100:.2f} pts lost",
            )
        )
    st.caption(
        t(
            f"追溯需供应商、订单或工单和产品标识。来源覆盖率按供应商平均。时效按最近 {c['sla']} 天计算。目标 {c['target']:g}%，低于 {c['low']:g}% 需验证。",
            f"Trace requires supplier, order and product. Coverage averages across suppliers. SLA {c['sla']} days. Target {c['target']:g}%, validate below {c['low']:g}%.",
        )
    )
    st.markdown(t("**按来源查看影响**", "**Impact by source**"))
    table(analysis.source_health(f, c).round(2))
    st.caption(
        t(
            "扣分按必填、追溯和时效分摊。来源覆盖率单独按对象计算。",
            "Loss covers mandatory fields, trace and freshness. Coverage is assessed separately per entity.",
        )
    )
    if not gaps.empty:
        gaps = gaps.copy()
        gaps["Confidence cost (pts)"] = (
            gaps.Missing / f.required_count.sum() * c["weights"]["Confidence"][0]
        ).round(3)
        with st.expander(t("缺失字段与扣分", "Missing fields and penalties")):
            table(gaps.sort_values("Missing", ascending=False), height=310)


def pareto(d, t, key):
    issues = d.loc[d.defect_family.ne(""), "defect_family"].value_counts()
    if issues.empty:
        st.info(t("没有可识别的疵点描述。", "No recorded defect descriptions."))
        return
    top = issues.head(10)
    names = [s[:30] + ("…" if len(s) > 30 else "") for s in top.index]
    fig = go.Figure(
        go.Bar(
            x=list(range(len(top))),
            y=top.values,
            customdata=top.index,
            hovertemplate="%{customdata} · %{y}<extra></extra>",
            marker_color=BLUE,
        )
    )
    fig.add_scatter(
        x=list(range(len(top))),
        y=top.cumsum() / issues.sum(),
        yaxis="y2",
        line_color="#c97b16",
        hovertemplate="%{y:.1%}<extra></extra>",
    )
    fig.update_layout(
        yaxis2={"overlaying": "y", "side": "right", "range": [0, 1.05], "tickformat": ".0%", "showgrid": False},
        showlegend=False,
    )
    fig.update_xaxes(tickvals=list(range(len(top))), ticktext=names, tickangle=-25)
    chart(fig, 320, key=key)
    st.caption(
        t(
            "按异常记录数排名，折线为累计占比。组合描述保留原文。",
            "By exception records, with cumulative share. Composite descriptions kept intact.",
        )
    )


def weekly(d, t, key, c):
    z = m.metabase(d)
    if d.week.notna().any():
        series = m.aggregate(z, [d.week]).sort_index()
        opts = [k for k in m.METRICS if series[k].notna().any()]
        if opts:
            metric = st.selectbox(t("每周走势", "Weekly trend"), opts, key=key + "_metric")
            s = series[metric].dropna()
            fig = go.Figure(
                go.Scatter(
                    x=s.index,
                    y=s,
                    mode="lines+markers",
                    line={"color": BLUE, "width": 2},
                    marker_size=5,
                    hovertemplate="%{x|%Y-%m-%d} · %{y:.2f}<extra></extra>",
                )
            )
            rule = c["rules"][metric]
            if rule["mode"] == "Absolute":
                fig.add_hline(y=rule["threshold"], line_dash="dot", line_color=RED)
            chart(fig, 240, key=key)
            return
    st.caption(t("当前记录没有可计算的周趋势。", "No weekly measure available."))


def details(page, f, a, gaps, c, t, ranks):
    d = f[f.source.isin(CATEGORIES[page])]
    if page == "confidence":
        confidence_view(f, a, gaps, c, t)
    elif page == "period":
        table(m.period_table(f))
        st.caption(
            t(
                "Days 为距系统今日的天数。周数据以周一代表，无日期的 N0 快照保留在总数内。异常未来日期不参与时间计算。",
                "Days since last record. Weekly data uses Monday. Undated N0 snapshots remain in totals. Future dates excluded from periods.",
            )
        )
        if f.flag.ne("").any():
            table(f.loc[f.flag.ne(""), ["file", "sheet", "row", "raw_date", "flag"]])
    elif d.empty:
        st.info(t("此范围没有该来源的记录。", "No such records in this selection."))
    else:
        fields = {
            "factory": ["Defect %", "Rework %"],
            "aql": ["AQL pass %", "AQL defect %", "Gap pp"],
            "customer": ["PPM", "NC qty", "Returns", "NQC"],
            "machine": ["Stability %", "Machine NG %", "Drift %", "Lab fail %"],
        }[page]
        views = {"All": d, **m.time_views(primary_measure(d, page))}
        stats = pd.DataFrame({k: m.kpis(v).reindex(fields) for k, v in views.items()}).T
        stats["Rows"] = [len(v) for v in views.values()]
        stats["Through"] = [str(v.date.max().date()) if v.date.notna().any() else "—" for v in views.values()]
        if page == "machine":
            stats["Blocked %"] = [
                (lambda x: 100 * x.NG.sum() / x.Batches.sum() if len(x) else np.nan)(analysis.blocking(v))
                for v in views.values()
            ]
            stats = stats.drop(columns=["Rows"])
        stats = stats.rename(
            index={
                "All": t("全部", "All"),
                "WK": t("最新周", "Latest week"),
                "WK −1": t("上一周", "Previous week"),
                "YTD": t("年累计", "YTD"),
            },
            columns={
                "Through": t("截至", "Through"),
                "Rows": t("记录数", "Rows"),
                "Blocked %": t("拦截率 %", "Blocked %"),
                "Defect %": t("疵点率 %", "Defect %"),
                "Rework %": t("返工率 %", "Rework %"),
                "Stability %": t("符合率 %", "In spec %"),
                "Drift %": t("漂移 %", "Drift %"),
                "Lab fail %": t("实验室 NG %", "Lab fail %"),
                "AQL pass %": t("通过率 %", "AQL pass %"),
                "AQL defect %": t("疵点率 %", "AQL defect %"),
                "Gap pp": t("差距 pp", "Gap pp"),
                "Machine NG %": t("设备 NG %", "NG %"),
                "Returns": t("退货数", "Returns"),
            },
        )
        table(stats.round(2).rename_axis(t("周期", "Period")).reset_index())
        inspect, trends, records = st.tabs(
            [t("异常分析", "Exceptions"), t("趋势与疵点", "Trends & defects"), t("原始记录", "Records")]
        )
        with inspect:
            if page == "aql":
                pairs = analysis.paired_aql(d)
                if pairs.empty:
                    st.info(
                        t(
                            "没有可核实的同单对比。Gap 仅反映两组整体通过率之差。",
                            "No verified pairs. Gap compares overall pass rates only.",
                        )
                    )
                else:
                    bad = pairs[pairs.Disagree]
                    st.markdown(
                        t(
                            f"**同单结论不一致　{len(bad)} / {len(pairs)}**　按供应商、PO 和型号配对",
                            f"**{len(bad)} of {len(pairs)} decisions differ**　Matched by supplier, PO and model",
                        )
                    )
                    if len(bad):
                        table(
                            bad.drop(columns="Disagree").replace(
                                {"Factory": {0: "Pass", 1: "Fail"}, "Decathlon": {0: "Pass", 1: "Fail"}}
                            ),
                            height=min(215, 39 + 35 * len(bad)),
                        )
                rows = []
                for (supplier, source), group in d.groupby(["supplier", "inspection"]):
                    k = m.kpis(group)
                    rows.append(
                        {
                            "Supplier": supplier,
                            "Inspector": source,
                            "Decisions": group.fail.count(),
                            "Pass %": k["AQL pass %"],
                            "Defect %": k["AQL defect %"],
                        }
                    )
                table(pd.DataFrame(rows).round(2), height=min(285, 39 + 35 * len(rows)))
                st.caption(
                    t(
                        "Gap 为总体通过率差，单位为百分点。同单比较排除缺少标识或同一方结论冲突的记录。",
                        "Gap is the overall pass-rate difference in pp. Pairing excludes missing keys and conflicting decisions within one party.",
                    )
                )
            if page == "factory":
                alerts = analysis.process_alerts(d)
                if not alerts.empty:
                    st.markdown(
                        t(
                            f"**{int(alerts.Alert.sum())} 个工序组合超出历史范围**",
                            f"**{int(alerts.Alert.sum())} process combinations above baseline**",
                        )
                    )
                    st.caption(
                        t(
                            "各组合最近一周与前一周对比。上限取此前 12 周均值加两倍标准差，至少需两周历史。仅作诊断。",
                            "Latest vs prior week, in pp. Diagnostic limit uses the prior 12 weeks’ mean plus 2σ, requiring two weeks.",
                        )
                    )
                    table(
                        alerts[
                            ["supplier", "process", "line", "model", "Rate %", "Δ pp", "Upper %", "Alert"]
                        ].round(2),
                        height=min(265, 39 + 35 * len(alerts)),
                    )
                with st.expander(t("检验量与独立返工单", "Volumes and unpaired rework")):
                    table(
                        d.groupby(["supplier", "source"])[["inspected", "defects", "rework"]]
                        .sum(min_count=1)
                        .reset_index()
                    )
                st.caption(
                    t(
                        "返工率只计同一记录上有检验数量的返工。未配对记录单列。",
                        "Rework rates use only matched inspection counts. Standalone reports are separate.",
                    )
                )
            if page == "customer":
                _, n, total, qty = m.component_ppm(d)
                st.caption(
                    t(
                        f"物料 PO 匹配 {n:,}/{total:,} 条 · 订单量 {qty:,.0f}。缺分母时保留 NC 与 NQC。",
                        f"{n:,}/{total:,} component rows matched · {qty:,.0f} ordered. NC and NQC cover missing denominators.",
                    )
                )
                z = analysis.priority(d)
                if not z.empty:
                    st.markdown(
                        t(
                            f"**安全或法规 {z.alarm.sum()}　·　缺货 {z.short.sum()}**",
                            f"**Safety or legal {z.alarm.sum()}　·　Shortage {z.short.sum()}**",
                        )
                    )
                    table(
                        z[["Severity", "supplier", "model", "defect", "nc", "nqc", "decision"]],
                        height=min(285, 39 + 35 * len(z)),
                    )
                with st.expander(t("按来源核对金额", "Reconcile NQC")):
                    table(
                        d.groupby(["source", d.date.notna().rename("Dated")])[["nc", "nqc", "returns"]]
                        .sum(min_count=1)
                        .reset_index()
                    )
                    st.caption(
                        t(
                            "NQC 优先使用来源金额，演示按 NC 数量 × 单价计算。无日期记录仅计入总数。",
                            "NQC uses source amounts. Demo uses NC × unit cost. Undated records count only toward totals.",
                        )
                    )
            if page == "machine":
                blocks = analysis.blocking(d)
                if blocks.empty:
                    st.caption(
                        t(
                            "缺少可用批次，无法计算批次拦截率。",
                            "Batch blocking is unavailable without identified lots.",
                        )
                    )
                else:
                    st.caption(
                        t(
                            "批次拦截率 = 含 NG 的批次 ÷ 有判定的批次。同批多次实测仅计一次。",
                            "Blocked = batches with any NG / decided batches. Repeated readings count once per batch.",
                        )
                    )
                    with st.expander(t("按设备、产线和型号拆分", "Break down by machine, line and model")):
                        table(blocks.round(2))
                machine_chart(d, t)
        with trends:
            left, right = st.columns(2)
            with left:
                weekly(d, t, "rp_metric_trend", c)
                metric = st.session_state.get("rp_metric_trend_metric")
                if metric and c["rules"][metric]["mode"] == "Absolute":
                    st.caption(
                        t("当前异常阈值", "Current alert threshold")
                        + f"　{metric} {c['rules'][metric]['operator']} {c['rules'][metric]['threshold']:g}"
                    )
            with right:
                st.markdown(t("**疵点分布**", "**Defect Pareto**"))
                pareto(d, t, "rp_metric_pareto")
        with records:
            raw_table(d, c, t, supplier_scores=ranks["Supplier"][0])
    if page in ("period", "confidence") and st.toggle(
        t("查看来源明细", "Source records"), key="rp_details_" + page
    ):
        raw_table(d, c, t, supplier_scores=ranks["Supplier"][0])


def machine_chart(d, t):
    s = d[d.source.eq("Machine") & d.measured.notna() & d.flag.eq("")]
    if s.empty:
        return
    keys = m.machine_keys(s)
    options = s.groupby(keys).size().sort_values(ascending=False, kind="stable")
    choice = st.selectbox(
        t("设备实测与规格", "Process measurements and limits"),
        options.index.tolist(),
        format_func=lambda row: " · ".join(filter(None, row)) + f" ({options.loc[row]})",
    )
    group = s[(s[keys] == list(choice)).all(axis=1)].sort_values(["date", "timestamp", "row"])
    fig = go.Figure()
    for field, label, color in [("measured", "Actual", BLUE), ("upper", "USL", RED), ("lower", "LSL", RED)]:
        if group[field].notna().any():
            fig.add_scatter(y=group[field], name=label, mode="lines", line={"color": color, "width": 1.5})
    fig.add_scatter(y=group.measured.ewm(alpha=0.2, adjust=False).mean(), name="EWMA", line_color=GREEN)
    base = group.measured.iloc[:20]
    if len(group) > 20 and base.std() > 0:
        for direction, label in ((1, "UCL"), (-1, "LCL")):
            level = base.mean() + direction * 3 * base.std() * (0.2 / 1.8) ** 0.5
            fig.add_scatter(
                x=[20, len(group) - 1],
                y=[level, level],
                name=label,
                mode="lines",
                line=dict(color="#9367bc", dash="dot"),
            )
    chart(fig, 280, key="rp_spc")
    st.caption(
        t(
            "按观测顺序展示。EWMA 平滑系数 0.2，前 20 个有效点建立基线，超过 3 倍 EWMA 标准差标记漂移。",
            "Observation order. EWMA α = 0.2, first 20 valid readings as baseline, drift beyond 3 EWMA standard deviations.",
        )
    )


def ranking(kind, f, ranks, c, t, tools, meta):
    title, typ, status, _, order, up, export = tools
    nature = None
    r = ranks[kind][0]
    if kind == "Supplier":
        available = set(r.index.get_level_values("nature"))
        selected = st.session_state.get("rp_nature")
        if selected not in available:
            selected = "FG" if "FG" in available else "CPT"
        # Streamlit treats a translated label as a new widget. Carry the code
        # across that change, even when the existing selection is still valid.
        st.session_state["rp_nature"] = selected
        nature = typ.segmented_control(
            t("供应商类型", "Supplier type"),
            ["FG", "CPT"],
            default=None,
            format_func=lambda v: t("成品厂", "Finished") if v == "FG" else t("物料厂", "Material"),
            key="rp_nature",
            width="stretch",
            label_visibility="collapsed",
        )
        if not nature:
            st.caption(t("请选择工厂类型。", "Select a supplier type."))
            return
        r = r[r.index.get_level_values("nature") == nature]
    if r.empty:
        listing.list_title(title, t, kind, 0, 0)
        st.info(t("当前范围没有可排名的记录。", "No identified entities in scope."))
        return
    cap, limited = analysis.coverage(r, kind, c)
    d = r.reset_index()
    d["Risk"] = np.select(
        [d.Override, d.High, d.Score.isna(), limited, d.Validation],
        [
            t("安全 / 法规", "Safety / legal"),
            t("高风险", "High risk"),
            t("无评分", "Unscored"),
            t("评分受限", "Limited"),
            t("待验证", "Validate"),
        ],
        default=t("未触发", "Below trigger"),
    )
    d["Review"] = np.where(d.Validation, t("需验证", "Validate"), "")
    abnormal = d[list(m.GROUPS)].where(d[[g + " hit" for g in m.GROUPS]].to_numpy())
    d["Top source"] = abnormal.fillna(-1).idxmax(axis=1).where(abnormal.notna().any(axis=1), "—")
    d["Score cap"] = cap.values
    d["Rule ID"] = d.Rule + " " + d.Version
    identity = "supplier" if kind == "Supplier" else "product"
    if kind == "Supplier":
        d["Signal"] = np.where(d.nature == "FG", "Customer", "FG IQC / Component")
    else:
        d["Name"] = r.index.map(f[f.name.ne("")].groupby(m.KEYS[kind]).name.first())
    if kind == "Product":
        options = ["all", "FG", "CPT"]
        st.session_state.rp_product_type = st.session_state.get("rp_product_type") or "all"
        item = (
            typ.segmented_control(
                t("产品类型", "Item type"),
                options,
                format_func=lambda v: {"all": t("全部", "All"), "FG": t("成品", "FG"), "CPT": t("物料", "CPT")}[
                    v
                ],
                default=None,
                key="rp_product_type",
                width="stretch",
                label_visibility="collapsed",
            )
            or "all"
        )
        if item != "all":
            visible = pd.MultiIndex.from_frame(f.loc[f.nature.eq(item), m.KEYS[kind]])
            d = d.loc[r.index.isin(visible)]
            nature = item
    listing.list_title(title, t, kind, len(d), int(d.High.sum()))
    limited_count = int(limited.values[d.index].sum())
    unscored_count = int(d.Score.isna().sum())
    mode = status.selectbox(
        t("风险筛选", "Risk filter"),
        ["all", "high", "limited", "validate"],
        label_visibility="collapsed",
        format_func=lambda x: {
            "all": t("全部状态", "All statuses"),
            "high": t("高风险", "High risk"),
            "limited": t("评分受限或无评分", "Limited or unscored"),
            "validate": t("低置信度", "Low confidence"),
        }[x],
        key="rp_status_" + kind,
    )
    if mode != "all":
        d = d.loc[
            {"high": d.High, "limited": limited.values[d.index] | d.Score.isna(), "validate": d.Validation}[
                mode
            ]
        ]
    if d.empty:
        st.info(t("没有符合此状态的对象。", "No entities with this status."))
        return
    cols = [identity, "Risk", "Score", "Confidence"] + (
        ["Top source", "Signals"] if kind == "Supplier" else ["Top defect", "Suppliers"]
    )
    if order != "default":
        d = d.sort_values(order, ascending=up, kind="stable", na_position="last")
    export.download_button(
        t("导出排名", "Download ranking"),
        csv_export(d[cols + ["community", "Rule ID"]].round(2)),
        ("DEMO_" if st.session_state.get("report_dataset") else "") + kind + "_ranking.csv",
        "text/csv",
        key="rp_download_rank",
        on_click="ignore",
    )
    listing.show_list(t, kind, d, r.index, order, up, mode, nature, go_to)
    a, b = st.columns(2)
    with a:
        top = d.sort_index().head(10)
        by_score, by_heat = st.tabs(
            [t("风险分贡献", "Risk contributions"), t("来源风险热图", "Source risk heatmap")]
        )
        with by_score:
            bars = go.Figure()
            for group, color in zip(m.GROUPS, COLORS):
                points = top[group + " pts"] * (top.Confidence / 100 if kind == "Supplier" else 1)
                bars.add_bar(
                    x=points,
                    y=top[identity].astype(str),
                    orientation="h",
                    name=group,
                    marker_color=color,
                    hovertemplate="%{y} · %{x:.1f}<extra>%{fullData.name}</extra>",
                )
            bars.update_layout(barmode="stack", xaxis_range=[0, 100])
            bars.update_yaxes(type="category", autorange="reversed")
            bars.add_vline(
                x=c["high" if kind == "Supplier" else "product_high"], line_dash="dot", line_color=RED
            )
            chart(bars, min(375, 130 + 31 * len(top)), key="rp_bar")
        with by_heat:
            vals = top[list(m.GROUPS)].to_numpy()
            fig = go.Figure(
                go.Heatmap(
                    z=vals,
                    x=list(m.GROUPS),
                    y=top[identity].astype(str),
                    zmin=0,
                    zmax=100,
                    colorscale=[[0, "#d4f3e4"], [0.5, "#ffedac"], [1, "#ffb7b2"]],
                    xgap=5,
                    ygap=5,
                    showscale=False,
                    texttemplate="%{z:.0f}",
                    textfont={"color": "#1b3057"},
                    hoverongaps=False,
                    hovertemplate="%{y} · %{x} %{z:.1f}<extra></extra>",
                )
            )
            fig.update_yaxes(type="category", autorange="reversed")
            fig.update_xaxes(side="top")
            chart(fig, min(360, 105 + 32 * len(top)), key="rp_heat")
            st.caption(
                t(
                    "原始来源分 0–100，空白表示缺少可评分证据。",
                    "Unweighted source risk, 0–100. Blank means no usable measure.",
                )
            )
    with b:
        if kind == "Product":
            st.markdown(t("**疵点 Pareto**", "**Defect Pareto**"))
            pareto(f[pd.MultiIndex.from_frame(f[m.KEYS[kind]]).isin(r.index[d.index])], t, "rp_rank_pareto")
        else:
            key = st.selectbox(
                t("供应商趋势", "Supplier trend"),
                r.index[d.index].tolist(),
                format_func=lambda x: x[-1],
                key="rp_trend_supplier",
            )
            weekly(subset(f, kind, key), t, "rp_supplier_trend", c)
    with st.expander(t("评分规则和加权贡献", "Rules and weighted contributions")):
        st.write(meta)
        if kind == "Supplier":
            st.write(
                t(
                    "成品厂使用终端客户信号。物料供应商使用收货厂 IQC 与零部件反馈。无供应商标识的记录仅保留在来源明细。",
                    "FG uses terminal customer signals. Materials use receiving-factory IQC and component NC. Unattributed records stay in source detail.",
                )
            )
        else:
            st.write(
                t(
                    "同一 Community 内按型号或零件汇总，覆盖所有相关供应商。",
                    "Grouped by community and model or component across suppliers.",
                )
            )
        if limited_count or unscored_count:
            st.write(
                t(
                    f"评分受限 {limited_count:,} 项，现有来源即使满分也达不到分数门槛。另有 {unscored_count:,} 项无评分。",
                    f"{limited_count:,} cannot reach the score threshold with current coverage. {unscored_count:,} unscored.",
                )
            )
        explanation(c, kind, t)
        table(
            d[
                [identity, "community", "Review", "Source role", "Rule ID", "Rows", "Score cap"]
                + (["Signal"] if kind == "Supplier" else ["Name"])
            ].round(2)
        )
        table(
            d[
                [identity] + [g + " pts" for g in m.GROUPS] + ["Raw", "Score", "Confidence", "Rule", "Version"]
            ].round(2)
        )


def subset(f, kind, entity):
    return f[(f[m.KEYS[kind]] == list(entity)).all(axis=1)]


def explanation(c, kind, t):
    st.caption(" · ".join(f"{g} {w:g}%" for g, w in zip(m.GROUPS, c["weights"][kind])))
    st.caption(
        t(
            "试算规则采用每组可用指标的最高分。达到阈值为 50 分，2 倍及以上为 100 分，严重性标记按 0 或 100 分。缺失组不补权，全部缺失时无评分。供应商分乘以置信度。",
            "Trial scoring uses each group's maximum. Threshold = 50, twice threshold = 100 (cap). Severity flags score 0 or 100. No redistribution for missing groups. All missing means no score. Supplier scores include a confidence multiplier.",
        )
    )
    st.caption(
        t(
            f"供应商 ≥ {c['high']:g} 分或至少 {c['count']} 组异常，产品 ≥ {c['product_high']:g} 分。安全或法规问题直接判高风险",
            f"Supplier ≥ {c['high']:g} or ≥ {c['count']} abnormal groups. Product ≥ {c['product_high']:g}. Safety/legal override ",
        )
        + (" ✓" if c["override"] else " ✕")
    )


def evidence(f, ranks, c, t):
    if "rp_pending" in st.session_state:
        kind, key = st.session_state.pop("rp_pending")
        st.session_state.rp_kind = kind
        st.session_state.rp_entity = key
        st.session_state.rp_section = "actions"
    left, right = st.columns([1, 2], vertical_alignment="center")
    with left:
        kind = st.radio(
            t("分析对象", "Entity"),
            list(m.KEYS),
            horizontal=True,
            key="rp_kind",
            format_func=lambda x: t("供应商", "Supplier") if x == "Supplier" else t("产品", "Product"),
            label_visibility="collapsed",
        )
    r, basis, limits, hits = ranks[kind]
    if r.empty:
        st.info(t("当前没有可追溯对象。", "No entities in the current filters."))
        return
    keys = r.index.tolist()
    selected = st.session_state.get("rp_entity")
    if selected not in keys:
        st.session_state.rp_entity = keys[0]
    entity = right.selectbox(
        t("选择对象", "Select entity"),
        keys,
        key="rp_entity",
        format_func=lambda x: " · ".join(x),
        label_visibility="collapsed",
    )
    row = r.loc[entity]
    d = subset(f, kind, entity)
    cols = st.columns(4)
    cols[0].metric(t("风险分", "Risk score"), fmt(row.Score, "", 1), help=f"{row.Rule} · {row.Version}")
    cols[1].metric(t("置信度", "Confidence"), fmt(row.Confidence, "%", 1))
    cols[2].metric(t("异常来源组", "Abnormal groups"), str(row.Signals) + " / 4")
    cols[3].metric(t("证据记录", "Evidence rows"), f"{len(d):,}")
    cc = d.cc[d.cc.ne("")].unique()
    if len(cc) == 1:
        cc_label = "CC " + cc[0]
    else:
        cc_label = ""
    reasons = hits.columns[hits.loc[entity]].tolist()
    text = [t("高风险", "High risk") if row.High else t("未触发高风险规则", "High-risk rule not triggered")]
    if cc_label:
        text.append(cc_label)
    if row.Override:
        text.append(t("安全或法规问题", "Safety or legal issue"))
    if row.Validation:
        text.append(t("需验证数据", "Needs validation"))
    cap, limited = analysis.coverage(r, kind, c)
    if pd.isna(row.Score):
        text[0] = t("无可评分证据", "No scorable evidence") if not row.High else text[0]
    elif limited.loc[entity]:
        text[0] = t(f"当前证据评分上限 {cap.loc[entity]:.1f}", f"Current score ceiling {cap.loc[entity]:.1f}")
    if reasons:
        group_names = [t("生产", "Factory"), "AQL", t("客户", "Customer"), t("设备与实验室", "Machine & lab")]
        labels = [name for g, name in zip(m.GROUPS, group_names) if row[g + " hit"]]
        text.append(
            t(
                "、".join(labels) + f" 共 {len(reasons)} 个指标异常",
                f"{len(reasons)} alerts across " + ", ".join(labels),
            )
        )
    (st.warning if row.High or row.Validation else st.caption)(" · ".join(text))
    st.session_state.rp_section = st.session_state.get("rp_section") or "link"
    section = st.segmented_control(
        t("明细", "Details"),
        ["link", "raw", "actions", "tracker"],
        default=None,
        format_func=lambda x: {
            "link": t("价值链追溯", "Value chain linkage"),
            "raw": t("原始证据", "Raw evidence"),
            "actions": t("行动跟进", "Action follow-up"),
            "tracker": t("全部行动", "All actions"),
        }[x],
        key="rp_section",
        label_visibility="collapsed",
    )
    if section == "raw":
        raw_table(d, c, t, row)
    elif section == "tracker":
        from reporting_settings import tracker

        tracker(f, ranks, t)
    elif section == "actions":
        from reporting_settings import actions

        actions(kind, entity, t)
    else:
        amounts = [row[g + " pts"] for g in m.GROUPS]
        factor = row.Confidence / 100 if kind == "Supplier" else 1
        detail = pd.DataFrame(
            {
                "Source": m.GROUPS,
                "Risk": [row[g] for g in m.GROUPS],
                "Weight %": c["weights"][kind],
                "Points": amounts,
                "Final pts": np.array(amounts) * factor,
            }
        )
        detail["Contribution %"] = detail.Points * 100 / row.Raw if row.Raw > 0 else np.nan
        st.markdown(t("**来源贡献**", "**Source contribution**"))
        if row.Raw > 0:
            fig = go.Figure()
            for (_, line), color in zip(
                detail.dropna(subset=["Points"]).iterrows(),
                [COLORS[i] for i in detail.index[detail.Points.notna()]],
            ):
                if line.Points > 0:
                    fig.add_bar(
                        y=[""],
                        x=[line["Contribution %"]],
                        name=line.Source,
                        orientation="h",
                        marker_color=color,
                        text=f"{line.Source} {line['Contribution %']:.1f}%",
                        textposition="inside",
                        showlegend=False,
                    )
            fig.update_layout(barmode="stack", xaxis_visible=False, yaxis_visible=False)
            chart(fig, 95, key="rp_contrib")
        with st.expander(t("查看贡献、触发条件和置信度", "Contributions, thresholds and confidence")):
            table(detail.round(2))
            explanation(c, kind, t)
            checks = pd.DataFrame(
                {
                    "Metric": list(m.METRICS),
                    "Mode": [c["rules"][k]["mode"] for k in m.METRICS],
                    "Value": basis.loc[entity, list(m.METRICS)].values,
                    "Operator": [c["rules"][k]["operator"] for k in m.METRICS],
                    "Threshold": limits.loc[entity, list(m.METRICS)].values,
                    "Abnormal": hits.loc[entity, list(m.METRICS)].values,
                }
            )
            table(checks.sort_values("Abnormal", ascending=False).round(3))
            _, _, gaps = m.quality_fields(d, c)
            confidence_view(d, row, gaps, c, t)
        links = d.sort_values(["event", "date"], ascending=False)
        a, b = st.columns([1, 2])
        query = a.text_input(
            t("搜索单号或批次", "Find order or lot"), placeholder="PO / WO / Batch", key="rp_find_trace"
        ).strip()
        if query:
            links = links[
                links[m.TRACE + ["batch", "record", "trace"]]
                .apply(lambda x: x.str.contains(query, case=False, regex=False))
                .any(axis=1)
            ]
        if links.empty:
            st.info(t("没有匹配的记录。", "No matching record."))
            return
        if len(links) > 250:
            p = st.number_input(
                t("每页 250 条 · 页码", "250 rows per page · page"), 1, (len(links) + 249) // 250, 1
            )
            links = links.iloc[250 * (p - 1) : 250 * p]
        pick = b.selectbox(
            t("追溯起点 · 最近异常优先", "Trace from · recent exceptions first"),
            links.index.tolist(),
            key="rp_trace",
            format_func=lambda i: (
                f"{links.at[i, 'source']} · {links.at[i, 'po'] or links.at[i, 'workorder'] or links.at[i, 'component_po'] or '—'} · {str(links.at[i, 'date'])[:10]} · #{links.at[i, 'row']}"
            ),
        )
        item = d.loc[pick]
        cells = [
            (
                t("供应商 → 收货方", "Supplier → receiver"),
                " → ".join(dict.fromkeys(filter(None, [item.material, item.supplier, item.fg]))),
            ),
            (
                t("订单 / 工单", "Order / workorder"),
                " · ".join(filter(None, [item.po, item.workorder, item.component_po, item.batch])),
            ),
            (t("型号 / 零件", "Model / component"), item["product"] or item["name"]),
            (item.role, item.source),
        ]
        st.html(
            '<div class="rp-chain">'
            + "<b>→</b>".join(f"<div><small>{escape(k)}</small>{escape(v or '—')}</div>" for k, v in cells)
            + "</div>"
        )
        st.caption(f"{item.file} · {item.sheet} · #{item.row} · {item.defect or item.result or '—'}")
        related = analysis.linked_rows(f, item)
        st.caption(
            t(
                f"筛选范围内关联 {len(related)} 条 · 同供应商订单或同上下游的物料 PO",
                f"{len(related)} records in scope · same supplier order or component PO with matching parties",
            )
        )
        table(
            related[["source", "supplier", "model", "po", "workorder", "result", "defect", "row"]],
            height=min(318, 39 + 35 * len(related)),
        )


def csv_export(data):
    # Prevent spreadsheet programs from treating source descriptions as formulas.
    out = data.copy()
    for col in out.select_dtypes(include=["object", "string"]):
        v = out[col]
        mask = v.str.match(r"^\s*[=+@-]", na=False)
        if mask.any():
            out.loc[mask, col] = "'" + v[mask]
    return out.to_csv(index=False).encode("utf-8-sig")


def raw_table(d, c, t, row=None, supplier_scores=None):
    filters = ["file", "source", "role", "nature", "supplier", "material", "fg", "inspection"]
    if d.empty:
        return
    periods = {r.source: r.Start + " — " + r.End for r in m.period_table(d).itertuples()}
    with st.expander(t("明细筛选", "Evidence filters")):
        for i in range(0, len(filters), 4):
            for col, key in zip(st.columns(4), filters[i : i + 4]):
                choice = col.multiselect(key, sorted(set(d[key]) - {""}), key="rpd_" + key)
                if choice:
                    d = d[d[key].isin(choice)]
        query = st.text_input(
            t("追溯单号 · PO / 工单 / 物料 PO / 批次", "Trace key · PO / workorder / component PO / lot")
        )
        if query.strip():
            d = d[
                d[m.TRACE + ["trace", "batch", "record"]]
                .apply(lambda s: s.str.contains(query.strip(), regex=False, case=False))
                .any(axis=1)
            ]
    if d.empty:
        st.info(t("没有匹配的证据。", "No matching evidence."))
        return
    data = d.copy()
    data["Rule ID"] = c["id"]
    data["Version"] = c["version"]
    data["Required"] = data.source.map(c["required"])
    data["Data period"] = data.source.map(periods)
    group = data.source.map(
        {
            "PQC": "Factory",
            "End QC": "Factory",
            "Rework": "Factory",
            "Machine": "Machine/Lab",
            "Lab": "Machine/Lab",
            "AQL": "AQL",
            "Customer": "Customer",
            "Component": "Customer",
            "IQC": "Customer",
        }
    )
    group = group.mask(data.source.eq("IQC") & data.role.eq("Process"), "Process only")
    data["Group"] = group
    cols = [
        "source",
        "role",
        "nature",
        "supplier",
        "fg",
        "material",
        "component_po",
        "po",
        "workorder",
        "model",
        "defect",
        "result",
        "inspected",
        "defects",
        "rework",
        "nc",
        "nqc",
        "date",
        "file",
        "sheet",
        "row",
    ]
    if row is not None:
        data["Score"] = row.Score
        data["Confidence"] = row.Confidence
        data["Group share %"] = group.map(
            {k: row[k + " pts"] * 100 / row.Raw if row.Raw > 0 else np.nan for k in m.GROUPS}
        )
        cols += ["Score", "Group share %", "Confidence"]
    elif supplier_scores is not None:
        points = [k + " pts" for k in m.GROUPS]
        data = data.join(supplier_scores[["Score", "Confidence", "Raw", *points]], on=m.KEYS["Supplier"])
        data["Group share %"] = np.nan
        for k in m.GROUPS:
            mask = group.eq(k)
            data.loc[mask, "Group share %"] = m.ratio(data.loc[mask, k + " pts"], data.loc[mask, "Raw"])
        cols += ["Score", "Group share %", "Confidence"]
    data["Defect %"] = m.ratio(data.defects, data.inspected).where(
        data.source.isin(["PQC", "End QC", "AQL", "IQC"]) & ~data.note.str.startswith("Exception log")
    )
    data["Pass"] = 1 - data.fail
    cols += ["defect_family", "Pass", "outside", "drift"]
    if "category_candidate" in data:
        cols += ["category_candidate"]
    cols += [
        "Rule ID",
        "Version",
        "Group",
        "Defect %",
        "Required",
        "Data period",
        "missing",
        "raw_date",
        "flag",
    ]
    cols += [k for k in m.FIELDS + ["trace_ok", "fresh", "timestamp"] if k in data and k not in cols]
    data["KPI"] = analysis.diagnostic_value(data)
    data["Traceability key"] = data[m.TRACE + ["batch"]].replace("", pd.NA).bfill(axis=1).iloc[:, 0].fillna("")
    cols += ["Traceability key"]
    cols += ["KPI"] + [x for x in ("machine", "unit_cost") if x in data]
    order = ["file", "nature", "fg", "material"] + (["Score"] if "Score" in data else []) + ["row"]
    display = data[cols].sort_values(order, ascending=[k != "Score" for k in order])
    if st.session_state.get("report_dataset"):
        display = display.assign(Dataset="DEMO")
    st.caption(
        t(
            f"共 {len(display):,} 条。列头可排序。分组贡献按对象计算，不可按行相加。",
            f"{len(display):,} records. Click headers to sort. Group shares refer to the entity and must not be summed over rows.",
        )
    )
    full = st.toggle(
        t("显示全部字段", "All fields"),
        key="rp_all_cols",
        help=t(
            "包含必填字段、规则版本、源文件与日期。疵点候选仅为词典建议。",
            "Includes mandatory fields, versions, original file and dates. Category candidates are dictionary suggestions.",
        ),
    )
    compact = ["source", "supplier", "model", "defect", "KPI", "result", "row"]
    table(
        display if full else display[compact],
        height=370,
        column_config={
            "source": t("来源", "Source"),
            "supplier": t("供应商", "Supplier"),
            "model": t("型号", "Model"),
            "defect": t("疵点", "Defect"),
            "result": t("结论", "Result"),
            "row": t("源行号", "Row"),
        },
    )
    st.download_button(
        t("导出筛选明细", "Export filtered evidence"),
        csv_export(display),
        ("DEMO_" if st.session_state.get("report_dataset") else "") + "Quality_evidence.csv",
        "text/csv",
        key="rp_csv",
        on_click="ignore",
    )


@st.cache_data(show_spinner=False, max_entries=2)
def demo_rows(today):
    import reporting_demo

    return m.prepare(reporting_demo.observations(today), today)


def activate_mode(demo, today):
    state = st.session_state
    prior = state.get("report_dataset", False)
    if prior != demo:
        state["report_store_" + str(prior)] = {k: state[k] for k in ("rp_actions", "rp_profiles") if k in state}
        for key in list(state):
            if key.startswith(("rp_", "rpd_", "act_", "rweights_", "rrules_", "rconf_", "rrequired_")):
                del state[key]
        state.update(state.get("report_store_" + str(demo), {}))
    state["report_dataset"] = demo
    if demo and "rp_actions" not in state:
        import reporting_demo

        state.rp_actions = reporting_demo.examples(today)


def switch_mode():
    if st.session_state.report_demo_switch:
        st.query_params["demo"] = "1"
    elif "demo" in st.query_params:
        del st.query_params["demo"]


def render(root, events, t):
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    st.html("<style>" + (Path(root) / "reporting.css").read_text() + "</style>")
    with st.spinner(t("正在核对检验、订单和客户记录…", "Matching inspections, orders and customer records…")):
        demo = st.query_params.get("demo") == "1"
        activate_mode(demo, today)
        all_data = demo_rows(today) if demo else load(root, inputs(root), today, events)
    locale = t("zh", "en")
    if st.session_state.get("rp_locale", locale) != locale:
        for key in (
            "rp_kind",
            "rp_entity",
            "rp_status_Supplier",
            "rp_status_Product",
            "rp_product_type",
            "rp_asc_Product",
            "rp_asc_Supplier",
            "rp_order_Product",
            "rp_order_Supplier",
            "rp_all_cols",
            "rp_find_trace",
        ):
            if key in st.session_state:
                st.session_state[key] = st.session_state[key]
    st.session_state.rp_locale = locale
    page = st.query_params.get("report", "overview")
    if page not in {**PAGES, **CATEGORIES}:
        page = "overview"
    with st.container(key="rp_root"):
        with st.container(key="rp_nav"):
            nav = st.columns([1, 1.1, 1, 1.2, 1, 1], gap="small", vertical_alignment="center")
            with nav[-1]:
                st.toggle(
                    t("演示数据", "Demo data"),
                    value=demo,
                    key="report_demo_switch",
                    on_change=switch_mode,
                    help=t(
                        "切换后筛选会重置。演示与文件快照的规则和行动分开保存。",
                        "Switching clears filters. Rules and actions are separate for each dataset.",
                    ),
                )
            for col, (name, labels) in zip(nav, PAGES.items()):
                active = page == name or (name == "overview" and page in CATEGORIES)
                col.button(
                    t(*labels),
                    key="rp_nav_" + name,
                    type="primary" if active else "secondary",
                    on_click=go_to,
                    args=(name,),
                    use_container_width=True,
                )
        tools = listing.list_tools(t, page.title()) if page in ("supplier", "product") else None
        selected, view = filters(all_data, t, page, tools)
        profiles = st.session_state.setdefault("rp_profiles", [m.defaults()])
        c = m.active_profile(profiles, selected, today)
        badge = (t("演示", "Demo") if demo else t("文件快照", "Snapshot")) + f" · {c['id']} v{c['version']}"
        if page == "rules":
            from reporting_settings import settings

            settings(c, profiles, selected, t)
            return
        if view.empty:
            if tools:
                listing.list_title(tools[0], t, page.title(), 0, 0)
            st.info(t("该组合没有数据，请调整筛选。", "No matching records. Adjust your filters."))
            return
        f, a, gaps, ranks = m.analyze(view, c)
        subtitles = {
            "factory": t("生产质量", "Factory quality"),
            "aql": t("验货来源对比", "AQL comparison"),
            "customer": t("客户与零部件", "Customer & component"),
            "machine": t("设备与实验室", "Machine & lab"),
            "confidence": t("数据置信度", "Data confidence"),
            "period": t("数据覆盖期", "Data application period"),
        }
        title = (
            "Smart Quality Reporting"
            if page == "overview"
            else (subtitles[page] if page in subtitles else t(*PAGES[page]))
        )
        period = (
            f"{f.date.min():%Y-%m-%d} – {f.date.max():%Y-%m-%d}"
            if f.date.notna().any()
            else t("无日期", "Undated")
        )
        info = t(f"置信度 {a.Confidence:.1f}%", f"Confidence {a.Confidence:.1f}%")
        if a.Confidence < c["low"]:
            info += t(" · 待验证", " · Validate")
        if tools:
            ranking(page.title(), f, ranks, c, t, tools, "　·　".join([info, period, badge]))
            return
        if page != "overview":
            header(title, info, period)
        if page == "overview":
            overview(f, a, ranks, c, t)
        elif page == "evidence":
            evidence(f, ranks, c, t)
        else:
            details(page, f, a, gaps, c, t, ranks)
