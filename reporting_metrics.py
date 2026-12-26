"""Reporting metrics are independent of the Alert dashboard's score profiles."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from reporting_sources import NUM_FIELDS, SOURCES, TEXT_FIELDS, TRACE

GROUPS = ("Factory", "AQL", "Customer", "Machine/Lab")
CONF = ("Mandatory", "Traceability", "Coverage", "Freshness")
REQUIRED = {
    "PQC": "date supplier workorder model process line inspected defect defects rework",
    "End QC": "date supplier workorder model process line inspected defect defects rework",
    "IQC": "date supplier material model component_po result defect defects inspected",
    "AQL": "date inspector inspection po model name po_qty inspected result defect defects sampling",
    "Machine": "workorder trace model process spec measured unit result date",
    "Lab": "date supplier model batch process result",
    "Rework": "date supplier model rework defect",
    "Component": "fg material dpp model name nc defect component_po decision safety shortage nqc",
    "Customer": "supplier model name returns nqc",
}
# Each threshold is an explicit trial value, not a supplier specification.
METRICS = {
    "Defect %": ("Factory", 4.0),
    "Rework %": ("Factory", 2.0),
    "AQL fail %": ("AQL", 10.0),
    "AQL defect %": ("AQL", 5.0),
    "Gap pp": ("AQL", 10.0),
    "IQC %": ("Customer", 1.0),
    "IQC exceptions": ("Customer", 5.0),
    "NC qty": ("Customer", 20.0),
    "NQC": ("Customer", 1000.0),
    "Returns": ("Customer", 50.0),
    "Safety/legal": ("Customer", 1.0),
    "Shortage": ("Customer", 1.0),
    "Machine NG %": ("Machine/Lab", 1.0),
    "Out of spec %": ("Machine/Lab", 1.0),
    "Drift %": ("Machine/Lab", 5.0),
    "Lab fail %": ("Machine/Lab", 2.0),
}
MODES = ("Absolute", "Baseline + σ", "Community percentile", "Weekly change", "Severity")
FIELDS = sorted(set(TEXT_FIELDS + NUM_FIELDS + ["date", "returns", "lot_qty", "row"]))
SCOPE = ("fg", "community", "nature", "supplier", "family", "process", "model", "source", "role", "cc", "dpp")
KEYS = {"Supplier": ["community", "nature", "supplier"], "Product": ["community", "product"]}


def defaults():
    return {
        "id": "SQ-01",
        "version": 1,
        "owner": "POV",
        "status": "Active",
        "start": "2000-01-01",
        "end": "2099-12-31",
        "scope": {},
        "weights": {
            "Supplier": [30, 25, 30, 15],
            "Product": [25, 25, 35, 15],
            "Confidence": [40, 30, 20, 10],
        },
        "high": 70.0,
        "product_high": 70.0,
        "count": 2,
        "override": True,
        "sla": 7,
        "low": 70.0,
        "target": 95.0,
        "required": REQUIRED.copy(),
        "expected": {"FG": "PQC AQL Customer Machine Lab", "CPT": "PQC AQL IQC Machine Lab"},
        "rules": {
            k: {
                "mode": "Severity" if k in ("Safety/legal", "Shortage") else "Absolute",
                "operator": ">=",
                "threshold": v,
                "weeks": 12,
                "percentile": 90.0,
                "sigma": 2.0,
            }
            for k, (_, v) in METRICS.items()
        },
    }


def validate(c):
    if not isinstance(c, dict) or set(c) != set(defaults()):
        raise ValueError("Invalid profile")
    if not all(isinstance(c[k], str) and c[k].strip() and len(c[k]) <= 80 for k in ("id", "owner")):
        raise ValueError("Rule ID / owner")
    if not isinstance(c["version"], int) or c["version"] < 1 or not isinstance(c["scope"], dict):
        raise ValueError("Version / scope")
    if c["status"] not in ("Active", "Draft", "Retired") or not date(1900, 1, 1) <= date.fromisoformat(
        c["start"]
    ) <= date.fromisoformat(c["end"]) <= date(2200, 1, 1):
        raise ValueError("Status / effective dates")
    for k, choices in (
        ("weights", defaults()["weights"]),
        ("required", SOURCES),
        ("expected", ["FG", "CPT"]),
        ("rules", METRICS),
    ):
        if not isinstance(c[k], dict) or set(c[k]) != set(choices):
            raise ValueError(k)
    for key, weights in c["weights"].items():
        if (
            not isinstance(weights, list)
            or len(weights) != 4
            or any(not 0 <= v <= 100 for v in weights)
            or abs(sum(weights) - 100) > 1e-6
        ):
            raise ValueError(key + " · Σ = 100%")
    if not set(c["scope"]).issubset(SCOPE) or not all(isinstance(v, str) and v for v in c["scope"].values()):
        raise ValueError("Scope")
    if not (
        0 <= c["low"] <= c["target"] <= 100
        and 0 < c["high"] <= 100
        and 0 < c["product_high"] <= 100
        and 1 <= c["count"] <= 4
        and 1 <= c["sla"] <= 3650
        and isinstance(c["override"], bool)
    ):
        raise ValueError("Thresholds")
    for source, cols in c["required"].items():
        if not cols.split() or len(cols.split()) != len(set(cols.split())) or set(cols.split()) - set(FIELDS):
            raise ValueError(source + " · mandatory fields")
    for nature, sources in c["expected"].items():
        if not expected(sources) or expected(sources) - set(SOURCES):
            raise ValueError(nature + " · expected sources")
    for key, r in c["rules"].items():
        if (
            set(r) != set(defaults()["rules"][key])
            or r["mode"] not in MODES
            or r["operator"] not in (">", ">=")
            or not 0 < r["threshold"] <= 1e12
            or not 0 < r["percentile"] <= 100
            or not 2 <= r["weeks"] <= 104
            or not 0 <= r["sigma"] <= 10
        ):
            raise ValueError(key)


def expected(names):
    return {name.replace("End_QC", "End QC") for name in names.replace("End QC", "End_QC").split()}


def filter_rows(f, selected):
    for col, values in selected.items():
        if values:
            f = f[f[col].isin(values)]
    return f


def active_profile(profiles, selected, today):
    # More specific settings apply only to a matching single-valued selection.
    # Never silently apply a supplier override to a community comparison.
    choices = [
        p
        for p in profiles
        if p["status"] == "Active"
        and p["start"] <= str(today)[:10] <= p["end"]
        and all(selected.get(k) == [v] for k, v in p["scope"].items())
    ]
    return max(choices, key=lambda p: (len(p["scope"]), p["version"]), default=defaults())


def ratio(n, d):
    return n.div(d.where(d.gt(0))) * 100


def machine_keys(f):
    # Sensor identity is available for batch-enabled feeds only.
    keys = ["supplier", "product", "process", "spec", "unit"]
    if "machine" in f:
        keys += ["machine", "line"]
    return keys


def prepare(f, today, *, copy=True):
    f = f.copy(deep=copy)
    future = f.date.dt.normalize().gt(pd.Timestamp(today))
    if "unit_cost" in f:
        matched = f.source.isin(["Customer", "Component"]) & f.unit_cost.ge(0) & f.nc.ge(0) & f.nqc.isna()
        f.loc[matched, "nqc"] = f.loc[matched, "nc"] * f.loc[matched, "unit_cost"]
    f["raw_date"] = f.date
    f.loc[future, "flag"] = "Future date excluded"
    f.loc[future, "date"] = pd.NaT
    f["week"] = f.date.dt.to_period("W-SUN").dt.start_time
    f["days"] = (pd.Timestamp(today) - f.date.dt.normalize()).dt.days
    f["trace_ok"] = (f.supplier.ne("") & f[TRACE].ne("").any(axis=1) & f["product"].ne("")).astype(bool)
    src = f.source
    result = f.result.str.upper()
    passed = result.isin(["OK", "PASS", "合格", "YES"])
    failed = result.isin(["NG", "NOK", "NO", "FAIL", "不合格", "KO"])
    f["fail"] = failed.astype(float).where(passed | failed)
    f["alarm"] = f.safety.str.lower().isin(["yes", "true", "1", "是"]) | f.legal.str.lower().isin(
        ["yes", "true", "1", "是"]
    )
    f["short"] = f.shortage.str.lower().isin(["yes", "true", "1", "是"])
    machine = src.eq("Machine") & f.measured.notna() & f.flag.eq("")
    valid = machine & (f.lower.notna() | f.upper.notna())
    f["outside"] = (f.measured.lt(f.lower) | f.measured.gt(f.upper)).astype(float).where(valid)
    f["drift"] = np.nan
    keys = machine_keys(f)
    # EWMA of each independent series, with the first 20 observations as baseline.
    seq = f[machine].sort_values(["date", "timestamp", "row"])
    for _, group in seq.groupby(keys, sort=False):
        if len(group) <= 20:
            continue
        base = group.measured.iloc[:20]
        if base.std() <= 0:
            continue
        avg = group.measured.ewm(alpha=0.2, adjust=False).mean().iloc[20:]
        f.loc[avg.index, "drift"] = (abs(avg - base.mean()) > 3 * base.std() * (0.2 / 1.8) ** 0.5).astype(
            float
        )
    f["event"] = (
        failed
        | f.nc.gt(0)
        | f.defects.gt(0)
        | f.rework.gt(0)
        | f.note.str.startswith("Exception log")
        | f.outside.eq(1)
    )
    f["defect_family"] = f.defect.where(f.event, "")
    f["defect_family"] = f.defect_family.replace({"0": "", "-": "", "无": ""})
    return f


def quality_fields(f, c):
    """Calculate missing cells once, for the same fields used in the evidence view."""
    missing = []
    counts = pd.Series(0, index=f.index, dtype=int)
    total = f.source.map({s: len(set(v.split())) for s, v in c["required"].items()})
    columns = sorted(set(" ".join(c["required"].values()).split()) | {"source"})
    for src, data in f[columns].groupby("source"):
        for col in sorted(set(c["required"][src].split())):
            s = data[col]
            mask = s.isna() | s.eq("")
            if mask.any():
                counts.loc[data.index] += mask.astype(int)
                missing.append({"Source": src, "Field": col, "Missing": int(mask.sum()), "Rows": len(data)})
    return counts, total, pd.DataFrame(missing, columns=["Source", "Field", "Missing", "Rows"])


def confidence(f, c, by):
    g = f.groupby(by, sort=False)
    a = g[["missing", "required_count", "trace_ok", "fresh"]].sum()
    comp = pd.DataFrame(index=a.index)
    comp["Mandatory"] = 100 - ratio(a.missing, a.required_count)
    comp["Traceability"] = ratio(a.trace_ok, g.size())
    comp["Freshness"] = ratio(a.fresh, g.size())
    need = {k: expected(v) for k, v in c["expected"].items()}
    # Evaluate coverage separately for each entity; one supplier cannot fill another's gaps.
    pairs = f[list(dict.fromkeys(by + ["nature", "source"]))].drop_duplicates()
    pairs = pairs.copy()
    pairs["covered"] = [int(s in need[n]) for n, s in zip(pairs.nature, pairs.source)]
    full = pairs.drop_duplicates(list(dict.fromkeys(by + ["nature"]))).copy()
    full["expected"] = full.nature.map({k: len(v) for k, v in need.items()})
    comp["Coverage"] = ratio(pairs.groupby(by).covered.sum(), full.groupby(by).expected.sum())
    comp["Confidence"] = comp[list(CONF)].dot(np.array(c["weights"]["Confidence"]) / 100)
    return comp


def period_table(f):
    d = f.groupby("source").agg(
        Start=("date", "min"),
        End=("date", "max"),
        Days=("days", "min"),
        Rows=("source", "size"),
        Dated=("date", "count"),
    )
    for k in ("Start", "End"):
        d[k] = d[k].dt.strftime("%Y-%m-%d").fillna("—")
    return d.reset_index()


def component_ppm(f):
    """PO × item denominator, counted once. Never extrapolate uncovered returns."""
    d = f[f.source.eq("Component")]
    keys = ["supplier", "component_po", "model"]
    ok = d.po_qty.gt(0) & d.nc.ge(0) & d[keys].ne("").all(axis=1)
    qty = d[ok].drop_duplicates(keys).po_qty.sum()
    ppm = 1e6 * d.nc.sum() / qty if len(d) and ok.all() and qty > 0 else np.nan
    return ppm, int(ok.sum()), len(d), qty


def metabase(f):
    z = pd.DataFrame(index=f.index)

    def pair(key, mask, numerator, denominator):
        valid = mask & numerator.ge(0) & denominator.gt(0)
        z[key] = numerator.where(valid)
        z[key + " base"] = denominator.where(valid)

    def flag(key, mask, values):
        z[key] = values.where(mask)
        z[key + " base"] = z[key].notna().astype(int)

    aql = f.source.eq("AQL")
    factory = f.source.isin(["PQC", "End QC"]) & ~f.note.str.contains("First-piece")
    pair("Defect %", factory, f.defects, f.inspected)
    pair("Rework %", factory, f.rework, f.inspected)
    pair("AQL defect %", aql, f.defects, f.inspected)
    flag("AQL fail %", aql, f.fail)
    for label in ("Factory", "Decathlon"):
        flag(label + " fail", aql & f.inspection.eq(label), f.fail)
    iqc = f.source.eq("IQC") & f.role.eq("Customer signal")
    pair("IQC %", iqc & f.get("iqc_comparable", True), f.defects, f.inspected)
    z["IQC exceptions"] = f.event.astype(float).where(iqc & f.note.str.startswith("Exception log"))
    flag("Machine NG %", f.source.eq("Machine"), f.fail)
    flag("Out of spec %", f.source.eq("Machine"), f.outside)
    flag("Drift %", f.source.eq("Machine"), f.drift)
    flag("Lab fail %", f.source.eq("Lab"), f.fail)
    z["NC qty"], z["Returns"], z["NQC"] = f.nc, f.returns, f.nqc
    z["Safety/legal"] = f.alarm.astype(float).where(f.safety.ne("") | f.legal.ne(""))
    z["Shortage"] = f.short.astype(float).where(f.shortage.ne(""))
    return z


def aggregate(z, keys):
    a = z.groupby(keys, sort=False).sum(min_count=1)
    for col in list(a):
        if col.endswith(" base"):
            a[col[:-5]] = ratio(a[col[:-5]], a.pop(col))
    a["Gap pp"] = (a["Factory fail"] - a["Decathlon fail"]).abs()
    return a


def kpis(f):
    if f.empty:
        return pd.Series(dtype=float)
    x = aggregate(metabase(f), np.zeros(len(f))).iloc[0].copy()
    x["AQL pass %"] = 100 - x["AQL fail %"]
    if "iqc_comparable" in f:
        x["IQC pass %"] = 100 * (1 - f.loc[f.source.eq("IQC"), "fail"].mean())
    x["Stability %"] = 100 - x["Out of spec %"]
    x["PPM"] = component_ppm(f)[0]
    return x


def time_views(f):
    d = f.dropna(subset=["week"])
    if d.empty:
        return {}
    w = d.week.max()
    return {
        "WK": d[d.week.eq(w)],
        "WK −1": d[d.week.eq(w - pd.Timedelta(days=7))],
        "YTD": d[d.date.dt.year.eq(d.date.max().year)],
    }


def thresholds(c, values, f, by, z):
    limits = pd.DataFrame(index=values.index)
    basis = values.copy()
    weekly = None
    for metric, r in c["rules"].items():
        mode = r["mode"]
        if mode in ("Baseline + σ", "Weekly change"):
            if weekly is None:
                weekly = aggregate(z, [f[k] for k in by] + [f.week])
            x = weekly[metric].dropna().reset_index()
            if x.empty:
                basis[metric], limits[metric] = np.nan, np.nan
                continue
            x = x.sort_values("week")
            end = x.groupby(by).week.transform("max")
            curr = x[x.week.eq(end)].set_index(by)[metric]
            prev = x[x.week.lt(end) & x.week.ge(end - pd.to_timedelta(r["weeks"] * 7, unit="D"))]
            if mode == "Weekly change":
                last = x[x.week.eq(end - pd.Timedelta(days=7))].set_index(by)[metric]
                basis[metric], limits[metric] = curr - last, r["threshold"]
            else:
                prior = prev.groupby(by)[metric]
                basis[metric], limits[metric] = curr, prior.mean() + r["sigma"] * prior.std()
        elif mode == "Community percentile":
            limits[metric] = values.groupby(level="community")[metric].transform(
                "quantile", q=r["percentile"] / 100
            )
        else:
            limits[metric] = r["threshold"]
    return basis, limits


def rank(f, c, kind):
    by = KEYS[kind]
    # Avoid copying all trace columns for every ranking.
    keep = list(
        dict.fromkeys(
            by
            + [
                "source",
                "note",
                "inspection",
                "supplier",
                "role",
                "nature",
                "week",
                "missing",
                "required_count",
                "trace_ok",
                "fresh",
                "alarm",
                "short",
                "defect_family",
                "fail",
                "inspected",
                "defects",
                "rework",
                "event",
                "outside",
                "drift",
                "nc",
                "returns",
                "nqc",
                "safety",
                "legal",
                "shortage",
                "iqc_comparable",
            ]
        )
    )
    valid = f[by].ne("").all(axis=1)
    f = f[[k for k in keep if k in f]]
    if not valid.all():
        f = f[valid]
    g = f.groupby(by, sort=False)
    z = metabase(f)
    values = aggregate(z, [f[k] for k in by])
    result = confidence(f, c, by)
    basis, limits = thresholds(c, values, f, by, z)
    scores, breaches = {}, {}
    for metric, rule in c["rules"].items():
        v, limit = basis[metric], limits[metric]
        hit = v.gt(limit) if rule["operator"] == ">" else v.ge(limit)
        hit &= v.gt(0)
        breaches[metric] = hit
        normalized = (50 * v / limit.where(limit.gt(0))).clip(0, 100)
        direct = rule["mode"] == "Severity"
        flag_score = hit.astype(float) * 100
        score = flag_score if direct else normalized.where(limit.gt(0), flag_score)
        scores[metric] = score.where(v.notna() & limit.notna())
    scored, abnormal = pd.DataFrame(scores), pd.DataFrame(breaches)
    for group, weight in zip(GROUPS, c["weights"][kind]):
        keys = [m for m, (src, _) in METRICS.items() if src == group]
        result[group] = scored[keys].max(axis=1)
        result[group + " pts"] = result[group] * weight / 100
        result[group + " hit"] = abnormal[keys].any(axis=1)
    result["Signals"] = result[[s + " hit" for s in GROUPS]].sum(axis=1)
    result["Raw"] = result[[s + " pts" for s in GROUPS]].sum(axis=1, min_count=1)
    result["Score"] = result.Raw * (result.Confidence / 100 if kind == "Supplier" else 1.0)
    result["Override"] = g.alarm.max() & c["override"]
    high = result.Score.ge(c["high" if kind == "Supplier" else "product_high"]) | result.Override
    if kind == "Supplier":
        high |= result.Signals.ge(c["count"])
    result["High"] = high
    result["Validation"] = result.Confidence.lt(c["low"])
    result["Rows"] = g.size()
    result["Suppliers"] = f.supplier.replace("", np.nan).groupby([f[k] for k in by]).nunique()
    issues = f[f.defect_family.ne("")].groupby(by + ["defect_family"]).size()
    if len(issues):
        result["Top defect"] = (
            issues.sort_values(ascending=False).reset_index().drop_duplicates(by).set_index(by).defect_family
        )
    else:
        result["Top defect"] = ""
    result["Top defect"] = result["Top defect"].fillna("")
    result["Source role"] = g.role.agg(lambda s: " / ".join(sorted(set(s))))
    result["Rule"] = c["id"]
    result["Version"] = "v" + str(c["version"])
    result = result.sort_values(["High", "Score", "Rows"], ascending=False)
    return result, basis, limits, abnormal


def analyze(f, c):
    # Derived columns only. Input columns are never mutated.
    f = f.copy(deep=False)
    f["missing"], f["required_count"], gaps = quality_fields(f, c)
    f["fresh"] = f.days.between(0, c["sla"])
    f["all"] = 1
    overview = confidence(f, c, ["all"]).iloc[0].copy()
    ranks = {kind: rank(f, c, kind) for kind in KEYS}
    # Global coverage is the mean across supplier entities, including those with no process data.
    suppliers = ranks["Supplier"][0]
    if len(suppliers):
        overview["Coverage"] = suppliers.Coverage.mean()
        overview["Confidence"] = np.dot(overview[list(CONF)], c["weights"]["Confidence"]) / 100
    return f, overview, gaps, ranks
