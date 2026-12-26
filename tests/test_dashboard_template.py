"""Regression coverage for the unchanged dashboard and the new inspection sources."""

from pathlib import Path
import unittest

import pandas as pd
from streamlit.testing.v1 import AppTest

import nea_dashboard as feeds
from nea_dashboard_ui import gate_sources
from quality_gate_metrics import gate_metrics


ROOT = Path(__file__).resolve().parents[1]


class DashboardTemplateTest(unittest.TestCase):
    def dashboard(self, **params):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        app.query_params.update({"scope": "ZX", "lang": "zh", **params})
        app.run()
        self.assertFalse(app.exception)
        self.assertFalse(any(w.key == "quality_plant_group" for w in app.get("button_group")))
        self.assertEqual([m.key for m in app.multiselect][:5], [
            "quality_communities", "quality_suppliers", "quality_ccs", "quality_models", "quality_product_types",
        ])
        html = "\n".join(m.value for m in app.markdown)
        self.assertIn("TU / BME Quality Dashboard", html)
        self.assertNotIn("nea-cards", html)
        self.assertIn("quality-report-overview", html)
        return app, html

    def test_tu_starts_on_zhongxing(self):
        app, html = self.dashboard()
        self.assertEqual(app.multiselect(key="quality_communities").value, ["TU"])
        self.assertEqual(app.selectbox(key="quality_period").value, "R12M")
        self.assertTrue(any("XINGXING" in item for item in app.multiselect(key="quality_suppliers").options))
        self.assertIn("TU · Textile Unit", html)
        self.assertTrue(any("中兴" in c.value for c in app.caption))
        self.assertEqual([x.value for x in app.subheader][:3], ["Problem Card", "产品风险分布", "Top 风险 CC 帕累托"])
        self.assertEqual(html.count('class="kpi-card '), 5)
        self.assertEqual(html.count('class="bme-fg-stage-title"'), 3)
        self.assertEqual(set(app.session_state["_unified_report_facts"]), {"TU"})

    def test_bme_keeps_its_own_dashboard(self):
        app, html = self.dashboard(scope="BME_CMW")
        self.assertEqual(app.multiselect(key="quality_communities").value, ["BME"])
        self.assertIn("BME · Bike Mobility", html)
        self.assertIn('class="kpi-grid bme-overall"', html)
        self.assertEqual(set(app.session_state["_unified_report_facts"]), {"BME"})

    def test_feed_uses_original_layout_and_data_map(self):
        app, html = self.dashboard(community="all")
        self.assertIn('class="kpi-grid zx-top"', html)
        self.assertEqual(html.count('class="bme-fg-stage-title"'), 3)
        self.assertEqual(len(app.get("popover")), 2)
        self.assertIn("检验明细 · 216,200 条", [e.label for e in app.get("popover")[0].expander])
        self.assertEqual(set(app.session_state["_unified_report_facts"]), {"NEA"})

    def test_gate_adapter_keeps_valid_denominators(self):
        rows = feeds.snapshot(feeds.version())
        for site, data in rows.groupby("fg"):
            summary, _ = gate_sources(data)
            dated = data[data.date.notna() & data.source.isin(["IQC", "PQC", "AQL"])]
            for source, group in dated.groupby("source"):
                with self.subTest(site=site, source=source):
                    stage = "FQC" if source == "AQL" else source
                    rates, _ = gate_metrics(summary[summary.stage == stage], "PQC" if stage == "PQC" else "FQC", frequency="W-SUN")
                    expected = feeds.stats(group, stage)["rate"]
                    if expected is None:
                        self.assertTrue(pd.isna(rates["rate"]))
                    else:
                        self.assertAlmostEqual(rates["rate"], expected if stage == "PQC" else 1 - expected)
