"""NEA inspection feeds in the existing Quality Dashboard."""

from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import nea_dashboard as data
from cluster_weights import tu_cluster_profile
from quality_chart_ui import (
    build_quality_pareto,
    quality_pareto_rows_html,
    style_quality_trend,
)

DASHBOARD_TEMPLATE = "original-v1"

ZH = {
    "source": "来源",
    "fg": "报送工厂",
    "supplier": "供应商",
    "community": "Community",
    "code": "工厂编号",
    "date": "日期",
    "gate": "检验环节",
    "inspection": "检验方",
    "row": "行号",
    "file": "文件",
    "sheet": "工作表",
    "model": "Model",
    "cc": "CC",
    "name": "品名",
    "process": "工序",
    "record": "报告编号",
    "po": "采购订单",
    "workorder": "工单",
    "batch": "批次",
    "component_po": "物料订单",
    "trace": "追溯编号",
    "source_rows": "源行号",
    "rework": "返工数",
    "defects": "疵点数",
    "inspected": "检验量",
    "defect": "疵点",
    "decision": "原始判定",
    "material": "物料供应商",
    "result": "判定",
    "lot_qty": "数量",
    "unit": "单位",
    "Rows": "记录数",
    "formats": "采集方式",
    "mapping": "判定映射",
    "provided": "已提交",
    "product": "产品",
    "inspector": "检验员代号",
    "spec": "规格",
    "line": "产线",
    "po_qty": "订单数量",
    "laboratory": "实验室",
    "date_text": "原始日期",
    "vendor_model": "工厂型号",
    "planned": "计划抽样量",
    "po_lines": "订单行数",
    "source_row": "原表行号",
    "order_text": "原始订单",
    "status": "状态",
    "recheck": "复验",
    "stage": "阶段",
    "item": "项目",
    "machine": "设备",
    "upper": "上限",
    "lower": "下限",
    "lab": "实验室",
    "station": "工位",
    "critical": "致命",
    "major": "严重",
    "minor": "轻微",
    "sampling": "抽样",
    "standard": "标准",
    "color": "颜色",
    "inspected_batches": "检验批数",
    "failed_batches": "不合格批数",
    "defect_code": "疵点代码",
    "note": "备注",
    "reason": "主要问题",
    "check": "订单 / 报告",
    "finding": "检验结果",
    "identity": "CC / Model",
    "raw": "原始行判定",
}


def name(k, t):
    return t(
        ZH.get(k, k),
        {
            "fg": "Site",
            "po": "PO",
            "identity": "CC / Model",
            "check": "PO / Report",
            "cc": "CC",
            "raw": "Order row result",
        }.get(k, k.replace("_", " ").capitalize()),
    )


def label(gate, t):
    return {
        "DKL FQC": t("迪卡侬 FQC", "Decathlon FQC"),
        "Factory FQC": t("工厂 FQC", "Factory FQC"),
        "Lab": t("实验室", "Lab"),
        "Machine": t("设备", "Machine"),
    }.get(gate, gate)


def txt(value):
    if pd.isna(value) or str(value).strip() == "":
        return "—"
    if isinstance(value, float):
        return f"{value:,.3f}".rstrip("0").rstrip(".")
    return str(value)


def line_table(rows, columns, t):
    def cell(k, v):
        text = escape(txt(v))
        css = " bad" if k in ("result", "finding") and text == "FAIL" else ""
        return f'<span class="nd-cell{css}" title="{text}">{text}</span>'

    lines = ['<div class="nd-grid nd-head">' + "".join(cell(k, name(k, t)) for k in columns) + "</div>"]
    for _, row in rows.iterrows():
        head = "".join(cell(k, row.get(k)) for k in columns)
        facts = "".join(
            f"<div><span>{escape(name(k, t))}</span><b>{escape(txt(v))}</b></div>"
            for k, v in row.items()
            if k not in ("finding", "identity", "check", "product", "role", "dpp") and txt(v) != "—"
        )
        lines.append(
            f'<details><summary class="nd-grid">{head}</summary><div class="nd-facts">{facts}</div></details>'
        )
    st.html('<div class="nd-table">' + "".join(lines) + "</div>")


