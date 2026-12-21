"""Business contracts of the independent reporting view."""

import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

import reporting_metrics as m
from reporting_settings import validate_action
from reporting_sources import NUM_FIELDS, TEXT_FIELDS, bike


def records(*rows):
    base = dict.fromkeys(TEXT_FIELDS, "") | dict.fromkeys(NUM_FIELDS, np.nan)
    base.update(
        community="TU",
        nature="FG",
        supplier="ZX",
        model="A",
        product="A",
        source="PQC",
        date="2026-05-11",
        row=2,
        timestamp=pd.NaT,
        returns=np.nan,
        lot_qty=np.nan,
        role="Process",
    )
    d = pd.DataFrame([base | r for r in rows])
    d["date"] = pd.to_datetime(d.date)
    return m.prepare(d, date(2026, 5, 12))


class ReportingTests(unittest.TestCase):
    def test_quantity_weighted_rates_and_unpaired_rows(self):
        f = records(
            {"inspected": 100, "defects": 2, "rework": 1},
            {"source": "End QC", "inspected": 900, "defects": 38},
            {"defects": 60},
            {"inspected": 200},
            {"source": "Rework", "rework": 10},
        )
        k = m.kpis(f)
        self.assertAlmostEqual(k["Defect %"], 4)
        self.assertAlmostEqual(k["Rework %"], 1)
        self.assertTrue(pd.isna(m.kpis(f.iloc[-1:])["Rework %"]))

    def test_aql_inspector_sources(self):
        f = records(
            {"source": "AQL", "inspection": "Factory", "result": "OK", "defects": 1, "inspected": 20},
            {"source": "AQL", "inspection": "Decathlon", "result": "NOK", "defects": 2, "inspected": 10},
            {"source": "AQL", "inspection": "Factory", "result": "undecided"},
        )
        k = m.kpis(f)
        self.assertEqual((k["AQL pass %"], k["AQL defect %"], k["Gap pp"]), (50, 10, 100))
        self.assertTrue(pd.isna(m.kpis(f.iloc[:1])["Gap pp"]))

    def test_component_po_once_and_incomplete_scope(self):
        a = {"source": "Component", "nc": 1, "po_qty": 100, "component_po": "PO-1"}
        f = records(a, a, a | {"component_po": "PO-2", "po_qty": np.nan})
        self.assertEqual(m.component_ppm(f.iloc[:2]), (20000, 2, 2, 100))
        self.assertTrue(pd.isna(m.component_ppm(f)[0]))
        self.assertEqual(m.kpis(f)["NC qty"], 3)

    def test_machine_ng_and_spec_separate(self):
        common = {"source": "Machine", "upper": 25, "lower": 10}
        f = records(
            common | {"measured": 9, "result": "OK"},
            common | {"measured": 25, "result": "OK"},
            common | {"measured": 1000, "result": "NG", "flag": "suspect"},
        )
        self.assertEqual(m.kpis(f)["Stability %"], 50)
        self.assertAlmostEqual(m.kpis(f)["Machine NG %"], 100 / 3)

    def test_ewma_within_independent_sequences(self):
        rows = [{"source": "Machine", "measured": 10 + i % 2, "process": "one", "row": i} for i in range(20)]
        f = records(
            *rows,
            {"source": "Machine", "measured": 40, "process": "one", "row": 21},
            {"source": "Machine", "measured": 80, "process": "other", "row": 22},
        )
        self.assertEqual(f.drift.count(), 1)
        self.assertEqual(f.drift.sum(), 1)

    def test_scope_freshness_and_dates(self):
        f = records({}, {"date": "2056-01-01"}, {"date": None, "source": "Customer"})
        self.assertTrue(pd.isna(f.date.iloc[1]))
        self.assertEqual(f.raw_date.iloc[1].year, 2056)
        self.assertEqual(m.period_table(f).Dated.sum(), 1)
        self.assertEqual(len(m.filter_rows(f, {"community": ["TU"], "supplier": ["NO"]})), 0)
        self.assertEqual(m.time_views(f)["WK"].shape[0], 1)

    def test_material_responsibility(self):
        from bme_quality import EVENT_COLUMNS

        row = dict.fromkeys(EVENT_COLUMNS, "")
        row.update(supplier="CMW", stage="IQC", material_supplier="FSD（富士达）", source_row=2, order_po="234")
        out = bike(Path("."), pd.DataFrame([row]))
        self.assertEqual(
            (out.supplier.iloc[0], out.fg.iloc[0], out.nature.iloc[0], out.component_po.iloc[0]),
            ("FSD", "CMW", "CPT", "234"),
        )

    def test_trace_confidence_and_changing_mandatory(self):
        c = m.defaults()
        c["required"]["PQC"] = "supplier model"
        c["expected"]["FG"] = "PQC"
        f = records({"workorder": "WO"}, {"date": None})
        _, a, _, _ = m.analyze(f, c)
        self.assertEqual(a.Confidence, 80)
        c["required"]["PQC"] = "supplier model date po"
        _, a, gaps, _ = m.analyze(f, c)
        self.assertEqual(a.Confidence, 65)
        self.assertEqual(gaps.Missing.sum(), 3)

    def test_supplier_and_product_are_distinct(self):
        f = records({"inspected": 100, "defects": 8}, {"supplier": "Other", "inspected": 100, "defects": 0})
        _, _, _, r = m.analyze(f, m.defaults())
        product = r["Product"][0].iloc[0]
        suppliers = r["Supplier"][0]
        self.assertEqual(product.Suppliers, 2)
        self.assertEqual(product.Score, 12.5)
        self.assertAlmostEqual(suppliers.Score.iloc[0], 30 * suppliers.Confidence.iloc[0] / 100)
        self.assertEqual(suppliers.Score.iloc[1], 0)

    def test_missing_evidence_does_not_score_zero(self):
        f = records({"defects": 5})
        _, _, _, r = m.analyze(f, m.defaults())
        self.assertTrue(pd.isna(r["Product"][0].iloc[0].Score))

    def test_severity_overrides_score_and_low_confidence(self):
        c = m.defaults()
        f = records({"source": "Component", "safety": "Yes", "date": None})
        for result in m.analyze(f, c)[3].values():
            self.assertTrue(result[0].iloc[0].High)
            self.assertTrue(result[0].iloc[0].Validation)

    def test_abnormal_group_count_and_custom_weights(self):
        c = m.defaults()
        f = records(
            {"inspected": 100, "defects": 9}, {"source": "AQL", "result": "FAIL", "inspected": 10, "defects": 1}
        )
        result = m.analyze(f, c)[3]["Supplier"][0].iloc[0]
        self.assertTrue(result.High)
        self.assertEqual(result.Signals, 2)
        c["count"] = 3
        c["weights"]["Supplier"] = [20.0, 20.0, 30.0, 30.0]
        self.assertFalse(m.analyze(f, c)[3]["Supplier"][0].iloc[0].High)

    def test_dynamic_thresholds(self):
        c = m.defaults()
        rows = [
            {"date": d, "inspected": 100, "defects": x}
            for d, x in [("2026-04-27", 2), ("2026-05-04", 2), ("2026-05-11", 10)]
        ]
        f = records(*rows)
        for mode, threshold in [("Baseline + σ", 2), ("Weekly change", 4), ("Community percentile", 14 / 3)]:
            c["rules"]["Defect %"]["mode"] = mode
            _, basis, limits, hits = m.analyze(f, c)[3]["Product"]
            self.assertAlmostEqual(limits["Defect %"].iloc[0], threshold)
            if mode == "Weekly change":
                self.assertEqual(basis["Defect %"].iloc[0], 8)
            self.assertTrue(hits["Defect %"].iloc[0])

    def test_config_evaluation(self):
        c = m.defaults()
        m.validate(c)
        profile = deepcopy(c)
        profile.update(scope={"community": "TU"}, version=2)
        self.assertEqual(m.active_profile([c, profile], {}, date.today()), c)
        self.assertEqual(m.active_profile([c, profile], {"community": ["TU"]}, date.today()), profile)
        profile["status"] = "Draft"
        self.assertEqual(m.active_profile([c, profile], {"community": ["TU"]}, date.today()), c)
        profile["weights"]["Product"][0] = 0
        with self.assertRaises(ValueError):
            m.validate(profile)
        c["required"]["Lab"] = "unknown"
        with self.assertRaises(ValueError):
            m.validate(c)

    def test_action_closure(self):
        row = {
            "Status": "Closed",
            "Owner": "QA",
            "Root cause": "",
            "Action": "Review",
            "Due date": "2026-05-10",
            "Close condition": "",
        }
        with self.assertRaises(ValueError):
            validate_action(row)
        row["Close condition"] = "Verification passed"
        validate_action(row)
