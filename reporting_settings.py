"""Versioned trial rules and per-entity action follow-up. No shared writes."""

import json
from copy import deepcopy
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import reporting_metrics as m
import reporting_views as views

SETTINGS_UI_VERSION = "nea-p2-v1"

STATUS = ["Active", "Draft", "Retired"]
STATES = ["Open", "In progress", "Verifying", "Closed"]
ACTION_FIELDS = ["Owner", "Root cause", "Action", "Due date", "Status", "Close condition"]
ZONE = ZoneInfo("Asia/Shanghai")


def validate_action(row):
    if set(row) != set(ACTION_FIELDS) or not all(isinstance(v, str) and len(v) <= 1500 for v in row.values()):
        raise ValueError("Action fields")
    if not all(row[x].strip() for x in ("Owner", "Action", "Due date")) or row["Status"] not in STATES:
        raise ValueError("Owner / action / due date / status")
    if row["Status"] == "Closed" and not row["Close condition"].strip():
        raise ValueError("Close condition")
    date.fromisoformat(row["Due date"])


def backup(t):
    st.write(
        t(
            "仅保存在本次会话中。导出备份后可在其他会话继续。",
            "Session only. Export a backup to resume later.",
        )
    )
    demo = st.session_state.get("report_dataset", False)
    packet = {
        "demo": demo,
        "p2": st.session_state.get("report_active") == "p2",
        "profiles": st.session_state.rp_profiles,
        "actions": st.session_state.get("rp_actions", {}),
    }
    st.download_button(
        t("导出规则与行动", "Export rules and actions"),
        json.dumps(packet, ensure_ascii=False, indent=2).encode(),
        ("DEMO_" if demo else "") + "Quality_reporting.json",
        "application/json",
        on_click="ignore",
        key="rp_backup",
    )
    with st.container():
        file = st.file_uploader(t("选择已导出的文件", "Choose an exported file"), type=["json"])
        if st.button(t("导入并合并", "Import and merge"), disabled=file is None):
            try:
                if file.size > 2_000_000:
                    raise ValueError("2 MB")
                payload = json.loads(file.getvalue())
                if payload.get("demo", False) is not demo or payload.get("p2", False) is not (
                    st.session_state.get("report_active") == "p2"
                ):
                    st.error(
                        t("请选择与当前数据模式相同的备份。", "Choose a backup from the current data mode.")
                    )
                    return
                profiles = payload["profiles"]
                actions = payload["actions"]
                if not isinstance(profiles, list) or not isinstance(actions, dict) or len(profiles) > 200:
                    raise ValueError("Backup")
                for config in profiles:
                    m.validate(config)
                for key, rows in actions.items():
                    if not isinstance(rows, list) or len(key) > 500:
                        raise ValueError("Action list")
                    ident = json.loads(key)
                    if (
                        not isinstance(ident, list)
                        or not all(isinstance(x, str) for x in ident)
                        or not ident
                        or ident[0] not in m.KEYS
                        or len(ident) != len(m.KEYS[ident[0]]) + 1
                    ):
                        raise ValueError("Entity")
                    for row in rows:
                        validate_action(row)
                saved = st.session_state.rp_profiles
                for config in profiles:
                    if config not in saved:
                        config["version"] = len(saved) + 1
                        saved.append(config)
                for key, rows in actions.items():
                    store = st.session_state.setdefault("rp_actions", {}).setdefault(key, [])
                    for row in rows:
                        if row not in store:
                            store.append(row)
                st.session_state.rp_notice = t("已合并备份。", "Backup merged.")
                st.rerun()
            except (KeyError, ValueError, AttributeError, TypeError, OverflowError, RecursionError):
                st.error(
                    t(
                        "文件或字段无效，请使用 Reporting 导出的 JSON。",
                        "Invalid file. Use a Reporting JSON export.",
                    )
                )


