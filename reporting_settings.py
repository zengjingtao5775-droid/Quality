"""Versioned trial rules and per-entity action follow-up. No shared writes."""

import json
from copy import deepcopy
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import reporting_metrics as m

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
    demo = st.session_state.get("report_dataset", False)
    packet = {
        "demo": demo,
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
                if payload.get("demo", False) is not demo:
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
    a, b = st.columns([2, 1])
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
    st.caption(
        t(
            "选择一行可直接更新行动。列表包含当前筛选范围内的所有供应商与产品。",
            "Select a row to edit. The list includes all suppliers and products in scope.",
        )
    )
    if len(frame):
        selected = st.dataframe(
            frame[["Entity", "CC", "Owner", "Action", "Due date", "Status", "Overdue"]],
            hide_index=True,
            width="stretch",
            on_select="rerun",
            selection_mode="single-row",
            key="rp_track_" + str(st.session_state.get("rp_action_rev", 0)),
            column_config={
                "Entity": t("对象", "Entity"),
                "Owner": t("负责人", "Owner"),
                "Action": t("行动", "Action"),
                "Due date": t("截止日期", "Due date"),
                "Status": t("状态", "Status"),
                "Overdue": t("逾期", "Overdue"),
            },
        )
        if selected.selection.rows:
            item = frame.iloc[selected.selection.rows[0]]
            category, *entity = json.loads(item.key)
            st.session_state.rp_pending = (category, tuple(entity))
            st.session_state.rp_pending_action = int(item.i)
            st.session_state.rp_action_rev = st.session_state.get("rp_action_rev", 0) + 1
            st.rerun()
    with st.expander(t("备份管理", "Backup")):
        backup(t)


def actions(kind, entity, t):
    key = json.dumps([kind, *entity], ensure_ascii=False)
    store = st.session_state.setdefault("rp_actions", {})
    rows = store.get(key, [])
    st.caption(
        t(
            "跟进记录按对象保存在本次会话。导出后可在下次会话导入。",
            "Actions are stored by entity for this session. Export to resume in another session.",
        )
    )
    if "rp_saved_action" in st.session_state:
        st.success(st.session_state.pop("rp_saved_action"))
    if rows:
        frame = pd.DataFrame(rows)
        frame["Overdue"] = frame["Due date"].lt(datetime.now(ZONE).date().isoformat()) & frame.Status.ne(
            "Closed"
        )
        st.dataframe(
            frame[["Owner", "Action", "Due date", "Status", "Overdue"]], hide_index=True, width="stretch"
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
        status = c.selectbox(t("状态", "Status"), STATES, index=STATES.index(current.get("Status", "Open")))
        cause = st.text_input(t("根因", "Root cause"), current.get("Root cause", ""), max_chars=1000)
        action = st.text_area(t("行动", "Action"), current.get("Action", ""), height=90, max_chars=1500)
        condition = st.text_input(
            t("关闭条件", "Close condition"), current.get("Close condition", ""), max_chars=1000
        )
        if st.form_submit_button(t("保存行动", "Save action"), type="primary"):
            item = dict(zip(ACTION_FIELDS, [owner.strip(), cause, action.strip(), str(due), status, condition]))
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
    label = t("演示数据", "Demo data") if st.session_state.get("report_dataset") else t("文件快照", "Snapshot")
    st.caption(
        label
        + f"　·　{c['id']} v{c['version']}　·　"
        + t("保存后仅在当前会话生效，可导出复用。", "Changes apply to this session. Export to reuse.")
    )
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
        a.caption(t("每行权重合计需为 100%", "Each weight row must total 100%"))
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
            weights = pd.DataFrame(
                [v["weights"][k] for k in m.KEYS], index=list(m.KEYS), columns=m.GROUPS, dtype=float
            )
            values = st.data_editor(weights, width="stretch", key="rweights_" + batch)
            conf = st.data_editor(
                pd.DataFrame([v["weights"]["Confidence"]], index=["Confidence"], columns=m.CONF, dtype=float),
                width="stretch",
                key="rconf_" + batch,
            )
            a, b, d = st.columns(3)
            v["high"] = a.number_input(t("供应商高风险分", "Supplier high risk"), 0.1, 100.0, float(v["high"]))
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
                t("涉及安全或法规风险直接判为高风险", "Safety or legal issues trigger high risk"), v["override"]
            )
        with rules_tab:
            st.caption(
                t(
                    "支持固定阈值、历史周均值加标准差倍数、当前筛选范围内的 Community 分位数、相邻周增量和严重性标记。历史周少于两周时不计算基线。",
                    "Use fixed thresholds, prior weekly mean plus σ, filtered community percentile, weekly change or severity. Baselines require two prior weeks.",
                )
            )
            rules = pd.DataFrame.from_dict(v["rules"], orient="index").rename_axis("metric").reset_index()
            rules.insert(0, "Group", [m.METRICS[k][0] for k in rules.metric])
            editor = st.data_editor(
                rules,
                width="stretch",
                hide_index=True,
                disabled=["metric", "Group"],
                key="rrules_" + batch,
                height=325,
                column_config={
                    "mode": st.column_config.SelectboxColumn(options=m.MODES, required=True),
                    "operator": st.column_config.SelectboxColumn(options=[">=", ">"], required=True),
                },
            )
        with fields_tab:
            st.caption(
                t(
                    "字段名以空格分隔。每次保存同步更新卡片提示、置信度和证据表。",
                    "Space-separated field names. Saving updates card tooltips, confidence and evidence.",
                )
            )
            with st.expander(t("可用字段", "Available fields")):
                st.code(" ".join(m.FIELDS), language=None, wrap_lines=True)
            required = st.data_editor(
                pd.DataFrame({"Source": list(v["required"]), "Fields": list(v["required"].values())}),
                hide_index=True,
                width="stretch",
                disabled=["Source"],
                key="rrequired_" + batch,
                height=210,
                column_config={"Fields": st.column_config.TextColumn(width="large", required=True)},
            )
            for col, nature in zip(st.columns(2), ("FG", "CPT")):
                choices = col.multiselect(
                    nature + " · " + t("预期来源", "Expected sources"),
                    m.SOURCES,
                    default=[k for k in m.SOURCES if k in m.expected(v["expected"][nature])],
                )
                v["expected"][nature] = " ".join(choices)
        if submit:
            v["weights"] = {k: values.loc[k].tolist() for k in m.KEYS}
            v["weights"]["Confidence"] = conf.iloc[0].tolist()
            v["rules"] = editor.drop(columns="Group").set_index("metric").to_dict("index")
            v["required"] = dict(zip(required.Source, required.Fields))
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
        st.dataframe(
            pd.DataFrame(
                [
                    {k: v[k] for k in ("version", "id", "owner", "status", "start", "end")}
                    | {"scope": str(v["scope"])}
                    for v in profiles
                ]
            ),
            hide_index=True,
            width="stretch",
        )
    with st.expander(t("导出与导入", "Export & import")):
        backup(t)
