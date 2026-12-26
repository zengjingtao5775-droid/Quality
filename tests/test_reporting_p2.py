"""Reconciliation tests for the 2026-12-26 NEA P2 publication."""

import unittest
from io import BytesIO

import pandas as pd

import reporting_analysis as analysis
import reporting_metrics as metrics
import reporting_p2 as p2
import reporting_views as views
from tools.build_nea_p2 import CONTACT, LIST, ORIGINAL, verdict


class NeaSnapshotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta = p2.manifest()
        cls.data = p2.read(p2.data_day())
        cls.support = pd.read_parquet(p2.BASE / "support.parquet")

    def test_inventory_and_reconciliation(self):
        files = set(self.meta["files"])
        self.assertEqual(len(files), 14)
        self.assertEqual(files, {x["file"] for x in self.meta["register"] if x["file"]} | {LIST, ORIGINAL})
        self.assertEqual(len(self.meta["register"]), 17)
        self.assertEqual(self.data.fg.nunique(), 10)
        self.assertEqual(
            self.data.source.value_counts().to_dict(),
            {"IQC": 75892, "PQC": 46459, "AQL": 93720, "Lab": 36, "Machine": 93},
        )
        self.assertEqual(
            self.support.kind.value_counts().to_dict(),
            {"stock": 18432, "scope": 151, "lot": 180, "sample": 16, "orders": 7907},
        )
        self.assertEqual(self.data.date.isna().sum(), 55)
        future = p2.appendix("dates", self.meta["as_of"])
        self.assertEqual(len(future), 117)
        self.assertTrue(future.date.gt(self.meta["as_of"]).all())
        self.assertEqual(len(future) + len(self.data), self.meta["observations"])
        self.assertFalse(self.data.fg.isin(["HUILU", "Magene"]).any())
        self.assertFalse(((self.data.fg == "Jasan") & (self.data.source == "IQC")).any())

    def test_report_grain_and_units(self):
        d = self.data
        reports = d[(d.fg == "XINGXING") & (d.source == "AQL")]
        lines = self.support[self.support.kind == "orders"]
        self.assertEqual(reports.record.nunique(), 6523)
        self.assertEqual(len(reports), 6523)
        self.assertEqual(
            reports.set_index("record").po_lines.to_dict(), lines.groupby("record").size().to_dict()
        )
        self.assertEqual(reports.fail.isna().sum(), 46)
        self.assertTrue(reports[reports.fail.isna()].decision.eq("DERO").all())
        self.assertTrue(reports.inspected.isna().all())
        self.assertEqual(verdict("PASS（返工重检）"), "")
        self.assertEqual(verdict("验退"), "FAIL")
        k = metrics.kpis(d)
        self.assertAlmostEqual(k["AQL pass %"], 100 * (1 - 2571 / 93349))
        self.assertAlmostEqual(k["IQC pass %"], 100 * (1 - 882 / 75887))
        self.assertTrue(pd.isna(k["IQC %"]))

    def test_confidence_and_trace(self):
        c = metrics.defaults()
        f, overview, _, ranks = metrics.analyze(self.data, c)
        self.assertTrue(0 < overview.Confidence <= 100)
        self.assertEqual(analysis.source_health(f, c).Rows.sum(), len(f))
        self.assertEqual(len(ranks["Supplier"][0]), 294)
        self.assertNotIn("missing", self.data)
        items = f.loc[(f.fg == "XINGXING") & f.source.eq("AQL")].iloc[:4].copy()
        for k in ["model", "workorder", "component_po", "batch", "community"]:
            items[k] = ""
        items["po"] = ["10 | 20", "20", "100", "10"]
        items["supplier"] = ["A", "A", "A", "B"]
        self.assertEqual(set(analysis.linked_rows(items, items.iloc[0]).index), set(items.index[:2]))

    def test_lots_and_public_fields(self):
        lots = self.support[self.support.kind == "lot"]
        main = self.data[self.data.fg.isin(lots.fg.unique()) & self.data.source.eq("PQC")]
        self.assertEqual(len(main), 54)
        self.assertEqual(lots.inspected.sum(), main.inspected.sum())
        self.assertIsNone(CONTACT.search((p2.BASE / "register.json").read_text()))
        for data in (self.data, self.support, p2.appendix("dates", self.meta["as_of"])):
            self.assertTrue(data.inspector.dropna().str.fullmatch(r"(?:QC-\d{4,})?").all())
            for name, series in data.select_dtypes(include=["object", "string"]).items():
                self.assertFalse(any(CONTACT.search(v) for v in series.dropna().unique()), name)

    def test_export_chunks(self):
        s = self.support.loc[self.support.kind == "stock", ["row", "fg", "decision"]].copy()
        s.iloc[-1, 2] = "=1+1"
        out = views.csv_export(s)
        self.assertEqual(out.count(b"\xef\xbb\xbf"), 1)
        rows = pd.read_csv(BytesIO(out))
        self.assertEqual(len(rows), len(s))
        self.assertEqual(rows.decision.iloc[-1], "'=1+1")
        self.assertEqual(s.decision.iloc[-1], "=1+1")