def tracker(f, ranks, t):
    today = datetime.now(ZONE).date().isoformat()
    entries = []
    for key, items in st.session_state.get("rp_actions", {}).items():
        category, *entity = json.loads(key)
        if category not in ranks or tuple(entity) not in ranks[category][0].index:
            continue
        scoped = f[(f[m.KEYS[category]] == entity).all(axis=1)]
        cc = scoped.loc[scoped.cc.ne(""), "cc"].unique()
        for i, item in enumerate(items):
            late = item["Due date"] < today and item["Status"] != "Closed"
            entries.append(
                {
                    "Entity": entity[-1],
                    "CC": cc[0] if len(cc) == 1 else "—",
                    "key": key,
                    "i": i,
                    "Overdue": late,
                    **item,
                }
            )
    if not entries:
        st.info(t("当前范围暂无行动。", "No actions in scope."))
        return
    frame = pd.DataFrame(entries).sort_values(["Overdue", "Due date"], ascending=[False, True])
    a, b = st.columns([2, 1], vertical_alignment="center")
    a.markdown(
        t(
            f"**未关闭 {frame.Status.ne('Closed').sum()}　·　逾期 {frame.Overdue.sum()}**",
            f"**Open {frame.Status.ne('Closed').sum()}　·　Overdue {frame.Overdue.sum()}**",
        )
    )
    mode = b.selectbox(
        t("展示", "Show"),
        ["all", "late", "open", "closed"],
        format_func=lambda x: {
            "all": t("全部", "All"),
            "late": t("仅逾期", "Overdue"),
            "open": t("未关闭", "Open"),
            "closed": t("已关闭", "Closed"),
        }[x],
        label_visibility="collapsed",
    )
    if mode != "all":
        frame = frame.loc[
            {"late": frame.Overdue, "open": frame.Status.ne("Closed"), "closed": frame.Status.eq("Closed")}[
                mode
            ]
        ]
    if not frame.empty:

        def open_item(item):
            category, *entity = json.loads(item.key)
            st.session_state.rp_pending = (category, tuple(entity))
            st.session_state.rp_pending_action = int(item.i)
            st.session_state.rp_action_rev = st.session_state.get("rp_action_rev", 0) + 1

        views.records(
            frame,
            t,
            "tracker",
            t("行动清单", "Actions"),
            ["Entity", "Action", "Due date", "Status", "Owner"],
            action=open_item,
        )
    else:
        st.info(t("当前筛选下没有行动。", "No matching actions."))
    with st.expander(t("备份管理", "Backup")):
        backup(t)


def actions(kind, entity, t):
    key = json.dumps([kind, *entity], ensure_ascii=False)
    store = st.session_state.setdefault("rp_actions", {})
    rows = store.get(key, [])
    if "rp_saved_action" in st.session_state:
        st.success(st.session_state.pop("rp_saved_action"))
    if rows:
        frame = pd.DataFrame(rows)
        frame["Overdue"] = frame["Due date"].lt(datetime.now(ZONE).date().isoformat()) & frame.Status.ne(
            "Closed"
        )
        frame["i"] = range(len(frame))

        def edit_item(item):
            st.session_state.rp_pending_action = int(item.i)
            st.session_state.rp_action_rev = st.session_state.get("rp_action_rev", 0) + 1

        views.records(
            frame,
            t,
            "actions",
            t("行动", "Actions"),
            ["Action", "Owner", "Due date", "Status"],
            action=edit_item,
        )
    rev = st.session_state.get("rp_action_rev", 0)
    current_action = st.session_state.pop("rp_pending_action", -1)
    widget = f"act_{key}_{rev}"
    if current_action >= 0 and current_action < len(rows):
        st.session_state[widget] = current_action
    idx = st.selectbox(
        t("新建或更新", "Create or update"),
        [-1, *range(len(rows))],
        format_func=lambda i: t("新增行动", "New action") if i < 0 else f"{i + 1} · {rows[i]['Action'][:60]}",
        key=widget,
    )
    current = {} if idx < 0 else rows[idx]
    with st.form(f"action_{key}_{idx}_{rev}"):
        a, b, c = st.columns(3)
        owner = a.text_input(t("负责人", "Owner"), current.get("Owner", ""), max_chars=80)
        due = b.date_input(
            t("截止日期", "Due date"),
            date.fromisoformat(current["Due date"]) if current else datetime.now(ZONE).date(),
        )
        status = c.selectbox(
            t("状态", "Status"),
            STATES,
            index=STATES.index(current.get("Status", "Open")),
            format_func=lambda k: views.display("Status", k, t),
        )
        cause = st.text_input(t("根因", "Root cause"), current.get("Root cause", ""), max_chars=1000)
        action = st.text_area(t("行动", "Action"), current.get("Action", ""), height=90, max_chars=1500)
        condition = st.text_input(
            t("关闭条件", "Close condition"), current.get("Close condition", ""), max_chars=1000
        )
        if st.form_submit_button(t("保存行动", "Save action"), type="primary"):
            item = dict(
                zip(ACTION_FIELDS, [owner.strip(), cause, action.strip(), str(due), status, condition])
            )
            try:
                validate_action(item)
            except ValueError:
                st.error(
                    t(
                        "请填写负责人、行动和截止日期。关闭行动还需填写关闭条件。",
                        "Owner, action and due date are required. Closed actions also require a close condition.",
                    )
                )
            else:
                if idx < 0:
                    rows.append(item)
                else:
                    rows[idx] = item
                store[key] = rows
                st.session_state.rp_saved_action = t("已保存行动", "Action saved")
                st.session_state.rp_action_rev = rev + 1
                st.rerun()
    with st.expander(t("备份管理", "Backup")):
        backup(t)


