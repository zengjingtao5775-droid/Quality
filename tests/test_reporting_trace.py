"""Traceability summary and source-row drill-down."""

import io
import unittest
from datetime import date

import pandas as pd

import reporting_analysis as analysis
import reporting_demo as demo
import reporting_metrics as metrics
import reporting_trace as trace
from reporting_ui import csv_export


def zh(chinese, english):
    return chinese


class TraceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        today = date(2026, 12, 21)
        cls.f = metrics.prepare(demo.observations(today), today)
        cls.item = cls.f.loc[cls.f.row.eq(275)].iloc[0]
        cls.linked = analysis.linked_rows(cls.f, cls.item)

    def test_groups_preserve_each_event_and_each_record(self):
        groups = list(trace.groups(self.linked))
        self.assertEqual(
            [(key, len(d), int(d.event.sum()), top) for key, d, top in groups],
            [
                (("CPT", "D-Loom", "CP-101"), 11, 7, "Width variation"),
                (("FG", "D-Aster", "GL-101"), 10, 6, "Open seam"),
            ],
        )
        self.assertCountEqual(pd.concat([d for _, d, _ in groups]).index, self.linked.index)
        filtered = self.f[self.f.supplier.eq("D-Aster")]
        self.assertEqual(len(list(trace.groups(analysis.linked_rows(filtered, self.item)))), 1)

    def test_trace_lookup_preserves_searchable_fields_and_disambiguates_rows(self):
        for query in ("p-d0-202652", "B-W-FD0-202652", "W-FD0-202652", "C-D0-202652", "SIM-275"):
            self.assertIn(self.item.name, trace.match_orders(self.linked, query).index)
        self.assertTrue(trace.match_orders(self.linked, ".*").empty)
        labels = trace.choice_labels(self.linked, zh)
        self.assertEqual(len(set(labels.values())), len(self.linked))
        self.assertNotIn("#275", labels[self.item.name])
        self.assertNotIn("synthetic", labels[self.item.name])

    def test_summary_shows_counts_without_exposing_source_metadata(self):
        key, data, top = next(trace.groups(self.linked))
        html = trace.summary_html(key, data, top, False, zh, True)
        self.assertIn("幅宽偏差", html)
        self.assertNotIn("synthetic", html)
        self.assertNotIn(data.iloc[0].workorder, html)
        self.assertNotIn("Width variation", html)
        self.assertEqual(trace.defect_label(top, False, zh), top)
        self.assertIn("Width variation", trace.record_html(data.iloc[0], False, True, zh))

    def test_passed_with_defect_is_not_relabelled_as_failed(self):
        row = self.f[self.f.event & self.f.result.eq("OK")].iloc[0]
        html = trace.record_html(row, False, True, zh)
        self.assertIn(">异常<", html)
        self.assertIn(">OK<", html)
        self.assertNotIn("FAIL", html)

    def test_no_event_and_undated_record(self):
        normal = self.linked.loc[~self.linked.event].assign(date=pd.NaT)
        key, data, top = next(trace.groups(normal))
        self.assertEqual(top, "")
        self.assertNotIn("flagged", trace.summary_html(key, data, top, False, zh, False))
        self.assertNotIn("NaT", trace.record_html(data.iloc[0], False, False, zh))

    def test_safe_source_text_and_complete_export(self):
        sample = self.linked.copy()
        sample["supplier"] = "=unsafe()"
        sample["defect"] = "<svg onload=alert(1)>"
        sample["file"] = "<test>"
        html = trace.record_html(sample.iloc[0], True, False, zh)
        self.assertNotIn("<svg", html)
        self.assertIn("&lt;test&gt;", html)
        export = pd.read_csv(io.BytesIO(csv_export(sample[trace.EXPORT_FIELDS])))
        self.assertEqual(export.row.tolist(), sample.row.tolist())
        self.assertTrue(export.supplier.eq("'=unsafe()").all())
        self.assertEqual(export.event.sum(), 13)
