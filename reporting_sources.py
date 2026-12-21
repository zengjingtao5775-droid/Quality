"""Build one auditable row per quality observation, without artificial joins."""

from pathlib import Path

import numpy as np
import pandas as pd

from dashboard_scope import SUPPLIER_PRODUCT_TYPES
from quality_graph import extract_decathlon_model

TU = Path("TU database/ZX Database")
BME = Path("BME Database")
FSD = BME / "FSD/FSD P2 data input.xlsx"
NC = BME / "Customer/non_conforms_export_22062026.xlsx"
TEXT_FIELDS = [
    "source",
    "file",
    "sheet",
    "record",
    "community",
    "dpp",
    "nature",
    "supplier",
    "fg",
    "material",
    "role",
    "cc",
    "model",
    "name",
    "product",
    "family",
    "process",
    "line",
    "inspector",
    "inspection",
    "sampling",
    "po",
    "workorder",
    "component_po",
    "trace",
    "batch",
    "defect",
    "result",
    "decision",
    "safety",
    "shortage",
    "legal",
    "unit",
    "spec",
    "note",
    "flag",
]
NUM_FIELDS = ["inspected", "defects", "rework", "nc", "nqc", "po_qty", "measured", "lower", "upper"]
TRACE = ["po", "workorder", "component_po"]
SOURCES = ["PQC", "End QC", "AQL", "IQC", "Machine", "Lab", "Rework", "Component", "Customer"]


def clean(s):
    return (
        s.astype("string")
        .fillna("")
        .astype(str)
        .str.strip()
        .str.replace(r"(?<=\d)\.0$", "", regex=True)
        .replace(["None", "nan", "NaT", "Unrecorded", "#REF!", "#N/A"], "")
    )


def number(s):
    return pd.to_numeric(s.astype(str).str.replace(",", "", regex=False), errors="coerce")


def inputs(root):
    paths = list((root / TU).rglob("*.xlsx")) + list((root / TU).rglob("*.csv"))
    paths += list((root / BME).rglob("*.xls*"))
    return tuple(
        sorted((str(p.relative_to(root)), p.stat().st_mtime_ns) for p in paths if not p.name.startswith("~$"))
    )


def textile(root):
    factory = TU / "Factory data"
    pqc = []
    for name in ("05.7-06.6检验数据.xlsx", "ZX PQC End of line data.xlsx"):
        path = factory / name
        if not (root / path).exists():
            continue
        d = pd.read_excel(root / path)
        pqc.append(
            pd.DataFrame(
                {
                    "file": str(path),
                    "sheet": "导出数据",
                    "row": d.index + 2,
                    "record": d.检验记录编号,
                    "source": d.质检类型.map({"中间检验": "PQC", "成品检验": "End QC"}),
                    "date": d.检验日期,
                    "workorder": d.工单,
                    "line": d.车间,
                    "process": d.不良工序,
                    "cc": d.款式,
                    "model": d.颜色.map(extract_decathlon_model),
                    "name": d.颜色,
                    "inspected": d.检验数量,
                    "defects": d.疵点个数,
                    "defect": d.疵点类型,
                    "unit": "pcs",
                    "supplier": "ZX",
                    "family": "Gloves",
                    "nature": "FG",
                }
            )
        )
    if pqc:
        d = pd.concat(pqc, ignore_index=True)
        yield d.loc[d.source.notna() & (~d.record.duplicated() | d.record.isna())].copy()

    path = TU / "Decathlon PS data/ZX_FQC_normalized_snapshot.csv"
    if (root / path).exists():
        d = pd.read_csv(root / path, dtype=str)
        issues = d[["gtd_issue", "visual_issue", "functional_issue", "liner_issue", "size_issue"]]
        yield pd.DataFrame(
            {
                "file": str(path),
                "sheet": "CSV",
                "row": d.index + 2,
                "record": d.record_id,
                "source": "AQL",
                "date": pd.to_datetime(d.date, utc=True, errors="coerce")
                .dt.tz_convert("Asia/Shanghai")
                .dt.tz_localize(None),
                "inspection": "Decathlon",
                "inspector": d.inspector,
                "sampling": d.order_type,
                "po": d.po,
                "cc": d.cc,
                "model": d.model.map(extract_decathlon_model),
                "name": d.model,
                "result": d.result,
                "po_qty": d.po_qty,
                "inspected": d.sampling_size,
                "defects": d.defect_qty,
                "unit": "pcs",
                "defect": issues.fillna("").agg(" / ".join, axis=1).str.strip(" /"),
                "supplier": "ZX",
                "family": "Gloves",
                "nature": "FG",
            }
        )

    path = factory / "2026年原辅料不合格记录.xlsx"
    if (root / path).exists():
        for sheet in ("辅料不良明细记录", "主料不良明细记录"):
            d = pd.read_excel(root / path, sheet, header=1).dropna(subset=["质量问题点"])
            yield pd.DataFrame(
                {
                    "file": str(path),
                    "sheet": sheet,
                    "row": d.index + 3,
                    "source": "IQC",
                    "date": d.检验日期,
                    "supplier": d.供应商,
                    "material": d.供应商,
                    "fg": "ZX",
                    "nature": "CPT",
                    "name": d.材料名称,
                    "defect": d.质量问题点,
                    "result": d.结论,
                    "batch": d.批次,
                    "unit": d.单位,
                    "lot_qty": d.数量,
                    "note": "Exception log · lot quantity only",
                }
            )

    for path in sorted((root / TU / "Decathlon Customer data").glob("1*Model*All KPIs*.csv"))[:1]:
        d = pd.read_csv(path, encoding="utf-16", sep="\t", dtype=str)
        d = d[d.Model.map(extract_decathlon_model).ne("")]
        yield pd.DataFrame(
            {
                "file": str(path.relative_to(root)),
                "sheet": "CSV",
                "row": d.index + 2,
                "source": "Customer",
                "supplier": "ZX",
                "nature": "FG",
                "model": d.Model.map(extract_decathlon_model),
                "name": d["Product Name"],
                "family": "Gloves",
                "returns": number(d["N0 Qty returned"]),
                "nqc": number(d["N0 NQC"]),
                "note": "N0 snapshot · undated · returns, not component NC",
            }
        )