def settings(c, profiles, selected, t):
    if "rp_notice" in st.session_state:
        st.success(st.session_state.pop("rp_notice"))

    ids = list(range(len(profiles)))
    base = st.selectbox(
        t("基于已有版本编辑", "Edit from version"),
        ids,
        index=c["version"] - 1,
        format_func=lambda i: (
            f"v{i + 1} · {profiles[i]['id']} · {profiles[i]['owner']} · {profiles[i]['status']}"
        ),
        key="rp_base_" + str(len(ids)),
        label_visibility="collapsed",
    )
    v = deepcopy(profiles[base])
    batch = f"{int(st.session_state.get('report_dataset', False))}_{len(ids)}_{base}"
    possible = {k: selected[k][0] for k in m.SCOPE if len(selected.get(k, [])) == 1}
    with st.form("rp_settings_" + batch):
        a, b = st.columns([3, 1], vertical_alignment="center")
        a.markdown(t("**编辑规则**", "**Edit rules**"))
        submit = b.form_submit_button(
            t("保存新版本", "Save new version"), type="primary", use_container_width=True
        )
        weights_tab, rules_tab, fields_tab, profile_tab = st.tabs(
            [
                t("权重与门槛", "Weights & limits"),
                t("异常判定", "Alert rules"),
                t("字段与来源", "Fields & sources"),
                t("适用范围与版本", "Scope & version"),
            ]
        )
        with profile_tab:
            a, b, d = st.columns(3)
            v["id"] = a.text_input(t("规则 ID", "Rule ID"), v["id"], max_chars=50)
            v["owner"] = b.text_input(t("负责人", "Owner"), v["owner"], max_chars=80)
            v["status"] = d.selectbox(t("状态", "Status"), STATUS, index=STATUS.index(v["status"]))
            a, b = st.columns(2)
            v["start"] = str(
                a.date_input(
                    t("生效日", "Effective from"),
                    date.fromisoformat(v["start"]),
                    min_value=date(1900, 1, 1),
                    max_value=date(2200, 1, 1),
                )
            )
            v["end"] = str(
                b.date_input(
                    t("到期日", "Effective to"),
                    date.fromisoformat(v["end"]),
                    min_value=date(1900, 1, 1),
                    max_value=date(2200, 1, 1),
                )
            )
            scope = st.multiselect(
                t(
                    "适用范围 · 从上方或侧栏的单选条件中指定，留空为全局",
                    "Scope · choose single-valued filters, leave blank for global",
                ),
                list(possible),
                default=[k for k in v["scope"] if possible.get(k) == v["scope"][k]],
                format_func=lambda k: k + " · " + possible[k],
            )
            v["scope"] = {k: possible[k] for k in scope}
            st.caption(
                t(
                    "仅对匹配所选范围的筛选生效。优先使用条件更具体、版本更新的有效方案。",
                    "Applies only when filters match. The most specific active scope wins, then the latest version.",
                )
            )

        with weights_tab:
            a, b, d = st.columns(3)
            v["high"] = a.number_input(
                t("供应商高风险分", "Supplier high risk"), 0.1, 100.0, float(v["high"])
            )
            v["product_high"] = b.number_input(
                t("产品高风险分", "Product high risk"), 0.1, 100.0, float(v["product_high"])
            )
            v["count"] = d.number_input(t("异常来源组数", "Abnormal groups"), 1, 4, int(v["count"]))
            a, b, d = st.columns(3)
            v["sla"] = a.number_input(t("时效 SLA 天数", "Refresh SLA days"), 1, 3650, int(v["sla"]))
            v["low"] = b.number_input(t("低置信度门槛 %", "Low confidence %"), 0.0, 100.0, float(v["low"]))
            v["target"] = d.number_input(
                t("置信度目标 %", "Confidence target %"), 0.0, 100.0, float(v["target"])
            )
            v["override"] = st.checkbox(
                t("涉及安全或法规风险直接判为高风险", "Safety or legal issues trigger high risk"),
                v["override"],
            )
            for target, title in [
                ("Supplier", t("供应商权重", "Supplier weights")),
                ("Product", t("产品权重", "Product weights")),
                ("Confidence", t("置信度权重", "Confidence weights")),
            ]:
                labels = [t(views.GROUPS_ZH[g], g) for g in m.GROUPS]
                if target == "Confidence":
                    labels = [
                        t("完整率", "Completeness"),
                        t("可追溯率", "Traceability"),
                        t("覆盖率", "Coverage"),
                        t("时效达标率", "Freshness"),
                    ]
                with st.expander(title + t(" · 合计 100%", " · total 100%")):
                    for i, col in enumerate(st.columns(4)):
                        v["weights"][target][i] = col.number_input(
                            labels[i] + " %",
                            0.0,
                            100.0,
                            float(v["weights"][target][i]),
                            key=f"rweights_{batch}_{target}_{i}",
                        )
        with rules_tab:
            for group in m.GROUPS:
                with st.expander(t(views.GROUPS_ZH[group], group)):
                    for metric, (source, _) in m.METRICS.items():
                        if source != group:
                            continue
                        rule = v["rules"][metric]
                        prefix = f"rrules_{batch}_{metric}_"
                        name = t(views.METRICS_ZH[metric], metric)
                        mode, op, limit, advanced = st.columns(
                            [2.2, 1, 1.45, 1.35], gap="small", vertical_alignment="bottom"
                        )
                        rule["mode"] = mode.selectbox(
                            name,
                            m.MODES,
                            index=m.MODES.index(rule["mode"]),
                            format_func=lambda x: t(views.MODES_ZH[x], x),
                            key=prefix + "mode",
                        )
                        rule["operator"] = op.selectbox(
                            t("条件", "Test"),
                            [">=", ">"],
                            index=int(rule["operator"] == ">"),
                            format_func=lambda x: "≥" if x == ">=" else x,
                            key=prefix + "operator",
                        )
                        unit = " %" if metric.endswith(" %") else " pp" if metric == "Gap pp" else ""
                        rule["threshold"] = limit.number_input(
                            t("阈值", "Limit") + unit,
                            value=float(rule["threshold"]),
                            key=prefix + "threshold",
                            format="%g",
                        )
                        with advanced.popover(t("动态参数", "Advanced"), use_container_width=True):
                            rule["weeks"] = st.number_input(
                                t("历史周数", "Weeks"), 2, 104, int(rule["weeks"]), key=prefix + "weeks"
                            )
                            rule["sigma"] = st.number_input(
                                t("标准差倍数", "Sigma"),
                                0.0,
                                10.0,
                                float(rule["sigma"]),
                                key=prefix + "sigma",
                            )
                            rule["percentile"] = st.number_input(
                                t("分位数", "Percentile"),
                                value=float(rule["percentile"]),
                                key=prefix + "percentile",
                            )
        with fields_tab:
            for col, nature in zip(st.columns(2), ("FG", "CPT")):
                choices = col.multiselect(
                    nature + " · " + t("预期来源", "Expected sources"),
                    m.SOURCES,
                    default=[k for k in m.SOURCES if k in m.expected(v["expected"][nature])],
                )
                if set(choices) != m.expected(v["expected"][nature]):
                    v["expected"][nature] = " ".join(choices)
            for source in m.SOURCES:
                with st.expander(views.display("source", source, t)):
                    fields = st.multiselect(
                        t("必填字段", "Required fields"),
                        m.FIELDS,
                        default=v["required"][source].split(),
                        format_func=lambda x: views.column(x, t),
                        key="rrequired_" + source + "_" + batch,
                    )
                    v["required"][source] = " ".join(fields)
        if submit:
            v["version"] = len(ids) + 1
            try:
                m.validate(v)
            except (ValueError, TypeError, AttributeError) as err:
                st.error(t("未保存，请核对 ", "Not saved. Check ") + str(err))
            else:
                profiles.append(v)
                st.session_state.rp_notice = t("已保存版本 ", "Saved version ") + str(v["version"])
                st.rerun()
    with st.expander(t("版本历史", "Version history")):
        history = pd.DataFrame(
            [
                {k: v[k] for k in ("version", "id", "owner", "status", "start", "end")}
                | {
                    "scope": " · ".join(f"{k} {value}" for k, value in v["scope"].items())
                    or t("全局", "Global")
                }
                for v in profiles
            ]
        )
        views.records(history, t, "versions", t("版本", "Versions"), ["version", "id", "owner", "status"])
    with st.expander(t("导出与导入", "Export & import")):
        backup(t)
