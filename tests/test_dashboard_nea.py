"""Reconciliation tests for the 2026-12-26 NEA P2 publication."""

import unittest
from io import BytesIO

import pandas as pd

import nea_dashboard as p2
from dashboard_scope import DashboardScope
from tools.build_nea_p2 import CONTACT, LIST, ORIGINAL, verdict
from tu_risk_poc import aql_facts, default_profile, pqc_facts


class NeaSnapshotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta = p2.manifest()
        cls.data = p2.snapshot(p2.version())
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
            p2.full_rows(reports.index).set_index("record").po_lines.to_dict(),
            lines.groupby("record").size().to_dict(),
        )
        self.assertEqual(reports.fail.isna().sum(), 46)
        self.assertTrue(reports[reports.fail.isna()].decision.eq("DERO").all())
        self.assertTrue(reports.inspected.isna().all())
        self.assertEqual(verdict("PASS（返工重检）"), "")
        self.assertEqual(verdict("验退"), "FAIL")
        all_aql = d[d.source == "AQL"]
        self.assertAlmostEqual(p2.stats(all_aql, "FQC")["rate"], 1 - 2571 / 93349)
        self.assertAlmostEqual(p2.stats(d[d.source == "IQC"], "IQC")["rate"], 1 - 882 / 75887)
        self.assertEqual(p2.stats(reports[reports.inspection == "Decathlon"], "DKL FQC")["valid"], 2045)
        self.assertEqual(p2.stats(reports[reports.inspection == "Factory"], "Factory FQC")["valid"], 4432)
        hit = p2.search(reports, "4525356901", p2.DETAIL_KEYS)
        self.assertIn("XX-19", hit.record.tolist())
        self.assertIn("4525356900", hit.loc[hit.record.eq("XX-19"), "po"].item())

    def test_dashboard_selectors(self):
        f = self.data
        self.assertEqual(p2.suppliers(f, ["TU"]), ["Chisage HN", "Jasan", "XINGXING"])
        self.assertEqual(p2.suppliers(f, ["PHP"]), ["GROUP FU", "Otis", "STG"])
        self.assertEqual(p2.suppliers(f, ["Unassigned"]), ["Laoshan Mineral Water (259327)"])
        scope = DashboardScope(suppliers=("XINGXING",), period="All")
        selected = p2.scoped(f, scope)
        self.assertEqual(len(selected), 14107)
        self.assertTrue(p2.scoped(f, DashboardScope(suppliers=("ZX",))).empty)
        self.assertTrue(p2.scoped(f, DashboardScope(product_types=("CPT",))).empty)
        self.assertTrue(p2.scoped(f, DashboardScope(suppliers=("Jasan",), ccs=("356661",))).empty)
        row = selected.loc[selected.cc.ne("") & selected.model.ne("")].iloc[0]
        exact = p2.scoped(f, DashboardScope(ccs=(row.cc,), models=(row.model,), start=row.date, end=row.date))
        self.assertIn(row.name, exact.index)
        self.assertTrue(exact.cc.eq(row.cc).all() and exact.model.eq(row.model).all())
        self.assertTrue(exact.date.eq(row.date).all())
        self.assertTrue(p2.full_rows(exact.index).model.eq(row.model).all())
        self.assertEqual(len(p2.select(f, list(f.community.unique()))), 216200)

    def test_calendar_and_missing_measurements(self):
        sites = ("Otis",)
        all_rows = p2.scoped(self.data, DashboardScope(("PHP",), sites, period="All"))
        period = p2.scoped(self.data, DashboardScope(("PHP",), sites, start="2020-01-01", end="2026-12-26"))
        self.assertEqual(len(all_rows) - len(period), 50)
        pqc = self.data[self.data.source.eq("PQC")]
        for site in ["Jasan", "Unitex"]:
            self.assertIsNone(p2.stats(pqc[pqc.fg.eq(site)], "PQC")["rate"])
        week = p2.weekly(pqc, "PQC")
        self.assertTrue((week.index.dayofweek == 0).all())
        self.assertAlmostEqual(
            week.num.sum() / week.den.sum(), p2.stats(pqc[pqc.date.notna()], "PQC")["rate"]
        )
        self.assertTrue(
            p2.product_signals(pqc[pqc.fg.eq("Jasan")], "model", default_profile()).lower.isna().all()
        )

    def test_tu_known_bound_matches_original_formula(self):
        f = self.data[self.data.cc.eq("356661")]
        p = default_profile()
        scores = p2.product_signals(f, "cc", p)
        pq = pqc_facts(
            f[f.source.eq("PQC")].rename(columns={"defects": "defect_qty", "inspected": "qty_inspected"}), p
        )
        aq = aql_facts(f[f.source.eq("AQL")].rename(columns={"record": "record_id"}), p)
        self.assertAlmostEqual(scores.lower.item(), 0.5 * (0.8 * pq["pqc_score"] + 0.2 * aq["aql_score"]))
        self.assertAlmostEqual(scores.upper.item(), scores.lower.item() + 50)

    def test_lots_and_public_fields(self):
        lots = self.support[self.support.kind == "lot"]
        main = self.data[self.data.fg.isin(lots.fg.unique()) & self.data.source.eq("PQC")]
        self.assertEqual(len(main), 54)
        self.assertEqual(lots.inspected.sum(), main.inspected.sum())
        self.assertIsNone(CONTACT.search((p2.BASE / "register.json").read_text()))
        for data in (
            pd.read_parquet(p2.BASE / "observations.parquet", dtype_backend="pyarrow"),
            self.support,
        ):
            self.assertTrue(data.inspector.dropna().str.fullmatch(r"(?:QC-\d{4,})?").all())
            for name, series in data.select_dtypes(include=["object", "string"]).items():
                self.assertFalse(any(CONTACT.search(v) for v in series.dropna().unique()), name)

    def test_detail_export_matches_filter(self):
        d = self.data.iloc[[0, 19001, 160444, -1]]
        export = pd.read_csv(BytesIO(p2.csv_bytes(d, primary=True)))
        self.assertIn("source_rows", export)
        self.assertEqual(export.gate.tolist(), d.gate.tolist())
        self.assertEqual(export.row.tolist(), d.row.tolist())

    def test_export_chunks(self):
        s = self.support.loc[self.support.kind == "stock", ["row", "fg", "decision"]].copy()
        s.iloc[-1, 2] = "=1+1"
        out = p2.csv_bytes(s)
        self.assertEqual(out.count(b"\xef\xbb\xbf"), 1)
        rows = pd.read_csv(BytesIO(out))
        self.assertEqual(len(rows), len(s))
        self.assertEqual(rows.decision.iloc[-1], "'=1+1")
        self.assertEqual(s.decision.iloc[-1], "=1+1")
