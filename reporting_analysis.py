"""Diagnostic views. None of these extra signals changes trial risk scores."""

import numpy as np
import pandas as pd

import reporting_metrics as m


def coverage(r, kind, c):
    cap = r[list(m.GROUPS)].notna().mul(c["weights"][kind]).sum(axis=1)
    if kind == "Supplier":
        cap = cap * r.Confidence / 100
    threshold = c["high" if kind == "Supplier" else "product_high"]
    return cap, (r.Score.notna() & ~r.High & cap.lt(threshold))


def paired_aql(d):
    """A single unambiguous decision per party, order, supplier and item."""
    keys = ["community", "supplier", "po", "model"]
    d = d[
        d.source.eq("AQL")
        & d.inspection.isin(["Factory", "Decathlon"])
        & d.fail.notna()
        & d[keys].ne("").all(axis=1)
    ]
    if "po_lines" in d:
        d = d[~d.po.str.contains(" | ", regex=False)]
    pairs = d.groupby(keys + ["inspection"]).fail.agg(["min", "max"])
    same = pairs["min"].eq(pairs["max"])
    result = (
        pairs.loc[same, "max"]
        .unstack("inspection")
        .reindex(columns=["Factory", "Decathlon"])
        .dropna()
        .reset_index()
    )
    result["Disagree"] = result.Factory.ne(result.Decathlon)
    return result.sort_values("Disagree", ascending=False)


def blocking(d):
    keys = ["supplier", "line", "model"]
    if "machine" in d:
        keys.insert(1, "machine")
    d = d[d.source.eq("Machine") & d.batch.ne("") & d.supplier.ne("") & d.fail.notna()]
    b = d.groupby(keys + ["batch"]).fail.max()
    z = b.groupby(level=keys).agg(["size", "sum"]).rename(columns={"size": "Batches", "sum": "NG"})
    z["Blocked %"] = m.ratio(z.NG, z.Batches)
    return z.sort_values("Blocked %", ascending=False).reset_index()


def process_alerts(d):
    keys = ["supplier", "process", "line", "model"]
    z = d[
        d.source.isin(["PQC", "End QC"])
        & ~d.note.str.contains("First-piece")
        & d.week.notna()
        & d.inspected.gt(0)
        & d.defects.ge(0)
        & d.supplier.ne("")
        & (d.process.ne("") | d.line.ne(""))
    ]
    if z.empty:
        return pd.DataFrame()
    w = z.groupby(keys + ["week"])[["defects", "inspected"]].sum().reset_index()
    w["Rate %"] = m.ratio(w.defects, w.inspected)
    end = w.groupby(keys).week.transform("max")
    history = w[w.week.lt(end) & w.week.ge(end - pd.Timedelta(weeks=12))].groupby(keys)["Rate %"]
    cur = w[w.week.eq(end)].set_index(keys).join(history.agg(["mean", "std", "count"]))
    cur["Δ pp"] = cur["Rate %"] - w[w.week.eq(end - pd.Timedelta(days=7))].set_index(keys)["Rate %"]
    cur["Upper %"] = (cur["mean"] + 2 * cur["std"]).where(cur["count"] >= 2)
    cur["Alert"] = cur["Rate %"].gt(cur["Upper %"])
    return cur.sort_values(["Alert", "Δ pp", "Rate %"], ascending=False).reset_index()


def linked_rows(f, item):
    """An order match requires a shared party. Never join on similar text."""
    same = f.supplier.eq(item.supplier) & f.supplier.ne("") & f.nature.eq(item.nature)
    match = pd.Series(False, index=f.index)
    for key in ("po", "workorder", "batch"):
        if item[key]:
            exact = f[key].eq(item[key])
            if key == "po" and "po_lines" in f:
                # Multi-order reports stay at report grain. Match complete PO tokens only.
                tokens = set(item.po.split(" | ")) - {""}
                candidates = f.loc[same, "po"]
                exact.loc[same] = candidates.map(
                    lambda v, orders=tokens: bool(orders.intersection(v.split(" | ")))
                )
            match |= same & exact & (f.model.eq(item.model) | f.model.eq("") | (item.model == ""))
    if item.component_po:
        shared = same | (f.material.eq(item.material) & f.material.ne("") & f.fg.eq(item.fg) & f.fg.ne(""))
        match |= shared & f.component_po.eq(item.component_po)
    return f[(match & f.community.eq(item.community)) | (f.index == item.name)].sort_values(["date", "row"])


def source_health(f, c):
    z = f.groupby("source").agg(
        Rows=("source", "size"),
        Missing=("missing", "sum"),
        Required=("required_count", "sum"),
        Traceable=("trace_ok", "sum"),
        Fresh=("fresh", "sum"),
    )
    z["Mandatory %"] = 100 - m.ratio(z.Missing, z.Required)
    z["Trace %"] = m.ratio(z.Traceable, z.Rows)
    z["Fresh %"] = m.ratio(z.Fresh, z.Rows)
    z["Loss (pts)"] = z.Missing / f.required_count.sum() * c["weights"]["Confidence"][0]
    z["Loss (pts)"] += (
        (z.Rows - z.Traceable) * c["weights"]["Confidence"][1]
        + (z.Rows - z.Fresh) * c["weights"]["Confidence"][3]
    ) / len(f)
    return (
        z[["Rows", "Missing", "Mandatory %", "Trace %", "Fresh %", "Loss (pts)"]]
        .sort_values("Loss (pts)", ascending=False)
        .reset_index()
    )


def priority(d):
    z = d[d.source.isin(["Component", "Customer"])].copy()
    z["Severity"] = np.select([z.alarm, z.short], ["Safety / legal", "Shortage"], default="NC")
    return z[z.alarm | z.short | z.nc.gt(0) | z.nqc.gt(0) | z.returns.gt(0)].sort_values(
        ["alarm", "short", "nqc", "nc"], ascending=False
    )


def diagnostic_value(d):
    # Retain row level units in exports, separate from the entity score.
    value = d.result.copy()

    def put(valid, field, label):
        mask = valid & field.notna()
        value.loc[mask] = field[mask].round(3).astype(str) + label

    put(d.source.eq("Machine"), d.measured, "")
    put(d.source.eq("Rework"), d.rework, " rework")
    put(d.source.eq("Customer"), d.returns, " returned")
    put(d.source.isin(["Component", "Customer"]), d.nc, " NC")
    put(d.source.isin(["PQC", "End QC", "IQC", "AQL"]), d["Defect %"], "%")
    return value
