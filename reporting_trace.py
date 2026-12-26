"""Present traceable observations by party and model within the current filter scope."""

from collections import Counter
from html import escape

import pandas as pd
import streamlit as st

from reporting_analysis import linked_rows
from reporting_sources import TRACE

DETAIL_PAGE = 20
SEARCH_FIELDS = [*TRACE, "batch", "record", "trace"]
EXPORT_FIELDS = [
    "nature",
    "supplier",
    "model",
    "product",
    "source",
    "role",
    "date",
    "inspection",
    "result",
    "defect",
    "event",
    "po",
    "workorder",
    "component_po",
    "batch",
    "material",
    "fg",
    "trace",
    "record",
    "file",
    "sheet",
    "row",
]
SOURCES_ZH = {
    "Machine": "设备",
    "Lab": "实验室",
    "Customer": "客户反馈",
    "Component": "零部件反馈",
    "End QC": "终检",
    "Rework": "返工",
}
DEMO_DEFECTS = {
    "Open seam": "开缝",
    "Width variation": "幅宽偏差",
    "Uneven stitch": "针距不均",
    "Loose knit": "织纹松散",
    "Size variation": "尺寸偏差",
    "Size deviation": "尺寸偏差",
    "Low torque": "扭矩不足",
    "Coating": "涂层问题",
    "Surface mark": "表面印痕",
}


def defect_label(value, demo, t):
    if value in ("", "None", "0", "无", "-"):
        return "—"
    return t(DEMO_DEFECTS.get(value, value), value) if demo else value


def match_orders(d, query):
    if query:
        found = d[SEARCH_FIELDS].apply(lambda s: s.str.contains(query, case=False, regex=False, na=False))
        d = d[found.any(axis=1)]
    return d.sort_values(["event", "date"], ascending=False)


def short_date(value):
    return value.strftime("%Y-%m-%d") if pd.notna(value) else "—"


def choice_labels(d, t):
    # Keep row identifiers out of the picker unless they distinguish otherwise identical options.
    labels = {}
    for i, r in d.iterrows():
        order = next((r[k] for k in SEARCH_FIELDS if r[k]), "—")
        labels[i] = "  ·  ".join([order, t(SOURCES_ZH.get(r.source, r.source), r.source), short_date(r.date)])
    duplicates = Counter(labels.values())
    rows = {i: f"{v}  ·  #{d.at[i, 'row']}" if duplicates[v] > 1 else v for i, v in labels.items()}
    same = Counter(rows.values())
    return {i: f"{v}  ·  {d.at[i, 'sheet']} ({i})" if same[v] > 1 else v for i, v in rows.items()}


def groups(related):
    model = related.model.where(related.model.ne(""), related["product"])
    for key, data in related.groupby(["nature", "supplier", model.rename("item")], sort=True, dropna=False):
        issues = data.loc[data.event, "defect_family"].replace({"None": "", "—": ""})
        counts = issues[issues.ne("")].value_counts()
        top = counts.index[0] if len(counts) else ""
        yield key, data, top


def fields_html(fields):
    cells = "".join(f"<dt>{escape(k)}</dt><dd>{escape(str(v))}</dd>" for k, v in fields if str(v).strip())
    return f'<dl class="rp-facts">{cells}</dl>'


def record_facts(r, t):
    return fields_html(
        [
            (t("日期", "Date"), short_date(r.date)),
            (t("采购订单", "Purchase order"), r.po),
            (t("工单", "Work order"), r.workorder),
            (t("物料订单", "Component PO"), r.component_po),
            (t("批次", "Batch"), r.batch),
            (t("追溯号", "Trace ID"), r.trace),
            (t("记录编号", "Record ID"), r.record),
            (t("供应商", "Supplier"), r.supplier),
            (t("物料厂", "Material supplier"), r.material if r.material != r.supplier else ""),
            (t("收货方", "Receiver"), r.fg if r.fg != r.supplier else ""),
            (t("型号 / 零件", "Model / part"), r.model or r["product"] or r["name"]),
            (t("来源", "Source"), r.source),
            (t("角色", "Role"), r.role),
            (t("检验方", "Inspector"), r.inspection),
            (t("原始结论", "Result"), r.get("decision", "") or r.result),
            (t("原表行号", "Source rows"), r.get("source_rows", "")),
            (t("原始疵点", "Defect"), r.defect if r.defect != "None" else ""),
            (t("源文件", "File"), r.file),
            (t("工作表", "Sheet"), r.sheet),
            (t("源行号", "Row"), r.row),
        ]
    )