def pages(d, t, key, cols, primary=False):
    if d.empty:
        st.info(t("没有匹配记录。", "No matching records."))
        return
    page_size = 8
    total = (len(d) + page_size - 1) // page_size
    info, page, export = st.columns([3, 1.5, 1.4], vertical_alignment="center")
    info.markdown(t(f"**{len(d):,} 条记录**", f"**{len(d):,} records**"))
    n = 1
    if total > 1:
        n = page.number_input(
            t(f"页码 · 共 {total:,} 页", f"Page of {total:,}"),
            min_value=1,
            max_value=total,
            key=f"nd_page_{key}_{len(d)}_{d.index[0]}",
            label_visibility="collapsed",
        )
    chunk = d.iloc[(n - 1) * page_size : n * page_size]
    if primary:
        chunk = data.full_rows(chunk.index)
        chunk["gate"] = d.loc[chunk.index, "gate"].map(lambda x: label(x, t))
        chunk["check"] = chunk[list(data.DETAIL_KEYS)].replace("", None).bfill(axis=1).iloc[:, 0]
        chunk["identity"] = chunk.model.mask(chunk.model.eq(""), chunk.cc)
        chunk["finding"] = chunk.result.mask(chunk.result.eq(""), chunk.decision)
        production = chunk.source.eq("PQC")
        chunk.loc[production, "finding"] = (
            chunk.loc[production, "defect"]
            .replace("", None)
            .fillna(
                chunk.loc[production, "defects"].map(
                    lambda v: t(f"{txt(v)} 个疵点", f"{txt(v)} points") if pd.notna(v) else "—"
                )
            )
        )
    line_table(chunk, cols, t)
    # Large exports are prepared on demand; visible rows always keep their source links.
    if len(d) > 3000 and not export.toggle(t("准备导出", "Prepare CSV"), key="nd_csv_ready_" + key):
        return
    export.download_button(
        t("导出 CSV", "Export CSV"),
        data.csv_bytes(d, primary=primary),
        file_name="NEA_" + key + ".csv",
        mime="text/csv",
        key="nd_csv_" + key,
        on_click="ignore",
    )


def data_map(f, t):
    meta = data.manifest()
    choices = {
        "sites": t("供应商清单", "Supplier register"),
        "orders": t("验货报告与订单", "Inspection orders"),
        "stock": t("物料出入库", "Material movements"),
        "lot": t("PQC 合并前明细", "PQC lot details"),
        "scope": t("待确认 FQC", "FQC under review"),
        "sample": t("样例", "Samples"),
        "dates": t("待核日期", "Dates under review"),
    }
    cnt = {"sites": len(meta["register"]), **meta["support"], "dates": meta["observations"] - len(f)}
    files = len(meta["files"])
    st.markdown(
        t(
            f"**NEA · {files} 份文件 · {len(f):,} 条检验记录**",
            f"**NEA · {files} files · {len(f):,} inspections**",
        )
    )
    a, b = st.columns(2)
    key = a.selectbox(
        t("全量快照", "Full snapshot") + " · " + meta["as_of"],
        list(choices),
        key="nd_source",
        format_func=lambda k: f"{choices[k]} · {cnt[k]:,}",
    )
    term = b.text_input(t("搜索原表", "Search sources"), key="nd_term_" + key)
    if not cnt[key]:
        return
    if key == "sites":
        d = data.directory(meta, f, t)
    else:
        d = data.appendix(key, meta["as_of"])
    if key == "orders":
        # Source SOP leaves outcomes blank on some PO lines. Show the report
        # outcome for navigation, never count this expanded list as inspections.
        results = (
            f.loc[f.gate.isin(["Factory FQC", "DKL FQC"]) & f.fg.eq("XINGXING")].set_index("record").decision
        )
        d = d.rename(columns={"decision": "raw"}).assign(decision=d.record.map(results))
    cols = {
        "sites": ["supplier", "community", "Rows", t("接入情况", "Import")],
        "orders": ["record", "po", "model", "decision"],
        "stock": ["date", "process", "name", "lot_qty"],
        "lot": ["date", "process", "defect", "defects"],
        "scope": ["fg", "sheet", "model", "inspected"],
        "sample": ["fg", "source", "model", "row"],
        "dates": ["fg", "date", "source", "row"],
    }[key]
    pages(data.search(d, term, list(d)), t, key, cols)


