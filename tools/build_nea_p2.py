"""Compile a Drive download of Raw data from NEA. Never publish the workbooks.

Run from the repo root: python tools/build_nea_p2.py DRIVE.zip OUTPUT_DIRECTORY
Read-only offline adapter. Reject unexpected suppliers/headers, incomplete pairs and
broken report keys rather than silently losing rows on refresh.
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import date
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import openpyxl
import pandas as pd
from openpyxl.utils import range_boundaries

# Catalog key is the supplier name in the collection register, not the free-text
# 'Supplier' column (some plants put styles or their own internal codes there).
BOOKS = {
    "CHISAGE_HN_60986": "Chisage HN",
    "GROUP_FU_72809": "GROUP FU",
    "HUILU_61405": "HUILU",
    "JASAN": "Jasan",
    "LAOSHAN_MINERAL_WATER_259327": "Laoshan Mineral Water (259327)",
    "MAGENE_49217": "Magene",
    "OTIS_248995": "Otis",
    "SEMS_72784": "SEMS",
    "SOUTH_CHINA_76438": "South China",
    "STG_48136": "STG",
    "UNITEX_JL": "Unitex",
    "XINGXING_70843_Mapped": "XINGXING",
}
PREFIX = "P2_Quality_data_import_SOP_"
LIST = "List of suppliers P2.xlsx"
ORIGINAL = PREFIX + "XINGXING_70843.xlsx"
STAGES = {
    "IQC": "IQC",
    "PQC": "PQC",
    "AQL_supplier": "AQL",
    "AQL_DKL": "AQL",
    "Machine_data": "Machine",
    "Supplier_lab_test": "Lab",
}
SIGNATURE = {
    "IQC": {0: "Reporting Date", 2: "Material supplier", 6: "Inspected Result", 10: "Inspected qty"},
    "PQC": {0: "Inspection Date", 2: "Model code", 6: "inspected qty", 8: "defect qty"},
    "AQL": {0: "Inspection Date", 2: "PO No.", 5: "Inspected qty", 6: "inspected results"},
    "Machine": {0: "Inspection Date", 3: "Model code", 13: "Inspection result"},
    "Lab": {0: "Report Released Date", 6: "Report NO.", 8: "Test result"},
}
EMPTY = {
    "",
    "-",
    "--",
    "—",
    "/",
    "//",
    "NA",
    "N/A",
    "N.A.",
    "N/A.",
    "NONE",
    "NULL",
    "NAN",
    "无数据",
    "无信息",
    "未填",
    "无记录",
    "未提供",
    "待定",
    "暂无",
    "#N/A",
    "#REF!",
    "#VALUE!",
    "#DIV/0!",
    "#NAME?",
}
CONTACT = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+|(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)")
TEXT = [
    "source",
    "file",
    "sheet",
    "community",
    "dpp",
    "nature",
    "supplier",
    "fg",
    "material",
    "role",
    "model",
    "product",
    "name",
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
    "unit",
    "spec",
    "note",
    "flag",
    "cc",
    "record",
    "machine",
]
NUM = ["inspected", "defects", "rework", "po_qty", "lower", "upper", "lot_qty"]


@lru_cache(maxsize=65536)
def clean(x):
    if x is None:
        return ""
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    s = str(x).strip()
    return "" if s.upper() in EMPTY else CONTACT.sub("[redacted]", s)


@lru_cache(maxsize=65536)
def qty(x):
    s = clean(x)
    if re.fullmatch(r"-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", s):
        return float(s.replace(",", ""))
    return None


def count(x):
    v = qty(x)
    return v if v is not None and v >= 0 else None


@lru_cache(maxsize=20000)
def day(x):
    if isinstance(x, date):
        return x.strftime("%Y-%m-%d") if x.year >= 2000 else None
    m = re.fullmatch(r"(20\d\d)[-./年]?(\d\d?)[-./月]?(\d\d?)(?:日|[T ]\d\d?:\d\d[:.0-9]*)?", clean(x))
    if m:
        try:
            return date(*map(int, m.groups())).isoformat()
        except ValueError:
            pass
    return None


def verdict(v):
    v = clean(v).upper()
    if v in {"PASS", "OK", "合格"}:
        return "PASS"
    if v in {"FAIL", "NG", "不合格", "NOK", "验退"}:
        return "FAIL"
    return ""


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def records(sheet, start, width):
    for row, values in enumerate(sheet.iter_rows(min_row=start, max_col=width, values_only=True), start):
        if any(x is not None and str(x).strip() for x in values):
            yield row, values


def column_ranges(book, sheet):
    # Read merged regions without loading thousands of styled blank cells.
    xml = book.read(sheet._worksheet_path)
    return [
        range_boundaries(a.decode())
        for a in re.findall(rb'<(?:\w+:)?mergeCell\b[^>]*\bref="([A-Z0-9:]+)"', xml)
    ]


def expanded(book, sheet, src):
    raw = dict(records(sheet, 3, 20))
    cols = SIGNATURE[src]
    header = next(sheet.iter_rows(max_row=1, max_col=20, values_only=True))
    for i, name in cols.items():
        require(
            clean(header[i]).casefold() == name.casefold(),
            f"Unexpected header in {sheet.title} column {i + 1}",
        )
    by_row = {i: list(v) for i, v in raw.items()}
    merged = {}
    for a, b, c, d in column_ranges(book, sheet):
        if a != c or a > 20 or b < 3 or b not in raw:
            continue
        for n in range(b + 1, d + 1):
            if n not in raw:
                continue
            if src == "PQC" and a == 7:
                merged[n] = b
            # Keep only one decision and one count per merged cell.
            if (src == "IQC" and a in {5, 6, 7, 9, 10, 11}) or (src == "PQC" and a in {7, 9, 12}):
                continue
            if by_row[n][a - 1] is None:
                by_row[n][a - 1] = raw[b][a - 1]
    return by_row, merged


def only(values):
    found = {clean(x) for x in values if clean(x)}
    return next(iter(found)) if len(found) == 1 else ""


def point(source, row, d, file, sheet, owner, register):
    meta = register[owner]
    out = {
        "source": source,
        "row": row,
        "date": day(d),
        "file": file,
        "sheet": sheet,
        "community": meta["community"] or "Unassigned",
        "dpp": meta["code"],
        "family": meta["process"],
        "supplier": owner,
        "fg": owner,
        "nature": "FG",
        "role": "Process",
    }
    if not out["date"]:
        out["flag"] = "Date not assigned"
        out["date_text"] = clean(d)
    return out


def observation(r, x, inspectors):
    v = [clean(a) for a in x]
    src = r["source"]

    def person(s):
        # A nonreversible per-factory ordinal preserves field coverage, not names.
        if not s:
            return ""
        return inspectors.setdefault(s, f"QC-{len(inspectors) + 1:04d}")

    if src == "IQC":
        # Material identifiers are local to the receiving site.
        material = v[2]
        r.update(
            nature="CPT",
            supplier=f"{r['fg']} · {material}" if material else "",
            material=material,
            name=v[3],
            process=v[1],
            decision=v[6],
            role="Customer signal",
            defect=v[7],
            defects=count(x[8]),
            lot_qty=count(x[9]),
            inspected=count(x[10]),
            model=v[11],
            component_po=v[12],
            batch=v[13],
            unit=v[14],
            inspected_batches=count(x[4]),
            failed_batches=count(x[5]),
            expiry=v[15],
        )
        if v[11] or v[3]:
            r["product"] = r["fg"] + " · " + (v[11] or v[3])
    elif src == "PQC":
        station = bool(re.fullmatch(r"\d+车间|.*站", v[1]))
        r.update(
            workorder="" if station else v[1],
            model=v[2],
            process=v[3],
            line=v[4] or (v[1] if station else ""),
            inspector=person(v[5]),
            inspected=count(x[6]),
            defect=v[7],
            defects=count(x[8]),
            name=v[9] or v[10],
            rework=count(x[11]),
            vendor_model=v[12],
            item=v[10],
        )
        if station:
            r["station"] = v[1]
    elif src == "AQL":
        factory = r["sheet"].startswith("AQL_supplier")
        r.update(
            inspection="Factory" if factory else "Decathlon",
            inspector=person(v[1]),
            po=v[2],
            model=v[3],
            po_qty=count(x[4]),
            inspected=count(x[5]),
            decision=v[6],
            defect=v[7],
            defects=count(x[8]),
            name="" if factory else v[10],
            process="" if factory else v[11],
            vendor_model=v[9] if factory else v[12],
        )
    elif src == "Machine":
        r.update(
            workorder=v[2],
            model=v[3],
            machine=v[4],
            line=v[5],
            process=v[6],
            trace=v[7],
            spec=v[8],
            upper=qty(x[9]),
            lower=qty(x[10]),
            standard=v[11],
            unit=v[12],
            decision=v[13],
        )
    elif src == "Lab":
        r.update(
            model=v[2], item=v[3], stage=v[4], batch=v[5], record=v[6], process=v[7], decision=v[8], lab=v[10]
        )
    r["result"] = verdict(r.get("decision"))
    if r.get("defect") in {"0", "无", "没有", "无疵点"}:
        r["defect"] = ""
    if not r.get("product"):
        r["product"] = r.get("model", "")
    return r


def merge_samples(rows, merged):
    # One inspected lot may span several defect descriptions. Aggregate counts
    # before dividing. Preserve the source rows in the companion detail table.
    groups = defaultdict(list)
    for i in rows:
        groups[merged.get(i, i)].append(i)
    for i, members in groups.items():
        if len(members) == 1:
            continue
        target = rows[i]
        for k in ("defects", "rework"):
            vals = [rows[j][k] for j in members]
            target[k] = sum(vals) if None not in vals else None
        target["defect"] = " / ".join(dict.fromkeys(rows[j]["defect"] for j in members if rows[j]["defect"]))
        target["source_rows"] = ", ".join(map(str, members))
        for j in members[1:]:
            del rows[j]


def add_reports(w, sop, register, file, evidence, other, original):
    links = defaultdict(list)
    trace_keys = set()
    for _, x in records(w["AQL PO trace"], 2, 7):
        stage, i, k = x[:3]
        require(stage in ("AQL_supplier", "AQL_DKL") and (stage, i) not in trace_keys, "Duplicate PO trace")
        trace_keys.add((stage, i))
        r = sop[stage][i]
        require(r["po"] == clean(x[4]) or not r["po"], f"PO mismatch {i}")
        links[k].append(r)
        other.append(dict(r, record=k, source_row=x[3], order_text=clean(x[4]), kind="orders"))
    require(len(trace_keys) == sum(len(sop[s]) for s in ("AQL_supplier", "AQL_DKL")), "Unlinked PO")
    for i, x in records(w["AQL reports"], 2, 23):
        key = x[0]
        group = links.pop(key)
        require(len(group) == x[5] and len({g["inspection"] for g in group}) == 1, f"Broken report {key}")
        r = dict(group[0])
        factory = r["inspection"] == "Factory"
        sheet = "AQL-xingxing" if factory else "AQL-DKL"
        require(x[2] in original[sheet], f"Missing source report {key}")
        raw = original[sheet][x[2]]
        require(day(raw[4 if factory else 1]) == day(x[4]), f"Source report date changed {key}")
        model = only(g["model"] for g in group)
        cc = clean(x[7])
        r.update(
            row=i,
            sheet="AQL reports",
            record=key,
            trace=clean(x[1]),
            date=day(x[4]),
            po=" | ".join(dict.fromkeys(g["po"] for g in group if g["po"])),
            po_qty=count(x[8]),
            model=model,
            product=model,
            cc=cc if re.fullmatch(r"\d{6}", cc) else "",
            decision=clean(x[14]),
            result=verdict(x[14]),
            defect=clean(x[19]),
            defects=count(x[18]),
            inspected=None,
            sampling=clean(x[9]),
            planned=count(x[13]),
            note="Planned sample only",
            source_rows=f"{sheet} {x[2]}–{x[3]}",
            po_lines=x[5],
            recheck=clean(x[21]),
            critical=count(x[15]),
            major=count(x[16]),
            minor=count(x[17]),
        )
        evidence.append(r)
    require(not links, "Orphaned AQL orders")


def frame(rows):
    f = pd.DataFrame(rows)
    for key in sorted(set(TEXT + NUM) - set(f.columns)):
        f[key] = None
    for key in f:
        if key in NUM or key in (
            "row",
            "inspected_batches",
            "failed_batches",
            "po_lines",
            "planned",
            "critical",
            "major",
            "minor",
        ):
            f[key] = pd.to_numeric(f[key], errors="raise")
        else:
            f[key] = f[key].fillna("").astype(str)
    return f


def load_book(data):
    return openpyxl.load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)


def build(path, folder, as_of):
    archive = ZipFile(path)
    files = {Path(n).name: n for n in archive.namelist() if n.lower().endswith(".xlsx")}
    expected = {PREFIX + k + ".xlsx" for k in BOOKS} | {LIST, ORIGINAL}
    require(
        set(files) == expected and len(files) == len(archive.namelist()),
        "Reconcile Drive inventory before import",
    )

    def read(name):
        return archive.read(files[name])

    catalog = load_book(read(LIST))
    register = {}
    for row, v in records(catalog["List of suppliers P2"], 2, 8):
        name = clean(v[3])
        require(name and name not in register, "Invalid or repeated register row")
        register[name] = {
            "supplier": name,
            "community": clean(v[1]),
            "process": clean(v[2]),
            "row": row,
            "provided": clean(v[5]),
            "api": clean(v[6]),
            "code": "",
            "file": "",
            "stages": {},
            "formats": [],
            "mapping": [],
        }
    catalog.close()
    original = load_book(read(ORIGINAL))
    # Audit the original separately. The seven native tables and their SOP copy
    # are two representations of the same inspections.
    raw = {s.title: dict(records(s, 2, 10)) for s in original}
    original.close()
    evidence = []
    other = []
    for code, owner in BOOKS.items():
        print("Read", owner, flush=True)
        meta = register[owner]
        file = PREFIX + code + ".xlsx"
        meta["file"] = file
        match = re.search(r"_(\d+)(?:_Mapped)?$", code)
        meta["code"] = match.group(1) if match else ""
        data = read(file)
        w = load_book(data)
        book = ZipFile(BytesIO(data))
        inspectors = {}
        sop = {}
        for stage, src in STAGES.items():
            found = [
                s
                for s in w
                if s.title.lower() == stage.lower()
                or (stage not in ("IQC", "PQC") and s.title.lower().startswith(stage.lower()))
                or (stage == "PQC" and s.title == "FQC")
            ]
            require(len(found) <= 1, "Ambiguous SOP sheets")
            if not found:
                continue
            s = found[0]
            rows, merged = expanded(book, s, src)
            meta["stages"][stage] = len(rows)
            batch = {}
            for i, values in rows.items():
                r = point(src, i, values[0], file, s.title, owner, register)
                batch[i] = observation(r, values, inspectors)
            if owner == "Magene" or s.title == "FQC":
                other.extend(dict(r, kind="sample" if owner == "Magene" else "scope") for r in batch.values())
                continue
            if merged:
                other.extend(dict(r, kind="lot") for r in batch.values())
                merge_samples(batch, merged)
            sop[stage] = batch
        if owner == "Jasan":
            receipts = sop.pop("IQC")
            for i, x in records(w["Material movements"], 2, 12):
                if x[3] == "入库":
                    item = receipts.pop(x[1])
                    require(item["lot_qty"] == count(x[8]), "Jasan receipt mismatch")
                else:
                    require(x[3] == "退料", "Unknown material movement")
                    item = point("IQC", i, x[2], file, "Material movements", owner, register)
                item.update(
                    kind="stock",
                    sheet="Material movements",
                    source="Stock",
                    row=i,
                    source_rows=clean(x[0]),
                    process=x[3],
                    decision=clean(x[4]),
                    record=clean(x[5]),
                    model=clean(x[6]),
                    trace=clean(x[7]),
                    lot_qty=count(x[8]),
                    unit="kg",
                    note=clean(x[9]),
                    component_po=clean(x[10]),
                    batch=clean(x[11]),
                )
                other.append(item)
            require(not receipts, "Unmatched warehouse entries")
            for i, x in records(w["PQC trace"], 2, 14):
                sop["PQC"][x[1]].update(
                    trace=clean(x[2]),
                    source_rows=f"PQC trace {i}",
                    item=clean(x[7]),
                    color=clean(x[6]),
                    defect_code=clean(x[9]),
                )
        if owner == "XINGXING":
            traced = set()
            for i, x in records(w["IQC PQC trace"], 2, 9):
                k, j, src, idx = x[:4]
                require((k, j) not in traced and idx in raw[src], "Invalid source link")
                traced.add((k, j))
                row = sop[k][j]
                rawrow = raw[src][idx]
                if src == "PQC-水压测试":
                    require(row["inspected"] == count(rawrow[6]), "Reconcile water test counts")
                    row["unit"] = "pcs"
                ref = clean(x[4])
                if k == "PQC" and re.fullmatch(r"\d{6}", ref):
                    row["cc"] = ref
                    if not row["model"]:
                        row["product"] = "CC " + ref
                row.update(source_rows=f"{src} {idx}", trace=ref if k == "IQC" else "", color=clean(x[5]))
            require(len(traced) == len(sop["IQC"]) + len(sop["PQC"]), "Unmatched production links")
            add_reports(w, sop, register, file, evidence, other, raw)
            del sop["AQL_supplier"], sop["AQL_DKL"]
        for stage, batch in sop.items():
            evidence.extend(batch.values())
        if "Data_current_format" in w:
            for _, x in records(w["Data_current_format"], 2, 3):
                meta["formats"].append([clean(a) for a in x])
        if "Result_mapping" in w:
            for _, x in records(w["Result_mapping"], 3, 3):
                if "示例" not in str(x[0]) and (clean(x[1]) or clean(x[2])):
                    meta["mapping"].append([clean(x[1]), clean(x[2])])
        w.close()
        book.close()
    archive.close()
    folder.mkdir(parents=True, exist_ok=True)
    for key, rows in [("observations", evidence), ("support", other)]:
        table = frame(rows)
        print(key, len(rows), table.groupby(["fg", "source"]).size().unstack(fill_value=0), flush=True)
        if key == "support":
            print(table.kind.value_counts(), flush=True)
        table.to_parquet(folder / (key + ".parquet"), index=False, compression="zstd")
    manifest = {
        "as_of": as_of.isoformat(),
        "files": sorted(files),
        "original": ORIGINAL,
        "register": list(register.values()),
        "observations": len(evidence),
        "support": dict(Counter(x["kind"] for x in other)),
    }
    (folder / "register.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()
    build(args.zip, args.output, args.as_of)
