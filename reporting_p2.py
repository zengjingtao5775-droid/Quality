"""Read the NEA Drive extract. No Drive credentials or employee directory at runtime."""

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import streamlit as st

import reporting_metrics as m
from reporting_sources import NUM_FIELDS, TEXT_FIELDS

BASE = Path(__file__).resolve().parent / "assets" / "nea_p2"
EXTRA = [
    "source_rows",
    "date_text",
    "inspected_batches",
    "failed_batches",
    "vendor_model",
    "station",
    "item",
    "color",
    "defect_code",
    "standard",
    "stage",
    "lab",
    "po_lines",
    "planned",
    "critical",
    "major",
    "minor",
    "recheck",
]


def version():
    return tuple(
        (BASE / f).stat().st_mtime_ns for f in ("observations.parquet", "register.json", "support.parquet")
    )


def manifest():
    return json.loads((BASE / "register.json").read_text(encoding="utf-8"))


def data_day():
    return date.fromisoformat(manifest()["as_of"])


def read(today):
    # Convert in bounded batches. Filtering in Arrow avoids duplicating an entire
    # wide pandas table just to separate post-snapshot dates.
    parquet = pq.ParquetFile(BASE / "observations.parquet")
    if parquet.metadata.num_rows != manifest()["observations"]:
        raise ValueError("NEA P2 extract does not match its register")
    cutoff = min(today, data_day()).isoformat()
    parts = []
    for batch in parquet.iter_batches(batch_size=16384, use_threads=False):
        batch = batch.filter(pc.less_equal(batch.column("date"), cutoff))
        parts.append(
            batch.to_pandas(
                types_mapper=lambda typ: (
                    pd.StringDtype(storage="pyarrow") if pa.types.is_string(typ) else None
                ),
                split_blocks=True,
                use_threads=False,
            )
        )
    f = pd.concat(parts, ignore_index=True)
    del parts, batch
    f["date"] = pd.to_datetime(f.date, format="%Y-%m-%d", errors="coerce")
    empty = pd.Series("", index=f.index, dtype="string[pyarrow]")
    for k in TEXT_FIELDS:
        if k not in f:
            f[k] = empty
    for k in NUM_FIELDS + ["returns", "lot_qty", "timestamp"]:
        if k not in f:
            f[k] = np.nan
    # The incoming logs mix points per roll, batches and pieces. There is no
    # verified item denominator for an IQC defect percentage in this delivery.
    f["iqc_comparable"] = False
    return m.prepare(f, today, copy=False)


@st.cache_resource(max_entries=1, show_spinner=False)
def prepared(signature, today):
    return read(today)


@st.cache_resource(max_entries=1, show_spinner=False)
def overview_stats(signature, today):
    return m.analyze(prepared(signature, today), m.defaults())


def directory(meta, f, t):
    totals = f.fg.value_counts()
    entries = []
    for item in meta["register"]:
        site = item["supplier"]
        count = int(totals.get(site, 0))
        status = (
            t("已接入", "Active")
            if count
            else (
                t("仅样例", "Sample only")
                if site == "Magene"
                else t("仅格式", "Formats only")
                if item.get("file")
                else "ZX · BME"
                if site in ("CMW", "FUSHIDA", "ZHONGXING")
                else t("无文件", "No file")
            )
        )
        entry = {
            k: item.get(k, "")
            for k in ("supplier", "community", "process", "code", "file", "api", "provided", "row")
        }
        if site == "XINGXING":
            entry[t("原文件", "Original")] = meta["original"]
        entry.update(
            {
                "Rows": count,
                t("接入情况", "Import"): status,
                **{
                    t("原表行数 · ", "Source rows · ") + name: n for name, n in item.get("stages", {}).items()
                },
                "formats": " · ".join(" / ".join(line) for line in item.get("formats", [])),
                "mapping": " · ".join(" / ".join(line) for line in item.get("mapping", [])),
            }
        )
        entries.append(entry)
    return pd.DataFrame(entries).sort_values("Rows", ascending=False, kind="stable")


def appendix(key, cutoff):
    if key == "dates":
        parts = []
        for batch in pq.ParquetFile(BASE / "observations.parquet").iter_batches(
            batch_size=16384, use_threads=False
        ):
            filtered = batch.filter(pc.greater(batch.column("date"), cutoff))
            if filtered.num_rows:
                parts.append(filtered.to_pandas())
        data = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    else:
        data = pd.read_parquet(BASE / "support.parquet", filters=[("kind", "=", key)]).drop(columns="kind")
    return data.replace("", None).dropna(axis=1, how="all")


def catalog(f, t, today):
    import reporting_views as views

    meta = manifest()
    files = len(meta["files"])
    title = t(
        f"数据接入 · {files} 份文件 · {len(f):,} 条检验记录",
        f"Data sources · {files} files · {len(f):,} inspections",
    )
    with st.expander(title):
        labels = {
            "sites": t("供应商清单", "Supplier register"),
            "orders": t("验货报告与订单", "AQL orders"),
            "stock": t("物料出入库", "Material movements"),
            "lot": t("PQC 合并前明细", "PQC lot details"),
            "scope": t("待确认 FQC", "FQC under review"),
            "sample": t("样例", "Samples"),
            "dates": t("待核日期", "Dates under review"),
        }
        counts = {"sites": len(meta["register"]), **meta["support"], "dates": meta["observations"] - len(f)}
        a, b = st.columns(2)
        key = a.selectbox(
            t("全量快照", "Full snapshot") + " · " + meta["as_of"],
            list(labels),
            format_func=lambda k: f"{labels[k]} · {counts[k]:,}",
            key="rp_p2_data",
        )
        if not counts[key]:
            st.info(t("没有记录。", "No records."))
            return
        if key == "sites":
            data = directory(meta, f, t)
            cols = ["supplier", "community", "Rows", t("接入情况", "Import")]
        else:
            data = appendix(key, min(today, data_day()).isoformat())
            cols = {
                "orders": ["record", "po", "model", "decision"],
                "stock": ["date", "decision", "name", "lot_qty"],
                "lot": ["date", "process", "defect", "defects"],
                "scope": ["fg", "sheet", "model", "inspected"],
                "sample": ["fg", "source", "model", "row"],
                "dates": ["fg", "date", "source", "row"],
            }[key]
        term = b.text_input(t("搜索", "Search"), key="rp_p2_query_" + key).strip()
        if term:
            matches = pd.Series(False, index=data.index)
            for col in data.columns:
                matches |= data[col].astype("string").str.contains(term, case=False, regex=False, na=False)
            data = data[matches]
        views.records(data, t, "p2_" + key, labels[key], cols)
