"""Bilingual, compact read-only Reporting views. Values and alerts come from the scoring engine."""

from html import escape
from io import BytesIO
from math import ceil
from numbers import Real

import numpy as np
import pandas as pd
import streamlit as st

import reporting_metrics as m
from reporting_trace import SOURCES_ZH, defect_label, fields_html

VIEWS_UI_VERSION = "nea-p2-v1"
GROUPS_ZH = {"Factory": "生产", "AQL": "AQL", "Customer": "客户", "Machine/Lab": "设备与实验室"}
METRICS_ZH = {
    "Defect %": "疵点率",
    "Rework %": "返工率",
    "AQL fail %": "AQL 不通过率",
    "AQL defect %": "AQL 疵点率",
    "Gap pp": "验货通过率差",
    "IQC %": "来料疵点率",
    "IQC exceptions": "来料异常记录",
    "NC qty": "不合格数",
    "NQC": "非质量成本",
    "Returns": "退货数",
    "Safety/legal": "安全或法规问题",
    "Shortage": "缺货",
    "Machine NG %": "设备不合格率",
    "Out of spec %": "超规格率",
    "Drift %": "漂移率",
    "Lab fail %": "实验室不通过率",
}
MODES_ZH = {
    "Absolute": "固定阈值",
    "Baseline + σ": "历史基线",
    "Community percentile": "群体分位数",
    "Weekly change": "周变化",
    "Severity": "严重性",
}
LABELS = {
    "source_rows": "原表行号",
    "date_text": "原始日期",
    "inspected_batches": "检验批数",
    "failed_batches": "不合格批数",
    "vendor_model": "供应商型号",
    "station": "工位",
    "item": "品名",
    "color": "颜色",
    "defect_code": "疵点代码",
    "standard": "标准",
    "stage": "阶段",
    "lab": "实验室",
    "po_lines": "订单行数",
    "planned": "计划抽样量",
    "critical": "致命",
    "major": "严重",
    "minor": "轻微",
    "recheck": "复检",
    "order_text": "原始订单",
    "source_row": "源行号",
    "code": "供应商编号",
    "api": "API",
    "provided": "已提供",
    "mapping": "结果映射",
    "formats": "收集方式",
    "source": "来源",
    "supplier": "供应商",
    "model": "型号",
    "product": "型号 / 零件",
    "name": "品名",
    "nature": "类型",
    "fg": "收货方",
    "material": "物料厂",
    "component_po": "物料订单",
    "po": "采购订单",
    "workorder": "工单",
    "defect": "疵点",
    "defects": "疵点数",
    "inspected": "检验数量",
    "result": "结论",
    "rework": "返工数",
    "date": "日期",
    "file": "源文件",
    "sheet": "工作表",
    "row": "行号",
    "role": "来源角色",
    "inspection": "检验方",
    "Source": "来源",
    "Field": "字段",
    "Rows": "记录数",
    "Mandatory %": "完整率",
    "Trace %": "追溯率",
    "Fresh %": "时效达标率",
    "Loss (pts)": "扣分",
    "Missing": "缺失数",
    "Confidence cost (pts)": "扣分",
    "Start": "开始日期",
    "End": "最近日期",
    "Days": "距今天数",
    "Dated": "有日期",
    "flag": "问题",
    "raw_date": "原始日期",
    "Factory": "工厂",
    "Decathlon": "迪卡侬",
    "Supplier": "供应商",
    "Inspector": "检验方",
    "Decisions": "判定数",
    "Pass %": "通过率",
    "Defect %": "疵点率",
    "process": "工序",
    "line": "产线",
    "Rate %": "疵点率",
    "Δ pp": "周变化",
    "Upper %": "预警上限",
    "Alert": "预警",
    "Severity": "问题",
    "nc": "不合格数",
    "nqc": "非质量成本",
    "decision": "处理",
    "returns": "退货数",
    "machine": "设备",
    "Batches": "批次数",
    "NG": "拦截批次",
    "Blocked %": "拦截率",
    "Review": "数据验证",
    "Source role": "来源角色",
    "Rule ID": "规则",
    "Score cap": "评分上限",
    "Signal": "客户信号",
    "Name": "品名",
    "Raw": "原始分",
    "Score": "风险分",
    "Confidence": "置信度",
    "Rule": "规则",
    "Version": "版本",
    "Factory pts": "生产贡献",
    "Customer pts": "客户贡献",
    "Machine/Lab pts": "设备与实验室贡献",
    "AQL pts": "AQL 贡献",
    "Action": "行动",
    "Owner": "负责人",
    "Due date": "截止日期",
    "Entity": "对象",
    "Status": "进度",
    "Overdue": "逾期",
    "Root cause": "根因",
    "Close condition": "关闭条件",
    "version": "版本",
    "owner": "负责人",
    "status": "状态",
    "start": "生效日期",
    "end": "到期日期",
    "scope": "适用范围",
    "KPI": "指标值",
    "Group share %": "来源贡献占比",
    "Traceability key": "追溯编号",
    "Required": "必填字段",
    "Group": "来源组",
    "Data period": "数据范围",
    "Pass": "通过",
    "defect_family": "疵点分类",
    "outside": "超规格",
    "drift": "漂移",
    "missing": "缺失项",
    "batch": "批次",
    "po_qty": "订单量",
    "timestamp": "时间",
    "record": "记录编号",
    "unit_cost": "单价",
    "category_candidate": "候选分类",
    "trace_ok": "可追溯",
    "fresh": "时效达标",
    "family": "产品系列",
    "trace": "追溯号",
    "spec": "规格",
    "measured": "测量值",
    "safety": "安全",
    "legal": "法规",
    "shortage": "缺货",
    "note": "备注",
    "inspector": "检验员",
    "unit": "单位",
    "lower": "下限",
    "upper": "上限",
    "lot_qty": "批量",
    "sampling": "抽样方案",
    "Dataset": "数据集",
    "cc": "CC",
    "dpp": "DPP",
    "id": "ID",
    "community": "Community",
    "Weight": "权重",
    "Dimension": "维度",
    "Level": "达成率",
}
VALUE_ZH = {
    **SOURCES_ZH,
    **GROUPS_ZH,
    "Decathlon": "迪卡侬",
    "Safety / legal": "安全或法规",
    "Shortage": "缺货",
    "NC": "不合格",
    "Pass": "通过",
    "Fail": "不通过",
    "Hold": "暂扣",
    "Release": "放行",
    "FG": "成品",
    "CPT": "物料",
    "Open": "待处理",
    "In progress": "进行中",
    "Verifying": "验证中",
    "Closed": "已关闭",
    "Overdue": "逾期",
    "Active": "生效",
    "Draft": "草稿",
    "Retired": "已停用",
    "Process": "生产过程",
    "Customer signal": "客户反馈",
    "Process only": "仅过程",
    "Stitching": "缝制",
    "Knitting": "针织",
    "Cutting": "裁剪",
    "Assembly": "组装",
    "Forming": "成型",
}
PAGE_SIZE = 8


