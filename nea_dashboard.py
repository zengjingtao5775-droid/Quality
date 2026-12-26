"""Source-grain inspection records for the main NEA Quality Dashboard."""

import json
from datetime import date
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import streamlit as st

from tu_risk_poc import threshold_score

BASE = Path(__file__).resolve().parent / "assets" / "nea_p2"


def version():
    return tuple(
        (BASE / f).stat().st_mtime_ns for f in ("observations.parquet", "register.json", "support.parquet")
    )


def manifest():
    return json.loads((BASE / "register.json").read_text(encoding="utf-8"))


def data_day():
    return date.fromisoformat(manifest()["as_of"])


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
                else t("原看板", "Existing")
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


# The upstream material vendor is retained on IQC rows. The global supplier
# selector is the reporting factory, consistent with the original ZX view.
STAGES = ("IQC", "PQC", "DKL FQC", "Factory FQC", "Machine", "Lab")
DETAIL_KEYS = ("po", "workorder", "batch", "component_po", "record", "trace")
COLUMNS = [
    "community",
    "fg",
    "date",
    "source",
    "inspection",
    "cc",
    "model",
    "result",
    "decision",
    "inspected",
    "defects",
    "defect",
    "rework",
    "process",
    "material",
    "row",
    *DETAIL_KEYS,
]


@st.cache_resource(show_spinner=False, max_entries=1)
def snapshot(signature):
    """Keep only columns used by the dashboard hot. Source rows are fetched on demand."""
    pf = pq.ParquetFile(BASE / "observations.parquet")
    meta = manifest()
    if pf.metadata.num_rows != meta["observations"]:
        raise ValueError("NEA source coverage changed")
    tables = []
    for batch in pf.iter_batches(columns=COLUMNS, batch_size=16384, use_threads=False):
        tables.append(
            batch.to_pandas(
                types_mapper=lambda typ: (
                    pd.StringDtype(storage="pyarrow") if pa.types.is_string(typ) else None
                ),
                split_blocks=True,
                use_threads=False,
            )
        )
    f = pd.concat(tables, ignore_index=True)
    del tables
    f["date"] = pd.to_datetime(f.date, format="%Y-%m-%d", errors="coerce")
    f = f[f.date.isna() | f.date.le(pd.Timestamp(meta["as_of"]))].copy(deep=False)
    f["gate"] = f.source.mask(f.source.eq("AQL") & f.inspection.eq("Factory"), "Factory FQC").mask(
        f.source.eq("AQL") & f.inspection.eq("Decathlon"), "DKL FQC"
    )
    f["fail"] = f.result.eq("FAIL").astype(float).where(f.result.isin(["PASS", "FAIL"]))
    return f


def parties(f):
    return dict(f[["fg", "community"]].drop_duplicates().itertuples(index=False, name=None))


def suppliers(f, communities):
    return sorted(k for k, v in parties(f).items() if v in communities)


def select(f, communities, sites=(), ccs=(), models=(), start=None, end=None):
    mask = f.community.isin(communities)
    for key, choices in (("fg", sites), ("cc", ccs), ("model", models)):
        if choices:
            mask &= f[key].isin(choices)
    if start is not None:
        mask &= f.date.ge(pd.Timestamp(start))
    if end is not None:
        mask &= f.date.le(pd.Timestamp(end))
    return f if mask.all() else f[mask]


def scoped(f, scope):
    if scope.product_types and "FG" not in scope.product_types:
        return f.iloc[:0]
    all_dates = scope.period == "All"
    return select(
        f,
        scope.communities,
        scope.suppliers,
        scope.ccs,
        scope.models,
        None if all_dates else scope.start,
        None if all_dates else scope.end,
    )


def measures(d, gate):
    """Pair both sides of a rate on exactly the same records."""
    if gate == "PQC":
        valid = d.inspected.gt(0) & d.defects.ge(0)
        return d.defects.where(valid), d.inspected.where(valid)
    return 1 - d.fail, d.fail.notna().astype(int)


def stats(d, gate):
    n, b = measures(d, gate)
    num, den = n.sum(min_count=1), b.sum(min_count=1)
    return {
        "gate": gate,
        "rows": len(d),
        "valid": int(n.count()),
        "num": num,
        "den": den,
        "rate": float(num / den) if den > 0 else None,
    }


def weekly(d, gate):
    n, b = measures(d, gate)
    dated = pd.DataFrame({"num": n, "den": b, "date": d.date}).dropna(subset=["date"])
    if dated.empty:
        return pd.DataFrame()
    trend = dated.resample("W-MON", on="date", label="left", closed="left").sum(min_count=1)
    trend["rate"] = trend.num / trend.den.where(trend.den.gt(0))
    return trend


