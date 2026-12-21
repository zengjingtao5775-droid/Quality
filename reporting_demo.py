"""Synthetic observations, never loaded into the source snapshot or dashboard."""

import json
from datetime import timedelta

import numpy as np
import pandas as pd

from reporting_sources import NUM_FIELDS, TEXT_FIELDS


def observations(today):
    # Two suppliers share the first model. Component and assembly have distinct
    # model/PO identities and are linked by the explicit component order only.
    routes = [
        ("TU", "Gloves", "GL-101", "Aster", "Loom", "Open seam", "Stitching"),
        ("TU", "Gloves", "GL-101", "Birch", "Loom", "Open seam", "Stitching"),
        ("TU", "Gloves", "GL-202", "Cedar", "Spool", "Uneven stitch", "Stitching"),
        ("TU", "Socks", "SK-303", "Delta", "Spool", "Loose knit", "Knitting"),
        ("TU", "Socks", "SK-404", "Elm", "Weave", "Size variation", "Knitting"),
        ("BME", "Brakes", "BR-501", "Fjord", "Pivot", "Low torque", "Assembly"),
        ("BME", "Brakes", "BR-502", "Grove", "Forge", "Coating", "Assembly"),
        ("BME", "Pedals", "PD-601", "Haven", "Forge", "Surface mark", "Assembly"),
    ]
    rows = []
    base = dict.fromkeys(TEXT_FIELDS, "") | dict.fromkeys(NUM_FIELDS, np.nan)
    base.update(returns=np.nan, lot_qty=np.nan, unit_cost=np.nan, machine="", category_candidate="")
    for i, (community, family, model, plant, upstream, issue, process) in enumerate(routes):
        fg, material = "D-" + plant, "D-" + upstream
        cc = "90" + str(model[-3:]) + "0"
        for week in range(14):
            when = pd.Timestamp(today) - pd.Timedelta(weeks=13 - week)
            ref = f"D{i}-{when:%G%V}"
            critical = i == 0
            weak = i == 4
            for part in (False, True):
                item = ("CP-" + model[-3:]) if part else model
                supplier = material if part else fg
                defect = ("Width variation" if community == "TU" else "Size deviation") if part else issue
                hot = critical and (not part or week >= 7)
                po, order = ("C-" if part else "P-") + ref, "W-" + ("C" if part else "F") + ref
                step = ("Cutting" if community == "TU" else "Forming") if part else process
                line = "L" + str(i % 3 + 1)
                name = (family + " component" if part else family) + " " + item
                context = dict(
                    community=community,
                    dpp="DPP-" + supplier[2:].upper(),
                    nature="CPT" if part else "FG",
                    supplier=supplier,
                    fg=fg,
                    material=material,
                    family=family,
                    cc=cc,
                    model=item,
                    product=item,
                    name=name,
                    po=po,
                    component_po="C-" + ref,
                    workorder=order,
                    batch="B-" + order,
                    date=when,
                    line=line,
                    role="Process",
                    process=step,
                    timestamp=when,
                )

                def emit(src, **other):
                    n = len(rows) + 2
                    rows.append(
                        base
                        | context
                        | dict(
                            source=src,
                            file="DEMO / synthetic observations",
                            sheet=src,
                            row=n,
                            record=f"SIM-{n}",
                        )
                        | other
                    )

                if weak:
                    if not part:
                        emit(
                            "PQC",
                            workorder="",
                            po="",
                            component_po="",
                            line="",
                            process="",
                            inspected=200,
                            defects=3,
                            defect=issue,
                        )
                    continue
                loss = (28 if week == 13 else 12 + week % 3) if hot else (4 + i + week) % 6 + 1
                for src in ("PQC", "End QC"):
                    emit(
                        src,
                        inspected=200,
                        defects=loss,
                        rework=loss // 2,
                        defect=defect,
                        result="NG" if loss >= 10 else "OK",
                    )
                for inspector in ("Factory", "Decathlon"):
                    fail = (hot and (week % 4 == 0 or inspector == "Decathlon" and week % 2 == 1)) or (
                        i == 3 and week % 4 == 0
                    )
                    emit(
                        "AQL",
                        inspection=inspector,
                        inspector="Demo " + inspector,
                        sampling="S-80",
                        result="FAIL" if fail else "PASS",
                        defect=defect if fail else "None",
                        defects=9 if fail else 0,
                        inspected=80,
                        po_qty=2000,
                    )
                nc = 6 if hot else int((week + i) % 7 == 0)
                alarm = i == 5 and week == 13 and not part
                if part:
                    emit(
                        "IQC",
                        role="Customer signal",
                        inspected=200,
                        defects=nc,
                        result="NG" if nc else "OK",
                        defect=defect if nc else "None",
                    )
                cost = 8 if part else 18
                emit(
                    "Component" if part else "Customer",
                    role="Customer signal",
                    nc=nc,
                    po_qty=2000,
                    unit_cost=cost,
                    # NQC is computed during preparation, using NC quantity and unit cost.
                    returns=np.nan if part else nc,
                    defect=defect if nc or alarm else "None",
                    decision="Hold" if nc or alarm else "Release",
                    safety="Yes" if alarm else "No",
                    legal="No",
                    shortage="Yes" if hot and week == 13 else "No",
                    result="NG" if nc or alarm else "OK",
                )
                for j in range(4):
                    value = 10 + ((week * 4 + j) % 5 - 2) * 0.08
                    if hot and week >= 10:
                        value += 0.85 if j == 3 else 0.38
                    fail = value > 10.6
                    emit(
                        "Machine",
                        machine="M-" + str(i + 1),
                        spec="9.4 – 10.6",
                        lower=9.4,
                        upper=10.6,
                        measured=round(value, 2),
                        unit="mm" if community == "TU" else "N·m",
                        result="NG" if fail else "OK",
                        defect=defect if fail else "",
                        timestamp=when + pd.Timedelta(minutes=j),
                        trace=order + f"-{j}",
                    )
                emit(
                    "Lab",
                    result="FAIL" if hot and week == 13 else "PASS",
                    defect=defect if hot and week == 13 else "",
                )
    return pd.DataFrame(rows)


def examples(today):
    def action(owner, cause, text, due, state, condition):
        return {
            "Owner": owner,
            "Root cause": cause,
            "Action": text,
            "Due date": str(today + timedelta(days=due)),
            "Status": state,
            "Close condition": condition,
        }

    factory = action(
        "Factory · D-Aster",
        "Seam tension",
        "Reset tension and recheck GL-101",
        -2,
        "In progress",
        "Three lots pass",
    )
    pl = action(
        "PL · TU", "Repeated open seams", "Verify three new lots at D-Aster", 4, "Open", "No repeat defect"
    )
    return {
        json.dumps(["Product", "TU", "GL-101"]): [factory, pl],
        json.dumps(["Supplier", "TU", "FG", "D-Aster"]): [
            action(
                "Factory · D-Aster",
                "Drift on M-1",
                "Calibrate M-1",
                -1,
                "Verifying",
                "20 readings within limits",
            )
        ],
        json.dumps(["Product", "BME", "BR-501"]): [
            action("PL · BME", "Torque risk", "Verify containment", 1, "Open", "Hold released by quality lead")
        ],
    }