def number(v, digits=3):
    if pd.isna(v):
        return "—"
    return f"{v:,.{digits}f}".rstrip("0").rstrip(".") if digits else f"{v:,.0f}"


def column(k, t):
    return t(LABELS.get(k, k), k.replace("_", " ").capitalize() if k.islower() else k)


def display(k, v, t, demo=False):
    if pd.isna(v) or v == "":
        return "—"
    if isinstance(v, (bool, np.bool_)):
        return t("是", "Yes") if v else t("否", "No")
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d %H:%M") if k == "timestamp" else v.strftime("%Y-%m-%d")
    if isinstance(v, Real):
        if k in ("Pass", "outside", "drift") and v in (0, 1):
            return t("是", "Yes") if v else t("否", "No")
        unit = (
            "%"
            if k in ("Level", "Weight", "Confidence", "Drift %") or k.endswith(" %")
            else " pp"
            if k == "Δ pp"
            else ""
        )
        return number(v) + unit
    if k in ("defect", "defect_family"):
        return defect_label(v, demo, t)
    if k == "Field":
        return column(v, t)
    if k in (
        "source",
        "Source",
        "inspection",
        "Factory",
        "Decathlon",
        "Inspector",
        "Severity",
        "Status",
        "status",
        "role",
        "Group",
        "nature",
        "decision",
        "process",
        "Source role",
    ):
        return t(VALUE_ZH.get(v, v), v)
    return str(v)


