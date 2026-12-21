"""Compact, keyboard-accessible risk lists for both reporting routes."""

from html import escape
from math import ceil

import pandas as pd
import streamlit as st

PAGE_SIZE = 10


def list_tools(t, kind):
    """Mount the view controls before filtering so every control fits one toolbar."""
    with st.container(key="rp_list_tools"):
        title, view, status, menu = st.columns([3.2, 2.5, 1.7, 1.12], gap="small", vertical_alignment="center")
    count = sum(bool(v) for k, v in st.session_state.items() if k.startswith("rp_filter_"))
    with menu:
        label = t("筛选", "Filter") + (f" {count}" if count else "")
        with st.popover(label, icon=":material/tune:", use_container_width=True):
            fields, options = st.tabs([t("筛选", "Filter"), t("排序与导出", "Sort & export")])
            with options:
                labels = {
                    "default": t("高风险优先", "High risk first"),
                    "Score": t("风险分", "Score"),
                    "Confidence": t("置信度", "Confidence"),
                    "Risk": t("状态", "Status"),
                    "supplier": t("供应商", "Supplier"),
                    "product": t("产品", "Product"),
                    "Top source": t("主要异常", "Top alert"),
                    "Top defect": t("主要疵点", "Top defect"),
                    "Signals": t("异常组数", "Abnormal groups"),
                    "Suppliers": t("工厂数", "Suppliers"),
                }
                specific = (
                    ["supplier", "Top source", "Signals"]
                    if kind == "Supplier"
                    else ["product", "Top defect", "Suppliers"]
                )
                order = st.selectbox(
                    t("排序依据", "Sort by"),
                    ["default", "Score", "Confidence", "Risk", *specific],
                    format_func=labels.get,
                    key="rp_order_" + kind,
                )
                up = st.checkbox(t("升序", "Ascending"), key="rp_asc_" + kind, disabled=order == "default")
                export = st.empty()
    return title, view, status, fields, order, up, export


def list_title(slot, t, kind, total, high):
    name = t("供应商风险", "Supplier risk") if kind == "Supplier" else t("产品风险", "Product risk")
    summary = t(f"高风险 {high:,} / {total:,}", f"{high:,} / {total:,} high risk")
    slot.html(
        f'<div class="rp-ranktitle"><strong>{name}</strong><span class="{"alert" if high else ""}">{summary}</span></div>'
    )


def row_markup(t, kind, row, number, cell_id):
    supplier = kind == "Supplier"
    identity = str(row.supplier if supplier else row["product"])
    label = escape(identity)
    status = escape(str(row.Risk))
    source = row["Top source"] if supplier else row["Top defect"]
    if supplier:
        source = {
            "Factory": t("生产", "Factory"),
            "Customer": t("客户", "Customer"),
            "Machine/Lab": t("设备 / 实验室", "Machine / lab"),
        }.get(source, source)
    source = escape(str(source or "—"))
    n = int(row.Signals if supplier else row.Suppliers)
    tone = "high" if row.High else "caution" if row.Validation or pd.isna(row.Score) else "muted"
    pct = max(0, min(100, float(row.Score))) if pd.notna(row.Score) else 0
    score = f"{row.Score:.1f}" if pd.notna(row.Score) else "—"
    conf = f"{row.Confidence:.1f}%" if pd.notna(row.Confidence) else "—"
    return (
        f'<div class="rp-grid rp-row {tone}" id="{cell_id}">'
        f'<span class="rp-pos">{number:02d}</span><strong class="rp-name">{label}</strong>'
        f'<span class="rp-score">{score}<i><b style="width:{pct:.1f}%"></b></i></span>'
        f'<span class="rp-state"><span>{status}</span></span>'
        f'<span class="rp-issue">{source}</span><span class="rp-num">{n}</span>'
        f'<span class="rp-confidence">{conf}</span><span class="rp-arrow" aria-hidden="true"></span></div>'
    )


def page_slice(d, page):
    pages = max(1, ceil(len(d) / PAGE_SIZE))
    page = max(1, min(pages, int(page)))
    start = (page - 1) * PAGE_SIZE
    return d.iloc[start : start + PAGE_SIZE], page, pages, start


def move_page(key, page):
    st.session_state[key] = page


def show_list(t, kind, d, index, order, up, mode, nature, go_to):
    supplier = kind == "Supplier"
    key = "rp_page_" + kind
    signature = (
        nature,
        mode,
        order,
        up,
        tuple(
            st.session_state.get("rp_filter_" + k, [])
            for k in (
                "community",
                "nature",
                "model",
                "cc",
                "supplier",
                "dpp",
                "source",
                "family",
                "process",
                "role",
            )
        ),
    )
    if st.session_state.get(key + "_view") != signature:
        st.session_state[key + "_view"] = signature
        st.session_state[key] = 1
    shown, page, pages, start = page_slice(d, st.session_state.get(key, 1))
    heads = [
        "#",
        t("供应商", "Supplier") if supplier else t("型号 / 零件", "Model / part"),
        t("风险分", "Risk score"),
        t("状态", "Status"),
        t("主要异常", "Main alert") if supplier else t("主要疵点", "Top defect"),
        t("异常组", "Groups") if supplier else t("工厂数", "Suppliers"),
        t("置信度", "Confidence"),
        "",
    ]
    sort_columns = [
        None,
        "supplier" if supplier else "product",
        "Score",
        "Risk",
        "Top source" if supplier else "Top defect",
        "Signals" if supplier else "Suppliers",
        "Confidence",
        None,
    ]
    if order in sort_columns:
        heads[sort_columns.index(order)] += " ↑" if up else " ↓"
    with st.container(key="rp_list"):
        st.html('<div class="rp-grid rp-head">' + "".join(f"<span>{item}</span>" for item in heads) + "</div>")
        for rank, (pos, row) in enumerate(shown.iterrows(), start=start + 1):
            entity = index[pos]
            cell_id = f"rp-{kind}-{pos}"
            with st.container(key="rpitem_" + cell_id):
                st.html(row_markup(t, kind, row, rank, cell_id))
                label = t(f"查看 {entity[-1]} 的证据", f"Evidence for {entity[-1]}")
                st.button(
                    label,
                    key="rp_open_" + cell_id,
                    use_container_width=True,
                    on_click=go_to,
                    args=("evidence", kind, entity),
                )
    if pages > 1:
        with st.container(key="rp_pages"):
            a, b, jump, end = st.columns([2.6, 1.1, 1.4, 1.1], vertical_alignment="center")
            a.markdown(
                t(
                    f"第 {start + 1:,}–{start + len(shown):,} 项，共 {len(d):,} 项",
                    f"{start + 1:,}–{start + len(shown):,} of {len(d):,}",
                )
            )
            b.button(
                t("上一页", "Previous"),
                disabled=page <= 1,
                key="rp_prev",
                on_click=move_page,
                args=(key, page - 1),
                use_container_width=True,
            )
            jump.selectbox(
                t("页码", "Page"),
                list(range(1, pages + 1)),
                key=key + "_jump_" + str(page),
                format_func=lambda n: f"{n} / {pages}",
                index=page - 1,
                label_visibility="collapsed",
                on_change=jump_to,
                args=(key, page),
            )
            end.button(
                t("下一页", "Next"),
                disabled=page >= pages,
                key="rp_next",
                on_click=move_page,
                args=(key, page + 1),
                use_container_width=True,
            )


def jump_to(key, page):
    st.session_state[key] = st.session_state[key + "_jump_" + str(page)]