def component_issues(root):
    d = pd.read_excel(root / NC)
    supplier = clean(d["Component supplier"]).replace(
        {"Tianjin Fuji-Ta Sports Goods C": "FSD", "TEKTRO TECHNOLOGY CORP.": "TEKTRO"}
    )
    x = pd.DataFrame(
        {
            "file": str(NC),
            "sheet": "Sheet1",
            "row": d.index + 2,
            "community": "BME",
            "source": "Component",
            "date": pd.to_datetime(
                d.Year.astype(str) + "-W" + d.Week.astype(str) + "-1", format="%G-W%V-%u", errors="coerce"
            ),
            "supplier": supplier,
            "material": d["Component supplier"],
            "fg": d["Assembly supplier"],
            "dpp": d["Component DPP"],
            "nature": "CPT",
            "model": clean(d["Non conform item code"]),
            "name": d["Model Code Name"],
            "nc": d["Non conform Quantities"],
            "nqc": d.Nqc,
            "defect": d["Defect Code"],
            "component_po": clean(d["Component PO"]),
            "decision": d["Prod com Decision"],
            "safety": d["Safety risk"],
            "shortage": d["Shortage risk"],
            "note": "ISO week · Monday",
        }
    )
    if (root / FSD).exists():
        po = pd.read_excel(root / FSD, "Order_Frame(260625)")
        po = po[clean(po["Sub Contractor"]).str.contains(r"TIANJIN\s*FUJI|FUJI[- ]?TA", case=False)].copy()
        po["component_po"], po["model"] = clean(po["Order number"]), clean(po["Item Code"])
        po = po[po.component_po.ne("") & po.model.ne("")]
        qty = po.groupby(["component_po", "model"])["Ordered Qty"].sum(min_count=1)
        x = x.join(qty.rename("po_qty"), on=["component_po", "model"])
        x.loc[x.supplier.ne("FSD"), "po_qty"] = np.nan
    return x