def summary_html(key, data, top, expanded, t, demo):
    nature, supplier, model = key
    stage = {"CPT": t("物料厂", "Material"), "FG": t("成品厂", "Finished")}.get(nature, nature or "—")
    alerts = int(data.event.sum())
    name = escape(supplier or "—")
    issue = escape(defect_label(top, demo, t))
    return (
        f'<div class="rp-party rp-tr-grid{" expanded" if expanded else ""}">'
        f"<span>{escape(stage)}</span><strong>{name}</strong><span>{escape(model or '—')}</span>"
        f'<span title="{issue}">{issue}</span>'
        f'<span><b class="{"flagged" if alerts else ""}">{alerts:,}</b> / {len(data):,}</span>'
        '<i aria-hidden="true"></i></div>'
    )


def record_html(r, selected, demo, t):
    source = escape(t(SOURCES_ZH.get(r.source, r.source), r.source))
    if r.inspection:
        source += " · " + escape(
            t({"Factory": "工厂", "Decathlon": "迪卡侬"}.get(r.inspection, r.inspection), r.inspection)
        )
    defect = escape(defect_label(r.defect, demo, t))
    # A defect or rework can be recorded even when the inspection passed.
    state = t("异常", "Alert") if r.event else t("无异常标记", "No alert")
    return (
        f'<details class="rp-observation{" origin" if selected else ""}"><summary>'
        f"<span>{source}</span><span>{short_date(r.date)}</span><span>{defect}</span>"
        f'<span class="{"flagged" if r.event else ""}">{state}</span>'
        f'<span>{escape(r.result or r.get("decision", "") or "—")}</span><i aria-hidden="true"></i></summary>{record_facts(r, t)}</details>'
    )


def show_records(data, pick, demo, t):
    data = data.sort_values(["event", "date", "row"], ascending=[False, False, True])
    if len(data) > DETAIL_PAGE:
        pages = (len(data) + DETAIL_PAGE - 1) // DETAIL_PAGE
        page = st.selectbox(
            t("明细页码", "Detail page"),
            range(pages),
            format_func=lambda i: t(f"第 {i + 1} / {pages} 页", f"Page {i + 1} / {pages}"),
            key="rp_observation_page",
            label_visibility="collapsed",
            width=160,
        )
        data = data.iloc[DETAIL_PAGE * page : DETAIL_PAGE * (page + 1)]
    headings = [
        t("来源", "Source"),
        t("日期", "Date"),
        t("疵点", "Defect"),
        t("异常标记", "Alert"),
        t("结论", "Result"),
    ]
    header = "".join(f"<span>{h}</span>" for h in headings)
    rows = "".join(record_html(r, i == pick, demo, t) for i, r in data.iterrows())
    st.html(f'<div class="rp-records"><div class="rp-record-head">{header}</div>{rows}</div>')


def toggle_group(key):
    st.session_state.rp_open_trace = None if st.session_state.get("rp_open_trace") == key else key
    st.session_state.pop("rp_observation_page", None)