def evidence(f, t):
    with st.expander(t(f"检验明细 · {len(f):,} 条", f"Inspections · {len(f):,}")):
        a, b = st.columns([1, 2])
        chosen = a.selectbox(
            t("检验环节", "Stage"),
            ["", *sorted(f.gate.unique())],
            format_func=lambda k: label(k, t) if k else t("全部", "All"),
            key="nd_detail_gate",
        )
        query = b.text_input(
            t("订单、工单、批次或报告编号", "Order, work order, lot or report"), key="nd_detail_find"
        )
        d = f[f.gate.eq(chosen)] if chosen else f
        d = data.search(d, query, (*data.DETAIL_KEYS, "fg", "material", "model", "cc", "defect", "process"))
        d = d.sort_values("date", ascending=False, kind="stable")
        pages(d, t, "inspection", ["gate", "identity", "check", "finding"], primary=True)


def card(group, stat, t):
    gate = stat["gate"]
    pct = stat["rate"]
    value = f"{pct:.2%}" if pct is not None else "—"
    if gate == "PQC":
        title = t("PQC 疵点率", "PQC defect rate")
        help_text = t(
            "按同条记录配对的疵点数合计 ÷ 对应检验量合计。缺少分母的记录仅保留明细。",
            "Defect points divided by inspected quantity on matched rows. Unpaired rows are kept for review.",
        )
        note = t(f"检验量 {txt(stat['den'])}", f"Inspected {txt(stat['den'])}")
        if pct is None and not group.defects.notna().any():
            note = t(
                f"检验量 {txt(group.inspected.sum(min_count=1))}",
                f"Inspected {txt(group.inspected.sum(min_count=1))}",
            )
        elif pct is None:
            note = t(
                f"疵点数 {txt(group.defects.sum(min_count=1))}",
                f"Points {txt(group.defects.sum(min_count=1))}",
            )
    else:
        title = label(gate, t) + t(" 通过率", " pass rate")
        help_text = t(
            "通过记录数 ÷ 有效判定数。验货按报告去重，保留 DERO 和单列复检记录，不计入通过或失败。",
            "Passes divided by valid decisions. Count each inspection report once. DERO and explicit rechecks are excluded.",
        )
        note = t(f"{stat['valid']:,} 条有效判定", f"{stat['valid']:,} decisions")
    return {"label": title, "value": value, "note": note, "definition": help_text, "level": "medium"}


def chart_panel(groups, t, plot):
    st.subheader(t("质量分析", "Quality Analysis"))
    gate = st.segmented_control(
        t("质量环节", "Quality stage"),
        list(groups),
        default=next(iter(groups)),
        key="nd_gate",
        format_func=lambda k: label(k, t),
        label_visibility="collapsed",
    )
    if gate not in groups:
        gate = next(iter(groups))
    d = groups[gate]
    trend = data.weekly(d, gate)
    pareto = data.defects(d)
    left, right = st.columns(2, gap="medium")
    with left:
        st.markdown(
            t("**每周疵点率**", "**Weekly defect rate**")
            if gate == "PQC"
            else t("**每周通过率**", "**Weekly pass rate**")
        )
        if trend.empty or not trend.rate.notna().any():
            st.info(t("当前范围缺少有效日期或分母。", "No dated observations with a valid denominator."))
        else:
            fig = go.Figure(
                go.Scatter(
                    x=trend.index,
                    y=trend.rate,
                    mode="lines+markers",
                    name=label(gate, t),
                    line={"color": "#2855c5"},
                    connectgaps=False,
                )
            )
            style_quality_trend(
                fig,
                height=286,
                weekly=True,
                is_rate=True,
                y_label=t("疵点率", "Defect rate") if gate == "PQC" else t("通过率", "Pass rate"),
                x_label=t("周", "Week"),
            )
            plot(fig, key="nea_week_" + gate, config={"displayModeBar": False})
    with right:
        st.markdown(t("**疵点 Pareto**", "**Defect Pareto**"))
        if pareto.empty:
            st.info(t("当前环节没有可归类的异常描述。", "No recorded defect descriptions at this stage."))
        else:
            top = pareto.head(10)
            fig = build_quality_pareto(
                top,
                name_col="defect",
                qty_col="count",
                cumulative_col="share",
                height=286,
                quantity_label=t("异常记录", "Flagged records"),
                cumulative_label=t("累计占比", "Cumulative share"),
                issue_label=t("疵点", "Defect"),
            )
            plot(fig, key="nea_defects_" + gate, config={"displayModeBar": False})
            st.html(quality_pareto_rows_html(top, name_col="defect", qty_col="count"))


