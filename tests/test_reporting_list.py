"""Risk list presentation, paging and row identity."""

import unittest

import pandas as pd

from reporting_list import page_slice, row_markup


def en(zh, english):
    return english


class ListTests(unittest.TestCase):
    def test_paging_after_filter_and_sort_preserves_original_identity(self):
        d = pd.DataFrame({"Score": range(30)})
        items = d[d.Score % 2 == 0].sort_values("Score", ascending=False)
        rows, page, pages, start = page_slice(items, 2)
        self.assertEqual((page, pages, start), (2, 2, 10))
        self.assertEqual(rows.index.tolist(), [8, 6, 4, 2, 0])
        self.assertEqual(page_slice(items.head(2), 2)[1], 1)
        self.assertEqual(page_slice(items, 0)[0].index[0], 28)

    def test_scores_and_labels_are_escaped(self):
        row = pd.Series(
            {
                "product": "B <Test>",
                "Score": 40.7,
                "Risk": "Safety / legal",
                "High": True,
                "Confidence": 90.8,
                "Validation": False,
                "Top defect": "<img src=x>",
                "Suppliers": 2,
            }
        )
        html = row_markup(en, "Product", row, 1, "rp-1")
        self.assertNotIn("<img", html)
        self.assertIn("B &lt;Test&gt;", html)
        self.assertIn("rp-row high", html)
        self.assertIn("width:40.7%", html)
        self.assertIn("90.8%", html)

    def test_low_coverage_is_not_a_zero_score(self):
        row = pd.Series(
            {
                "supplier": "A",
                "Score": float("nan"),
                "Risk": "Unscored",
                "High": False,
                "Confidence": 38.5,
                "Validation": True,
                "Top source": "—",
                "Signals": 0,
            }
        )
        html = row_markup(en, "Supplier", row, 5, "rp-5")
        self.assertIn("rp-row caution", html)
        self.assertIn('class="rp-score">—', html)
        self.assertNotIn("nan", html)