def csv_export(data):
    # Keep the original field names and protect spreadsheet readers from formula-prefixed source text.
    # Stream chunks to one UTF-8 file, so exporting an entire inspection log
    # doesn't duplicate every column and then allocate a second full CSV.
    buf = BytesIO()
    buf.write(b"\xef\xbb\xbf")
    for start in range(0, max(len(data), 1), 8192):
        out = data.iloc[start : start + 8192].copy()
        for col in out.select_dtypes(include=["object", "string"]):
            v = out[col]
            mask = v.astype("string").str.match(r"^\s*[=+@-]", na=False)
            if mask.any():
                out.loc[mask, col] = "'" + v[mask].astype(str)
        out.to_csv(buf, index=False, header=start == 0, encoding="utf-8")
    return buf.getvalue()


def metric_value(metric, v, mode, t):
    if pd.isna(v):
        return "—"
    points = metric == "Gap pp" or (metric.endswith(" %") and mode == "Weekly change")
    unit = t(" 个百分点", " pp") if points else "%" if metric.endswith(" %") else ""
    return number(v) + unit


def metric_rows(group, basis, limits, hits, c, t):
    keys = [k for k, (g, _) in m.METRICS.items() if g == group]
    keys.sort(key=lambda k: (not hits[k], pd.isna(basis[k]) or pd.isna(limits[k])))
    headings = [t("指标", "Metric"), t("实际值", "Actual"), t("触发条件", "Trigger")]
    rows = ['<div class="rv-measure rv-label">' + "".join(f"<span>{x}</span>" for x in headings) + "</div>"]
    for k in keys:
        rule = c["rules"][k]
        mode = rule["mode"]
        op = "≥" if rule["operator"] == ">=" else ">"
        title = t(METRICS_ZH[k], k.removesuffix(" %").removesuffix(" pp"))
        if mode not in ("Absolute", "Severity"):
            title += " · " + t(MODES_ZH[mode], mode)
        v, limit = basis[k], limits[k]
        actual = metric_value(k, v, mode, t)
        trigger = f"{op} {metric_value(k, limit, mode, t)}" if pd.notna(limit) else "—"
        if pd.notna(v) and pd.notna(limit) and v != limit and number(v) == number(limit):
            # Do not make a near miss look like an equality at the displayed precision.
            actual = actual.replace(number(v), str(float(v)))
            trigger = trigger.replace(number(limit), str(float(limit)))
        flag = ' class="rv-hot"' if hits[k] else ""
        rows.append(
            f'<div class="rv-measure"><span>{escape(title)}</span><strong{flag}>{escape(actual)}</strong>'
            f"<span>{escape(trigger)}</span></div>"
        )
    return "".join(rows)


def score_html(row, kind, basis, limits, hits, c, t):
    """One disclosure per source. Never infer a rule hit from rounded values."""
    out = ['<div class="rv-canvas rv-score">']
    titles = [t("风险来源", "Source"), t("贡献分", "Points"), t("异常指标", "Alerts")]
    out.append('<div class="rv-source rv-label">' + "".join(f"<span>{v}</span>" for v in titles) + "</div>")
    factor = row.Confidence / 100 if kind == "Supplier" else 1
    for group, weight in zip(m.GROUPS, c["weights"][kind]):
        keys = [k for k, (g, _) in m.METRICS.items() if g == group]
        alerts = int(hits[keys].sum())
        points = row[group + " pts"]
        share = 100 * points / row.Raw if row.Raw > 0 else np.nan
        width = share if pd.notna(share) else 0
        tone = "rv-hot" if alerts else ""
        n = t(f"{alerts} 项", str(alerts)) if pd.notna(points) else t("无数据", "No data")
        facts = [
            (t("来源分", "Risk"), number(row[group], 2)),
            (t("权重", "Weight"), f"{weight:g}%"),
            (t("加权分", "Weighted points"), number(points, 2)),
            (t("占比", "Share"), f"{share:.1f}%" if pd.notna(share) else "—"),
        ]
        out.append(
            '<details class="rv-item"><summary class="rv-source">'
            f"<strong>{t(GROUPS_ZH[group], group)}</strong>"
            f'<span class="rv-points"><i><b style="width:{width:.2f}%"></b></i>{number(points * factor, 2)}</span>'
            f'<span class="{tone}">{n}</span><i class="rv-arrow" aria-hidden="true"></i></summary>'
            f'<div class="rv-panel">{metric_rows(group, basis, limits, hits, c, t)}'
            '<div class="rv-formula">'
            + "".join(f"<span>{k} <b>{v}</b></span>" for k, v in facts)
            + "</div></div></details>"
        )
    return "".join(out) + "</div>"