def risk_panel(f, t, plot):
    options = [k for k in ("model", "cc") if f[k].ne("").any()]
    if not options:
        return
    profile = tu_cluster_profile(st.session_state) if set(f.community.unique()) == {"TU"} else None
    with st.container(border=True, key="nea_product_risk"):
        left, right = st.columns([3, 1], vertical_alignment="center")
        left.subheader(
            t("产品风险分布", "Product risk distribution")
            if profile
            else t("产品异常分布", "Product exceptions")
        )
        grain = right.segmented_control(
            t("分析维度", "Group by"),
            options,
            default=options[0],
            key="nd_risk_grain",
            format_func=lambda k: "CC" if k == "cc" else "Model",
            label_visibility="collapsed",
        )
        if grain not in options:
            grain = options[0]
        signals = data.product_signals(f, grain, profile)
        if profile and signals.lower.notna().any():
            field = "lower"
            detail = t("已知风险贡献", "Known risk contribution")
        elif signals.rejected.gt(0).any():
            field = "rejected"
            detail = t("未通过记录", "Failed inspections")
            signals = signals.sort_values(field, ascending=False)
        else:
            field = "source_points"
            detail = t("PQC 疵点数", "PQC defect points")
            signals = signals.sort_values(field, ascending=False)
        visible = signals[signals[field].gt(0)].head(10).copy()
        if visible.empty:
            st.info(t("当前筛选下没有可排序的异常。", "No rankable signals in this selection."))
        else:
            visible["id"] = visible[grain].astype(str)
            if f.fg.nunique() > 1:
                visible["id"] = visible["id"] + " · " + visible.fg.astype(str)
            if grain == "cc":
                visible["share"] = visible[field].cumsum() / signals[field].sum()
                fig = build_quality_pareto(
                    visible,
                    name_col="id",
                    qty_col=field,
                    cumulative_col="share",
                    height=300,
                    quantity_label=detail,
                    cumulative_label=t("累计占比", "Cumulative share"),
                    issue_label="CC",
                    x_label="CC",
                    value_format=",.1f" if field == "lower" else ",.0f",
                )
                fig.update_xaxes(
                    tickmode="array",
                    tickvals=[str(i + 1) for i in range(len(visible))],
                    ticktext=visible.cc.tolist(),
                    automargin=True,
                )
            else:
                if field == "lower":
                    visible["hint"] = visible.apply(
                        lambda x: t(
                            f"总分区间 {x.lower:.1f}–{x.upper:.1f} · 已知权重 {x.known:g}%",
                            f"Score range {x.lower:.1f}–{x.upper:.1f} · Known weight {x.known:g}%",
                        ),
                        axis=1,
                    )
                else:
                    visible["hint"] = visible["id"]
                fig = go.Figure(
                    go.Bar(
                        x=visible[field],
                        y=visible.id,
                        orientation="h",
                        name=detail,
                        marker_color="#2855c5",
                        text=visible[field].round(1),
                        textposition="outside",
                        cliponaxis=False,
                        customdata=visible.hint,
                        hovertemplate="%{y}<br>" + detail + " %{x:.1f}<br>%{customdata}<extra></extra>",
                    )
                )
                fig.update_layout(
                    height=105 + len(visible) * 29,
                    margin={"l": 5, "r": 35, "t": 8, "b": 16},
                    plot_bgcolor="white",
                    paper_bgcolor="white",
                    font={"color": "#304564", "size": 13},
                    showlegend=False,
                    bargap=0.4,
                )
                fig.update_yaxes(autorange="reversed", type="category")
                fig.update_xaxes(
                    title=detail, range=[0, float(visible[field].max()) * 1.15], gridcolor="#eaf0f7"
                )
            plot(fig, key="nea_distribution_" + grain, config={"displayModeBar": False})
        with st.expander(t("查看全部产品与计算依据", "All products and calculation details")):
            if profile:
                st.write(
                    t(
                        "仅展示 TU 规则下已知的 PQC、AQL 贡献。缺失项保留为未知，不补权。",
                        "Only known PQC and AQL contributions under the TU policy. Missing inputs retain their weight as unknown.",
                    )
                )
            export = signals.rename(
                columns={
                    "fg": "Factory",
                    "lower": "Known contribution",
                    "upper": "Upper bound",
                    "known": "Known weight %",
                    "qty": "Inspected",
                    "dpu": "PQC DPU",
                    "points": "PQC points with denominator",
                    "source_points": "All PQC points",
                    "fail_rate": "AQL failure rate",
                    "rejected": "Failed inspections",
                }
            )
            st.download_button(
                t("导出产品明细", "Export product details"),
                data.csv_bytes(export),
                "NEA_products.csv",
                mime="text/csv",
                key="nd_export_products",
                on_click="ignore",
            )


