"""Regression checks for bilingual source totals, actuals, drill-down and CSVs."""

import io
from datetime import date
from unittest import TestCase

import numpy as np
import pandas as pd

import reporting_demo as demo
import reporting_metrics as m
import reporting_views as v


def zh(cn, en):
    return cn


def en(cn, english):
    return english


class ReportViewTests(TestCase):
    @classmethod
    def setUpClass(cls):
        today = date(2026, 12, 21)
        cls.c = m.defaults()
        _, _, _, cls.ranks = m.analyze(m.prepare(demo.observations(today), today), cls.c)

    def score(self, kind, entity, t):
        row, basis, limits, hits = [d.loc[entity] for d in self.ranks[kind]]
        return v.score_html(row, kind, basis, limits, hits, self.c, t)

    def test_aster_has_four_sources_and_exact_alerts(self):
        html = self.score("Supplier", ("TU", "FG", "D-Aster"), zh)
        self.assertEqual(html.count('<summary class="rv-source">'), 4)
        self.assertEqual(html.count('<strong class="rv-hot">'), 13)
        self.assertIn(">7%<", html)
        self.assertIn("≥ 4%", html)
        self.assertIn("27.43", html)
        self.assertIn("53.571%", html)
        for term in ("试算规则", "缺失组不补权", "Abnormal", "checkbox", "Absolute", "Supplier ≥"):
            self.assertNotIn(term, html)

    def test_product_contribution_uses_full_weight(self):
        html = self.score("Product", ("TU", "GL-101"), en)
        self.assertIn("Customer", html)
        self.assertIn("35%", html)
        self.assertIn("Alerts", html)
        self.assertIn("Trigger", html)
        self.assertIn("AQL fail", html)

    def test_display_does_not_fake_missing_data(self):
        html = self.score("Product", ("TU", "SK-404"), zh)
        self.assertIn("无数据", html)
        self.assertNotIn("nan", html)
        self.assertEqual(v.metric_value("Defect %", np.nan, "Absolute", zh), "—")
        self.assertEqual(v.metric_value("Defect %", 0, "Absolute", zh), "0%")
        self.assertEqual(v.metric_value("Defect %", 2, "Weekly change", en), "2 pp")

    def test_comparator_and_actuals_follow_selected_profile(self):
        c = m.defaults()
        c["rules"]["Defect %"]["operator"] = ">"
        html = v.metric_rows(
            "Factory",
            {"Defect %": 4.0, "Rework %": 2.0},
            {"Defect %": 4.0, "Rework %": 2.0},
            {"Defect %": False, "Rework %": True},
            c,
            zh,
        )
        self.assertIn("&gt; 4%", html)
        self.assertIn("≥ 2%", html)
        self.assertEqual(html.count("rv-hot"), 1)
        self.assertLess(html.index("返工率"), html.index("疵点率"))

    def test_record_drilldown_keeps_raw_values_and_escapes_source_text(self):
        row = pd.Series(
            dict(
                source="PQC",
                supplier="<b>test</b>",
                defect="Open seam",
                result="NG",
                row=275,
                file="a&b",
                **{"Traceability key": "<x>"},
            )
        )
        html = v.row_html(zh, row, ["source", "supplier", "defect", "result"], True)
        self.assertIn("开缝", html)
        self.assertIn("Open seam", html)
        self.assertIn("275", html)
        self.assertIn("&lt;x&gt;", html)
        self.assertIn("a&amp;b", html)
        self.assertNotIn("<b>test</b>", html)

    def test_action_dates_wrap_as_a_unit(self):
        row = pd.Series({"Due date": "2026-12-19", "Overdue": True})
        for language, prefix in [(zh, "逾期"), (en, "Late")]:
            html = v.grid_line(language, row, ["Due date"], True)
            self.assertIn(f"{prefix} <time>2026-12-19</time>", html)
        row["Overdue"] = False
        self.assertNotIn("逾期", v.grid_line(zh, row, ["Due date"], True))

    def test_download_covers_all_pages_without_formula_injection(self):
        data = pd.DataFrame({"supplier": ["=x", " @test"] + ["a"] * 20, "n": list(range(22))})
        export = pd.read_csv(io.BytesIO(v.csv_export(data)))
        self.assertEqual(len(export), 22)
        self.assertEqual(export.supplier.iloc[0], "'=x")
        self.assertEqual(export.supplier.iloc[1], "' @test")
        self.assertEqual(export.n.tolist(), list(range(22)))