def grid_line(t, row, cols, demo, head=False):
    cells = []
    for k in cols:
        v = column(k, t) if head else display(k, row[k], t, demo)
        hot = not head and (
            (k == "Rate %" and row.get("Alert", False))
            or (
                k in ("Factory", "Decathlon", "result")
                and row[k] in ("Fail", "FAIL", "NG", "NO", "NOK", "KO", "不合格")
            )
            or (k == "Severity" and row[k] in ("Safety / legal", "Shortage"))
            or (k == "Due date" and row.get("Overdue", False))
        )
        style = "rv-hot" if hot else ""
        hint = v
        body = escape(v)
        if not head and k == "Due date":
            prefix = t("逾期 ", "Late ") if hot else ""
            hint = prefix + v
            body = f"{escape(prefix)}<time>{body}</time>"
        if k == "Entity" and not head and row.get("CC", "—") != "—":
            hint += f" · CC {row.CC}"
        cells.append(f'<span class="{style}" title="{escape(hint)}">{body}</span>')
    return "".join(cells)


def evidence_fields(row, t, demo):
    buckets = [
        (
            t("订单与产品", "Order and product"),
            "supplier model name nature fg material component_po po workorder batch trace product cc family",
        ),
        (
            t("检验与处置", "Inspection and decision"),
            "source date inspection inspector process line inspected defects rework result defect nc nqc returns decision safety legal shortage",
        ),
        (t("原始来源", "Source record"), "file sheet row record raw_date flag timestamp"),
        (
            t("评分与数据质量", "Scoring and quality"),
            [
                "Score",
                "Confidence",
                "Group",
                "Group share %",
                "Rule ID",
                "Version",
                "Data period",
                "missing",
                "Required",
                "trace_ok",
                "fresh",
            ],
        ),
    ]
    rest = list(row.index)
    body = []
    for label, keys in buckets + [(t("其他字段", "Other fields"), list(rest))]:
        fields = []
        for k in keys.split() if isinstance(keys, str) else keys:
            if k not in rest:
                continue
            rest.remove(k)
            v = display(k, row[k], t, demo)
            if k == "defect" and demo and v != "—" and v != row[k]:
                v += f" ({row[k]})"
            if v != "—":
                fields.append((column(k, t), v))
        if fields:
            body.append(
                f'<details class="rv-fieldset"><summary>{label}</summary>{fields_html(fields)}</details>'
            )
    return '<div class="rv-subfields">' + "".join(body) + "</div>"


def row_html(t, row, cols, demo=False, interactive=False):
    cells = grid_line(t, row, cols, demo)
    line = f'<div class="rv-line">{cells}<i class="rv-arrow" aria-hidden="true"></i></div>'
    if interactive:
        return line
    if "Traceability key" in row:
        return f'<details class="rv-item"><summary>{line}</summary>{evidence_fields(row, t, demo)}</details>'
    if len(row) == len(cols) and all(len(str(row[k])) <= 20 for k in cols):
        return line.replace('class="rv-line"', 'class="rv-line rv-simple"').replace(
            '<i class="rv-arrow" aria-hidden="true"></i>', ""
        )
    facts = []
    for key, raw in row.items():
        if key in ("key", "i") or (
            key in (cols[0], cols[2]) and len(str(raw)) <= 15 and key not in ("defect", "Action")
        ):
            continue
        value = display(key, raw, t, demo)
        if value != "—":
            facts.append((column(key, t), value))
    if not facts:
        facts = [(column(k, t), display(k, row[k], t, demo)) for k in cols]
    return f'<details class="rv-item"><summary>{line}</summary>{fields_html(facts)}</details>'