SOURCE_TABLE_CSS = """
/* Source rows and inspection details inside the existing quality dashboard. */
.nd-table {color:#182f55;background:white;border:1px solid #e0e7f2;border-radius:10px;overflow:hidden}
.nd-grid {display:grid;grid-template-columns:1.05fr 1fr 1.4fr 1fr;align-items:center;gap:12px;min-height:44px;padding:9px 16px;font-size:15px;line-height:1.45}
.nd-head {background:#f5f8fc;font-weight:600;color:#415574}
.nd-cell {text-overflow:ellipsis;white-space:nowrap;overflow:hidden}
.nd-table details,.nd-table .nd-grid+.nd-grid {border-top:1px solid #e9eef6}
.nd-table summary {list-style:none;cursor:pointer;position:relative;padding-right:34px}
.nd-table summary::-webkit-details-marker {display:none}
.nd-table summary::after {content:"›";position:absolute;right:15px;color:#5071a8;font-size:18px}
.nd-table details[open] summary::after {transform:rotate(90deg)}
.nd-table details[open] summary,.nd-table summary:hover {background:#f0f5ff}
.nd-cell.bad {color:#b7382f;font-weight:650}
.nd-facts {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(190px,100%),1fr));padding:16px;gap:12px}
.nd-facts b,.nd-facts span {font-size:14px;line-height:1.5;display:block;overflow-wrap:anywhere}
.nd-facts span {color:#536885}
@media(max-width:660px){.nd-grid{grid-template-columns:1fr 1fr;gap:5px 12px;font-size:14px;padding:10px}.nd-grid.nd-head{display:none}}
"""


def render_sources(f, selected, t):
    """Extra source-level controls stay in the original Data Map popover."""
    st.html("<style>" + SOURCE_TABLE_CSS + "</style>")
    if not selected.empty:
        evidence(selected, t)
        with st.expander(t("产品明细", "Product details")):
            risk_panel(selected, t, st.plotly_chart)
        with st.expander(t("分环节检验明细", "Inspection detail by stage")):
            chart_panel(stage_groups(selected), t, st.plotly_chart)
    data_map(f, t)


def stage_groups(f):
    return {k: f[f.gate.eq(k)] for k in data.STAGES if f.gate.eq(k).any()}


def gate_sources(f):
    """Supply the dashboard's IQC / PQC / FQC columns with paired daily observations."""
    d = f.loc[f.source.isin(["IQC", "PQC", "AQL"]) & f.date.notna()]
    stage = d.source.replace("AQL", "FQC")
    pqc = stage.eq("PQC")
    valid = (pqc & d.inspected.gt(0) & d.defects.ge(0)) | (~pqc & d.fail.notna())
    summary = pd.DataFrame({
        "stage": stage, "supplier": d.fg, "date": d.date,
        "defect_qty": d.defects.where(pqc, d.fail).where(valid, 0.),
        "po_qty": d.inspected.where(pqc, 1.).where(valid, 0.),
    })
    # Unknown pairs contribute no exposure, including when the whole week is unknown.
    keys = ["stage", "supplier", "date"]
    summary = summary.groupby(keys, as_index=False, sort=False).sum().assign(rework_available=False)
    named = ~d.defect.isin(["", "0", "无", "-"])
    flagged = d.fail.eq(1) | d.defects.gt(0) | d.rework.gt(0)
    pareto = d.loc[named & flagged, ["date", "fg", "defect"]].rename(
        columns={"fg": "supplier", "defect": "defect_name"}
    )
    pareto["stage"] = stage.loc[pareto.index]
    pareto = pareto.groupby(keys + ["defect_name"], sort=False).size().reset_index(name="defect_qty")
    return summary, pareto.assign(category_type="defect")


