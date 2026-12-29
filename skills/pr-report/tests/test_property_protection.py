"""The approved 1.7.0 plan keeps data-transfer properties in the reading count."""
import unittest

from test_report import change, measured
import facts


class PropertyProtection(unittest.TestCase):
    def test_request_property_is_not_cleared(self):
        path = "Bakery.Core/OrderRequest.cs"
        before = "public class OrderRequest\n{\n    public string Name { get; set; }\n}\n"
        after = before.replace("\n}\n", "\n    public bool Delivery { get; set; }\n}\n")
        found = measured(change(self, {path: before}, {path: after}))["files"][0]
        cleared = facts.expand(found["mechanical_new"]) | facts.expand(found["declaration_new"])
        self.assertNotIn(4, cleared)

    def test_each_data_transfer_suffix_is_protected(self):
        for name in ("OrderRequest", "OrderResponse", "OrderDto", "OrderModel", "OrderFilter"):
            with self.subTest(name=name):
                lines = ["public class " + name, "{", "    public bool Delivery { get; set; }", "}"]
                cosmetic, declarations = facts.mechanical("Bakery.Core/Order.cs", lines)
                self.assertNotIn(3, cosmetic | declarations)
        cosmetic, declarations = facts.mechanical("Bakery.Core/Order.cs", [
            "public class Order", "{", "    public bool Delivery { get; set; }", "}"])
        self.assertIn(3, declarations)

    def test_request_records_keep_plain_properties(self):
        for declaration in ("record", "record class"):
            with self.subTest(declaration=declaration):
                lines = ["public " + declaration + " OrderRequest", "{", "    public string Name { get; init; }", "}"]
                cosmetic, declarations = facts.mechanical("Bakery.Core/Order.cs", lines)
                self.assertNotIn(3, cosmetic | declarations)

    def test_model_and_dto_folders_protect_other_class_names(self):
        for folder in ("Models", "Dtos"):
            with self.subTest(folder=folder):
                path = "Bakery.Core/%s/Order.cs" % folder
                before = "public class Order\n{\n    public string Name { get; set; }\n}\n"
                after = before.replace("\n}\n", "\n    public bool Delivery { get; set; }\n}\n")
                found = measured(change(self, {path: before}, {path: after}))["files"][0]
                cleared = facts.expand(found["mechanical_new"]) | facts.expand(found["declaration_new"])
                self.assertNotIn(4, cleared)
