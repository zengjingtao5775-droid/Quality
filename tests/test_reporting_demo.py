"""End-to-end checks of the synthetic walkthrough against the trial rules."""

import json
import unittest
from copy import deepcopy
from datetime import date
from unittest.mock import patch

import pandas as pd

import reporting_analysis as x
import reporting_demo as demo
import reporting_metrics as m
import reporting_ui as ui
from reporting_settings import validate_action


class ReportingDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.today = date(2026, 12, 10)
        cls.c = m.defaults()
        cls.f, cls.a, _, cls.r = m.analyze(m.prepare(demo.observations(cls.today), cls.today), cls.c)

    def test_separate_dataset_and_actions(self):
        self.assertTrue(self.f.file.str.startswith("DEMO").all())
        self.assertEqual(self.f.week.nunique(), 14)
        self.assertEqual(self.f.date.max().date(), self.today)
        for key, items in demo.examples(self.today).items():
            kind, *entity = json.loads(key)
            self.assertIn(tuple(entity), self.r[kind][0].index)
            for item in items:
                validate_action(item)

    def test_mode_roundtrip(self):
        class State(dict):
            __setattr__ = dict.__setitem__
            __getattr__ = dict.__getitem__

        original = {"live": []}
        state = State(rp_actions=original, rp_profiles=[self.c], rp_filter_model=["A"], quality_models=["B"])
        with patch.object(ui.st, "session_state", state):
            ui.activate_mode(True, self.today)
            self.assertNotIn("live", state.rp_actions)
            self.assertNotIn("rp_profiles", state)
            self.assertNotIn("rp_filter_model", state)
            self.assertEqual(state.quality_models, ["B"])
            state.rp_actions["demo"] = []
            ui.activate_mode(False, self.today)
            self.assertEqual(state.rp_actions, original)
            self.assertEqual(state.rp_profiles, [self.c])
            ui.activate_mode(True, self.today)
            self.assertIn("demo", state.rp_actions)

    def test_threshold_and_override(self):
        p = self.r["Product"][0]
        self.assertEqual(p.High.sum(), 3)
        self.assertEqual(p.loc[("TU", "GL-101"), "Suppliers"], 2)
        c = dict(self.c, product_high=90.0)
        q = m.rank(self.f, c, "Product")[0]
        self.assertEqual(q.High.sum(), 1)
        self.assertTrue(q.loc[("BME", "BR-501"), "Override"])
        self.assertFalse(q.loc[("TU", "GL-101"), "High"])
        pd.testing.assert_series_equal(p.Score.sort_index(), q.Score.sort_index())

    def test_score_coverage(self):
        cap, limited = x.coverage(self.r["Product"][0], "Product", self.c)
        self.assertEqual(cap.loc[("TU", "SK-404")], 25)
        self.assertTrue(limited.loc[("TU", "SK-404")])
        self.assertFalse(limited.loc[("BME", "BR-501")])

    def test_no_false_aql_pairs(self):
        pairs = x.paired_aql(self.f)
        self.assertEqual((len(pairs), pairs.Disagree.sum()), (196, 11))
        subset = self.f[self.f.po.eq(pairs.iloc[0].po)].copy()
        self.assertEqual(len(x.paired_aql(subset)), 1)
        conflict = subset[subset.inspection.eq("Decathlon")].copy()
        conflict["fail"] = 1 - conflict.fail
        self.assertTrue(x.paired_aql(pd.concat([subset, conflict])).empty)
        subset.loc[subset.inspection.eq("Factory"), "model"] = ""
        self.assertTrue(x.paired_aql(subset).empty)

    def test_batches_not_observations(self):
        z = x.blocking(self.f)
        self.assertEqual((z.Batches.sum(), z.NG.sum()), (196, 8))
        self.assertTrue(x.blocking(self.f.assign(batch="")).empty)
        self.assertTrue(self.f.drift.eq(1).any())

    def test_weekly_alert_and_insufficient_history(self):
        self.assertEqual(x.process_alerts(self.f).Alert.sum(), 2)
        self.assertFalse(x.process_alerts(self.f[self.f.days.le(7)]).Alert.any())

    def test_keyed_chain_does_not_link_unrelated_parties(self):
        start = self.f.iloc[0]
        linked = x.linked_rows(self.f, start)
        self.assertEqual(set(linked.nature), {"FG", "CPT"})
        self.assertEqual(len(linked), 21)
        unrelated = linked.copy()
        unrelated.index += 100000
        unrelated["fg"] = "other"
        unrelated["supplier"] = "other"
        self.assertEqual(len(x.linked_rows(pd.concat([linked, unrelated]), start)), len(linked))

    def test_cost_and_missingness(self):
        nc = self.f[self.f.nc.notna()]
        self.assertTrue((nc.nqc == nc.nc * nc.unit_cost).all())
        self.assertTrue(x.priority(nc).iloc[0].alarm)
        health = x.source_health(self.f, self.c)
        missing = health["Loss (pts)"].sum()
        self.assertAlmostEqual(missing + (100 - self.a.Coverage) * 0.2, 100 - self.a.Confidence)

    def test_source_profile_does_not_leak(self):
        c = deepcopy(self.c)
        c.update(scope={"source": "IQC", "role": "Customer signal", "nature": "CPT"}, version=2)
        m.validate(c)
        select = {k: [v] for k, v in c["scope"].items()}
        self.assertEqual(m.active_profile([self.c, c], select, self.today)["version"], 2)
        select.pop("role")
        self.assertEqual(m.active_profile([self.c, c], select, self.today)["version"], 1)

    def test_nqc_preserves_source_and_sensor_identity(self):
        raw = demo.observations(self.today)
        raw.loc[raw.nc.gt(0), "nqc"] = 213.0
        prepared = m.prepare(raw, self.today)
        self.assertTrue(prepared.loc[raw.nc.gt(0), "nqc"].eq(213).all())
        sensors = prepared[prepared.source.eq("Machine") & prepared.supplier.eq("D-Loom")]
        self.assertEqual(sensors.groupby(m.machine_keys(sensors)).ngroups, 2)
        self.assertTrue(sensors.groupby(m.machine_keys(sensors)).head(20).drift.isna().all())