def render(f, d, entity, t, csv_export):
    state = st.session_state
    demo = state.get("report_dataset", False)
    if state.get("rp_lookup_entity") != entity:
        for k in ("rp_find_trace", "rp_trace", "rp_search_page"):
            state.pop(k, None)
        state.rp_lookup_entity = entity
    with st.container(key="rp_lookup"):
        a, b, more = st.columns([3, 4.7, 1.65], gap="small", vertical_alignment="center")
        query = a.text_input(
            t("搜索单号或批次", "Find order or lot"),
            placeholder=t("订单、工单或批次", "Order, work order or lot"),
            icon=":material/search:",
            label_visibility="collapsed",
            key="rp_find_trace",
        ).strip()
        links = match_orders(d, query)
        if links.empty:
            b.info(t("没有匹配的记录。", "No matches."))
            return
        if state.get("rp_prev_query") != query:
            state.rp_prev_query = query
            state.pop("rp_search_page", None)
        if len(links) > 250:
            with a:
                p = st.number_input(
                    t("搜索页码", "Search page"), 1, (len(links) + 249) // 250, key="rp_search_page"
                )
            links = links.iloc[250 * (p - 1) : 250 * p]
        labels = choice_labels(links, t)
        if state.get("rp_trace") not in labels:
            state.rp_trace = next(iter(labels))
        pick = b.selectbox(
            t("追溯起点", "Trace from"),
            list(labels),
            key="rp_trace",
            format_func=labels.get,
            label_visibility="collapsed",
        )
        item = d.loc[pick]
        related = linked_rows(f, item)
        with more.popover(t("订单详情", "Order info"), use_container_width=True):
            st.html(record_facts(item, t))
            st.markdown(
                t(
                    "仅关联当前筛选范围内同一 Community 的记录。按供应商、工厂类型、型号与订单、工单或批次匹配，或按同一供应商或同一组上下游的物料订单匹配。缺失型号不阻断匹配。",
                    "Within the filtered community, match supplier, type and model by PO, work order or lot. Missing models are allowed. A component PO must share the supplier and type or both trading partners.",
                )
            )
    scope = (entity, pick, tuple(related.index))
    if state.get("rp_trace_scope") != scope:
        state.rp_trace_scope = scope
        state.pop("rp_open_trace", None)
        state.pop("rp_observation_page", None)
    with st.container(key="rp_linked"):
        totals, export = st.columns([4, 1], vertical_alignment="center")
        alerts = int(related.event.sum())
        title = t(f"关联记录 {len(related):,} 条", f"{len(related):,} linked records")
        label = t(f"{alerts:,} 条异常", f"{alerts:,} flagged")
        totals.html(
            f'<div class="rp-link-title">{title}<span class="{"flagged" if alerts else ""}">{label}</span></div>'
        )
        extra = [k for k in ("decision", "source_rows", "po_lines", "date_text") if k in related]
        out = related[EXPORT_FIELDS + extra]
        if demo:
            out = out.assign(Dataset="DEMO")
        export.download_button(
            t("导出明细", "Export"),
            csv_export(out),
            ("DEMO_" if demo else "") + "Quality_trace.csv",
            "text/csv",
            icon=":material/download:",
            key="rp_export_trace",
            on_click="ignore",
        )
        headers = [
            t("环节", "Stage"),
            t("供应商", "Supplier"),
            t("型号 / 零件", "Model / part"),
            t("主要疵点", "Top defect"),
            t("异常 / 总数", "Flagged / total"),
        ]
        st.html(
            '<div class="rp-tr-grid rp-tr-labels">'
            + "".join(f"<span>{label}</span>" for label in headers)
            + "</div>"
        )
        for num, (key, data, top) in enumerate(groups(related)):
            expanded = state.get("rp_open_trace") == key
            with st.container(key=f"rp_party_{num}"):
                st.html(summary_html(key, data, top, expanded, t, demo))
                _, supplier, model = key
                title = t("收起", "Hide") if expanded else t("展开", "Show")
                st.button(
                    f"{title} {supplier} · {model}",
                    key=f"rp_expand_{num}",
                    on_click=toggle_group,
                    args=(key,),
                    use_container_width=True,
                )
            if expanded:
                show_records(data, pick, demo, t)