def records(data, t, key, title, cols, *, export_name=None, action=None):
    """Bound the number of rendered rows. Sort and download use the entire filtered result."""
    if data.empty:
        st.info(t("没有匹配记录。", "No matching records."))
        return
    demo = st.session_state.get("report_dataset", False)
    pages = ceil(len(data) / PAGE_SIZE)
    public = [k for k in data.columns if k not in ("i", "key")]
    with st.container(key="rp_records_" + key):
        with st.container(key="rp_recordbar_" + key):
            heading, page_col, menu = st.columns([5, 1.5, 1], vertical_alignment="center", gap="small")
            heading.html(f'<div class="rv-title">{escape(title)}<span>{len(data):,}</span></div>')
            with menu.popover(t("更多", "More")):
                sort = st.selectbox(
                    t("排序依据", "Sort by"),
                    [""] + public,
                    format_func=lambda k: column(k, t) if k else t("默认顺序", "Default order"),
                    key="rp_orderby_" + key,
                )
                up = st.checkbox(t("升序", "Ascending"), key="rp_ascending_" + key, disabled=not sort)
                if sort:
                    data = data.sort_values(sort, ascending=up, kind="stable", na_position="last")
                if not action and (
                    len(data) <= 3000
                    or st.toggle(t("准备完整导出", "Prepare full export"), key="rp_prepare_" + key)
                ):
                    st.download_button(
                        t("导出全部筛选结果", "Export filtered rows"),
                        csv_export(data[public]),
                        ("DEMO_" if demo else "") + (export_name or key + ".csv"),
                        "text/csv",
                        key="rp_export_" + key,
                        on_click="ignore",
                    )
        if pages > 1:
            page_key = "rp_cur_" + key
            scope = (len(data), data.index[0], data.index[-1], sort, up, st.session_state.get("rp_entity"))
            if st.session_state.get(page_key + "_scope") != scope:
                st.session_state[page_key + "_scope"] = scope
                st.session_state.pop(page_key, None)
            if pages > 100:
                page = (
                    page_col.number_input(
                        t(f"页码（共 {pages} 页）", f"Page of {pages}"),
                        min_value=1,
                        max_value=pages,
                        key=page_key,
                        label_visibility="collapsed",
                        help=t(f"共 {pages} 页", f"{pages} pages"),
                    )
                    - 1
                )
            else:
                page = page_col.selectbox(
                    t("页码", "Page"),
                    range(pages),
                    format_func=lambda x: f"{x + 1} / {pages}",
                    key=page_key,
                    label_visibility="collapsed",
                )
        else:
            page = 0
        shown = data.iloc[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]
        labels = '<div class="rv-line rv-label">' + grid_line(t, None, cols, demo, head=True) + "</div>"
        if action:
            st.html(labels)
            for pos, (_, row) in enumerate(shown.iterrows()):
                with st.container(key=f"rp_editrow_{key}_{pos}"):
                    st.html(row_html(t, row, cols, demo, interactive=True))
                    st.button(
                        t("编辑", "Edit") + " · " + str(row["Action"])[:90],
                        key=f"rp_edit_{key}_{pos}",
                        on_click=action,
                        args=(row,),
                        width="stretch",
                    )
        else:
            rows = "".join(row_html(t, r, cols, demo) for _, r in shown.iterrows())
            st.html('<div class="rv-records">' + labels + rows + "</div>")


def period_comparison(stats, t):
    """Periods stay in columns so the user can compare one measure across time."""
    cols = [t("指标", "Measure"), *stats.index]
    head = "".join(f"<span>{escape(v)}</span>" for v in cols)
    lines = []
    for key, values in stats.items():
        label = str(key).removesuffix(" %")
        cells = []
        for v in values:
            value = number(v, 2) if isinstance(v, Real) else str(v)
            if value != "—" and key.endswith(" %"):
                value += "%"
            cells.append(f"<span>{escape(value)}</span>")
        lines.append(f'<div class="rv-period"><span>{escape(label)}</span>{"".join(cells)}</div>')
    st.html(
        f'<div class="rv-canvas" style="--periods:{len(stats)}"><div class="rv-period rv-label">{head}</div>{"".join(lines)}</div>'
    )