def defects(d):
    # Count records, not inferred component quantities from compound defect text.
    flagged = d.fail.eq(1) | d.defects.gt(0) | d.rework.gt(0)
    names = d.loc[flagged & ~d.defect.isin(["", "0", "无", "-"]), "defect"]
    out = names.value_counts().rename_axis("defect").reset_index(name="count")
    out["share"] = out["count"].cumsum() / len(names) if len(names) else np.nan
    return out


def product_signals(f, grain, profile):
    """Use only matched factory evidence. Scores are bounds under the TU policy."""
    keys = ["fg", grain]
    pqc = f.gate.eq("PQC")
    valid = pqc & f.inspected.gt(0) & f.defects.ge(0)
    aql = f.source.eq("AQL")
    d = f[keys].assign(
        pqc=pqc.astype(int),
        n=valid.astype(int),
        qty=f.inspected.where(valid),
        points=f.defects.where(valid),
        source_points=f.defects.where(pqc),
        aql=aql.astype(int),
        decisions=f.fail.where(aql).notna().astype(int),
        failed=f.fail.where(aql),
        rejected=f.fail.eq(1).astype(int),
    )
    d = d.loc[f[grain].ne("")].groupby(keys, sort=False).sum(min_count=1).reset_index()
    d["dpu"] = d.points / d.qty.where(d.qty.gt(0))
    d["fail_rate"] = d.failed / d.decisions.where(d.decisions.gt(0))
    # Keep incomplete inputs unknown, just as in the original TU risk engine.
    if profile is not None:
        smoothed = (d.points + profile.pqc_prior_defects) / (d.qty + profile.pqc_prior_samples)
        p = (
            smoothed.where(d.pqc.eq(d.n) & d.n.gt(0))
            .map(lambda x: threshold_score(x * 100, profile.pqc_warning_pct, profile.pqc_critical_pct))
            .astype(float)
        )
        a = (
            d.fail_rate.where(d.aql.eq(d.decisions))
            .map(lambda x: threshold_score(x * 100, profile.aql_warning_pct, profile.aql_critical_pct))
            .astype(float)
        )
        d["known"] = (
            (p.notna() * profile.pqc_weight + a.notna() * profile.aql_weight) * profile.supplier_weight / 100
        )
        d["lower"] = (
            (p.fillna(0) * profile.pqc_weight + a.fillna(0) * profile.aql_weight)
            * profile.supplier_weight
            / 10000
        ).where(d.known.gt(0))
        d["upper"] = d.lower + 100 - d.known
        return d.sort_values(["lower", "rejected", "points"], ascending=False, kind="stable")
    return d.sort_values(["rejected", "points"], ascending=False, kind="stable")


def source_chunks(ids):
    # Retain the physical row offset (including future records) through all filters.
    offsets = np.asarray(ids, dtype=np.int64)
    if not len(offsets):
        return pd.DataFrame()
    ordered = np.sort(offsets)
    begin = 0
    for batch in pq.ParquetFile(BASE / "observations.parquet").iter_batches(
        batch_size=16384, use_threads=False
    ):
        end = begin + batch.num_rows
        lo, hi = np.searchsorted(ordered, [begin, end])
        if hi > lo:
            small = batch.take(pa.array(ordered[lo:hi] - begin))
            df = small.to_pandas()
            df.index = ordered[lo:hi]
            yield df
        begin = end
        if end > ordered[-1]:
            break


def full_rows(ids):
    if not len(ids):
        return pd.DataFrame()
    return pd.concat(source_chunks(ids)).loc[ids]


def search(d, text, fields):
    if not text.strip():
        return d
    mask = pd.Series(False, index=d.index)
    for key in fields:
        if key in d:
            mask |= (
                d[key].astype("string[pyarrow]").str.contains(text.strip(), regex=False, case=False, na=False)
            )
    return d[mask]


def csv_bytes(d, *, primary=False):
    """Quote formula-like source strings, keeping a single header across chunks."""
    buf = BytesIO()
    buf.write(b"\xef\xbb\xbf")
    chunks = (
        source_chunks(d.index) if primary else (d.iloc[i : i + 8192].copy() for i in range(0, len(d), 8192))
    )
    for i, out in enumerate(chunks):
        if primary:
            out["gate"] = d.loc[out.index, "gate"]
        for k in out.select_dtypes(include=["string", "object"]):
            v = out[k]
            protect = v.astype("string").str.match(r"^\s*[=+@-]", na=False)
            if protect.any():
                out.loc[protect, k] = "'" + v[protect].astype(str)
        out.to_csv(buf, index=False, header=i == 0)
    return buf.getvalue()
