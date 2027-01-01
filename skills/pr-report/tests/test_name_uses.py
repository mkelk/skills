"""The approved 1.7.0 plan lists uses of changed names outside changed lines."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

from test_report import SERVICE, OLD, NEW, change, judgement, measured, shop
import check
import names
import page


class ChangedNameUses(unittest.TestCase):
    def test_place_links_whole_word_use_outside_the_change(self):
        caller = "Bakery.Orders/OrderCounter.cs"
        source = ("public class OrderCounter\n{\n    public void PlaceOrder()\n    {\n"
                  "        desk.Reserve(3);\n        desk.ReserveExtra(1);\n    }\n}\n")
        repo = change(self, {SERVICE: OLD, caller: source}, {SERVICE: NEW})
        facts = measured(repo)
        self.assertEqual(facts["name_uses"]["Reserve"], {
            "count": 1, "uses": [{"path": caller, "line": 5, "function": [3, 7]}]})
        model = check.build(facts, judgement(), repo.path, shop())
        use = next(item for item in model["places"][0]["uses"] if item["name"] == "Reserve")
        self.assertEqual(use["count"], 1)
        self.assertEqual([(x["path"], x["line"]) for x in use["locations"]], [(caller, 5)])
        work = tempfile.mkdtemp(prefix="report-name-uses-")
        self.addCleanup(shutil.rmtree, work)
        page.remember(model, work)
        rendered = page.render(model)
        self.assertIn("Used in", rendered)
        self.assertIn("OrderCounter.cs:5", rendered)

    def test_changed_request_properties_are_named_in_both_languages(self):
        csharp = "Bakery.Core/OrderRequest.cs"
        cs_before = "public class OrderRequest\n{\n    public string Name { get; set; }\n}\n"
        cs_after = cs_before.replace("\n}\n", "\n    public bool Delivery { get; set; }\n}\n")
        caller = "Bakery.Core/Checkout.cs"
        caller_source = "public class Checkout\n{\n    public bool IsDelivery(OrderRequest request)\n    {\n        return request.Delivery;\n    }\n}\n"
        repo = change(self, {csharp: cs_before, caller: caller_source}, {csharp: cs_after})
        found = measured(repo)
        self.assertIn("Delivery", {x["name"] for x in found["changed_names"]})
        self.assertEqual(found["name_uses"]["Delivery"]["uses"], [{"path": caller, "line": 5, "function": [3, 6]}])

        ts = "web/order.ts"
        ts_before = "export interface OrderResponse {\n  total: number;\n}\n"
        ts_after = ts_before.replace("\n}", "\n  deliveryFee: number;\n}")
        view = "web/summary.ts"
        view_source = "export function summary(order: OrderResponse) {\n  return order.deliveryFee;\n}\n"
        repo = change(self, {ts: ts_before, view: view_source}, {ts: ts_after})
        found = measured(repo)
        self.assertIn("deliveryFee", {x["name"] for x in found["changed_names"]})
        self.assertEqual(found["name_uses"]["deliveryFee"]["uses"], [{"path": view, "line": 2, "function": [1, 3]}])

    def test_the_joined_pattern_finds_only_whole_names_as_written(self):
        """Stated intent (1.9.0): one escaped pattern, with the same results as a search for each name."""
        text = "a.b\naxb\n--dry-run now\nx--dry-runs\nReserveExtra(1)\nReserve(2)\n$total + total\n"
        repo = change(self, {"notes.txt": text}, {SERVICE: NEW})
        head = measured(repo)["change"]["head"]
        found = {n for path, n, _ in names.word_lines(repo.path, head, ["a.b", "--dry-run", "Reserve", "$total"])
                 if path == "notes.txt"}
        self.assertEqual(found, {1, 3, 6, 7})

    def test_a_thousand_long_names_are_still_all_searched(self):
        """Stated intent (1.9.0): the same results as before, which had no limit on the names' length."""
        wanted = ["ReserveTheNextFreeOvenSlotForACustomerOrderThatArrivedAfterTheMorningBakeNumber%04d" % i
                  for i in range(1000)]
        repo = change(self, {"notes.txt": wanted[0] + "\n" + wanted[-1] + "\n"}, {SERVICE: NEW})
        head = measured(repo)["change"]["head"]
        found = [n for path, n, _ in names.word_lines(repo.path, head, wanted) if path == "notes.txt"]
        self.assertEqual(sorted(set(found)), [1, 2])

    def test_long_names_outside_ascii_are_still_all_searched(self):
        """Stated intent (1.9.0): the same results as before, which had no limit on the names' length."""
        wanted = ["\u7a93" * 500 + "%02d" % i for i in range(40)]
        repo = change(self, {"notes.txt": wanted[0] + "\n" + wanted[-1] + "\n"}, {SERVICE: NEW})
        head = measured(repo)["change"]["head"]
        # In this locale git compiles a pattern byte by byte, which is where a count of characters falls short.
        with mock.patch.dict(os.environ, {"LC_ALL": "C"}):
            found = [n for path, n, _ in names.word_lines(repo.path, head, wanted) if path == "notes.txt"]
        self.assertEqual(sorted(set(found)), [1, 2])

    def test_short_and_frequently_used_names_get_counts_only(self):
        source = os.path.join(os.path.dirname(__file__), "test_report.py")
        with open(source, encoding="utf-8") as f:
            real_code = f.read()
        repo = change(self, {SERVICE: OLD, "server/report_tests.py": real_code}, {SERVICE: NEW})
        facts = measured(repo)
        found = names.search(repo.path, facts["change"]["head"], shop(), facts["files"], ["git", "self"])
        self.assertGreater(found["git"]["count"], 0)
        self.assertEqual(found["git"]["uses"], [])
        self.assertGreater(found["self"]["count"], 30)
        self.assertEqual(found["self"]["uses"], [])