def bike(root, e):
    d = e.copy().reset_index(drop=True)
    cmw = d.supplier.eq("CMW")
    inbound = cmw & d.stage.eq("IQC")
    factory = cmw & ~inbound
    work = cmw & d.stage.isin(["AQL", "MACHINE"])
    material = (
        clean(d.material_supplier).str.replace("（", "(", regex=False).str.replace("）", ")", regex=False)
    )
    material = material.str.replace(r"\s+\(", "(", regex=True).replace(
        {"0": "", "TEKTRO(伟成)": "TEKTRO", "FSD(富士达)": "FSD"}
    )
    source = d.stage.replace({"DKL": "AQL", "MACHINE": "Machine", "REWORK": "Rework", "LAB": "Lab"})
    # A stability-only measurement cannot stand in for a tested unit.
    continuous = d.supplier.eq("TEKTRO") & d.stage.eq("PQC")
    source.loc[continuous] = "Machine"
    rework = source.eq("Rework")
    supplier = d.supplier.mask(inbound, material)
    x = pd.DataFrame(
        {
            "community": "BME",
            "file": d.source_file,
            "sheet": d.source_sheet,
            "row": d.source_row,
            "source": source,
            "date": d.date,
            "timestamp": d.event_timestamp,
            "trace": d.trace_number,
            "model": d.model_item_code,
            "name": d.item_name,
            "supplier": supplier,
            "fg": d.supplier.where(cmw),
            "material": material.where(inbound, d.supplier.where(~cmw)),
            "family": d.family,
            "nature": d.supplier.map(SUPPLIER_PRODUCT_TYPES).mask(inbound, "CPT"),
            "po": d.order_po.where(~cmw & source.isin(["AQL", "IQC"])),
            "component_po": d.order_po.where(inbound),
            "workorder": d.order_po.where(work | continuous),
            "batch": d.order_po.where(source.eq("Lab")),
            "record": d.order_po.where(rework),
            "process": d.process,
            "line": d.source_sheet.where(cmw & source.eq("AQL")),
            "inspection": d.stage.map({"AQL": "Factory", "DKL": "Decathlon"}),
            "defect": d.issue_driver.replace(["Inspection result", "No recorded NOK control"], ""),
            "result": d.result,
            "inspected": d.inspected_qty.mask(rework | continuous),
            "defects": d.defect_qty.mask(rework | continuous),
            "rework": d.defect_qty.where(rework),
            "spec": d.spec_text,
            "lower": d.spec_low,
            "upper": d.spec_high,
            "measured": d.measured_value,
            "unit": d.unit,
            "flag": d.data_quality_flag,
            "note": d.metric_scope,
        }
    )
    x.loc[factory & rework, "model"] = clean(x.loc[factory & rework, "model"]).where(
        clean(x.loc[factory & rework, "model"]).str.fullmatch(r"[\w.-]+"), ""
    )
    x.loc[source.eq("Lab") & supplier.eq("TEKTRO"), "model"] = "Q13RS"
    for sheet, header in [("AQL inspecation", 2), ("DKL inspection", 3)]:
        mask = d.supplier.eq("FSD") & d.source_sheet.eq(sheet)
        if not mask.any():
            continue
        raw = pd.read_excel(root / FSD, sheet, header=header)
        raw.index += header + 2
        ids = d.loc[mask, "source_row"]
        for field, col in [("po", 7), ("inspector", 3), ("sampling", 8), ("po_qty", 14 if header == 2 else 15)]:
            values = ids.map(raw.iloc[:, col])
            x.loc[mask, field] = (number(values) if field == "po_qty" else clean(values)).values
        x.loc[mask, "note"] = "ISO week · Monday"
    # Do not turn an unrecorded NC count or inspection result into a pass.
    x.loc[cmw & source.eq("AQL") & clean(d.result).eq("") & d.defect_qty.eq(0), "defects"] = np.nan
    return x


def build_evidence(root, events):
    tu = [f.assign(community="TU") for f in textile(root)]
    frames = tu + [bike(root, events)]
    if (root / NC).exists():
        frames.append(component_issues(root))
    f = pd.concat(frames, ignore_index=True)
    for col in TEXT_FIELDS:
        f[col] = clean(f[col]) if col in f else ""
    for col in NUM_FIELDS:
        f[col] = number(f[col]) if col in f else np.nan
    for col in ("returns", "lot_qty", "timestamp"):
        if col not in f:
            f[col] = np.nan
    f["row"] = f.row.astype("Int64")
    f["defect"] = f.defect.replace({"0": "", "-": "", "/": "", "无": ""})
    f["date"] = pd.to_datetime(f.date, format="mixed", errors="coerce")
    f["cc"] = f.cc.where(f.cc.str.fullmatch(r"\d{6}"), "")
    f["fg"] = f.fg.mask(f.nature.eq("FG"), f.supplier)
    f["role"] = np.where(
        f.source.isin(["Component", "Customer"]) | (f.source.eq("IQC") & f.fg.ne("")),
        "Customer signal",
        "Process",
    )
    # Only extend an identity when the source key resolves to one unique value.
    for col, keys in [("dpp", ["community", "supplier"]), ("cc", ["community", "supplier", "model"])]:
        ref = f[f[col].ne("") & f[keys].ne("").all(axis=1)]
        ref = ref[keys + [col]].drop_duplicates().drop_duplicates(keys, keep=False)
        mapped = f[keys].join(ref.set_index(keys)[col], on=keys)[col]
        f[col] = f[col].mask(f[col].eq(""), mapped).fillna("")
    f["product"] = f.model
    f.loc[f["product"].eq("") & f.source.eq("IQC"), "product"] = f.name
    f["family"] = f.family.mask(f.family.eq(""), f.name)
    # Keep raw text even when the pilot dictionary has a single exact candidate.
    from quality_graph_seed import ZX_ALIASES

    f["category_candidate"] = ""
    for stage, alias in ZX_ALIASES.items():
        mask = f.community.eq("TU") & f.source.replace({"AQL": "FQC", "End QC": "PQC"}).eq(stage)
        f.loc[mask, "category_candidate"] = f.loc[mask, "defect"].map(alias).fillna("")
    return f