def cc_review(f, profile):
    scores = data.product_signals(f, "cc", profile)
    if profile:
        scores = scores.loc[scores.lower.gt(0)].copy()
    else:
        scores = scores.loc[scores.rejected.gt(0)].copy()
    scores["risk_score"] = scores.lower if profile else None
    scores["native_cc"] = scores.cc
    if f.fg.nunique() > 1:
        scores["cc"] = scores.cc + " · " + scores.fg
    scores.attrs.update(poc=bool(profile), poc_pending=bool(profile))
    products, actions = [], []
    for row in scores.head(5).itertuples():
        rows = f.loc[f.fg.eq(row.fg) & f.cc.eq(row.native_cc)]
        names = data.defects(rows)
        inspections = rows[rows.source.eq("AQL")]
        latest = inspections.date.max()
        products.append({
            "cc": row.cc, "supplier": row.fg,
            "model": " / ".join(sorted(set(rows.model) - {""})),
            "defects": row.points, "inspected": row.qty,
            "top_defect": names.defect.iloc[0] if not names.empty else "—",
            "risk_score": None, "risk_lower": getattr(row, "lower", None),
            "risk_upper": getattr(row, "upper", None), "failed_inspections": row.rejected,
        })
        actions.append({
            "cc": row.cc, "fqc_records": len(inspections) or None,
            "latest_fqc_date": latest.date().isoformat() if pd.notna(latest) else None,
        })
    return scores, products, actions


def render(f, scope, t, cards_ui, risk_ui, gate_ui, ai, with_zx):
    from tu_risk_poc_ui import CSS
    from tu_risk_reference import render_tu_scoring_reference

    st.session_state["_active_ai_community"] = "NEA"
    if f.empty:
        st.info(t("当前工厂、产品和日期范围没有匹配的检验记录。", "No inspection records for this selection."))
        return
    names = sorted(f.fg.unique())
    communities = sorted(f.community.unique())
    heading = communities[0] if len(communities) == 1 else "NEA"
    heading_text = {"TU": "TU · Textile Unit", "Unassigned": t("未分组", "Unassigned")}.get(heading, heading)
    st.markdown(f'<div class="quality-community-heading">{escape(heading_text)}</div>', unsafe_allow_html=True)
    if len(names) == 1:
        code = next((r["code"] for r in data.manifest()["register"] if r["supplier"] == names[0]), "")
        site = names[0].split(" (")[0]
        st.caption(t(f"{site}（{code}）", f"{site} ({code})") if code else site)
    else:
        st.caption(t(f"{len(names)} 家工厂", f"{len(names)} factories"))
    groups = stage_groups(f)
    stats = [data.stats(d, k) for k, d in groups.items()]
    cards = [card(groups[s["gate"]], s, t) for s in stats]
    st.subheader("Problem Card")
    cards_ui(cards, variant="zx-top")

    profile = tu_cluster_profile(st.session_state) if communities == ["TU"] else None
    if not with_zx:
        st.markdown("<style>" + CSS + "</style>", unsafe_allow_html=True)
    with st.container(key="nea_distribution_panel" if with_zx else "tu_poc_distribution_panel"):
        st.subheader(t("产品风险分布", "Product Risk Distribution"))
        st.info(t("当前范围没有同时可计算两轴的记录，保留空图。", "No records with both scores; the plot remains empty."))
        if profile and not with_zx:
            render_tu_scoring_reference(t, profile)

    scores, products, actions = cc_review(f, profile)
    risk_ui(scores, "NEA")
    summary, pareto = gate_sources(f)
    gate_ui(summary, pareto, names, scope.start, scope.end, analysis_kind="NEA")
    selected = {**scope.facts(), "communities": communities}
    pack = {
        "inspections": stats, "ps_actions": actions, "aql_recommendations": [],
        "product_risks": products, "risk_poc": bool(profile),
        "coverage": "No customer returns, NQC, IV or Strategy feed. TU score bounds reflect only known weights. Elsewhere prioritize observed failures.",
    }
    st.session_state["_quality_chat_gate_metrics"]["NEA"] = stats
    ai("NEA", {
        "community": "NEA", "scope": selected, "report_pack": pack, "source_rows": len(f),
        "quality_analysis_scope": selected,
        "quality_cc_mapping": {
            k: {"source_rows": len(v), "records_with_cc": int(v.cc.ne("").sum())}
            for k, v in groups.items()
        },
    }, cards, scores)
