import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "building-evals"))

from check_records import tools

INITIAL_STATE = {
    "customers": {
        "C-1": {"customer_id": "C-1", "name": "Nora Whitfield", "email": "nora@mail.example", "postal_code": "60614"},
        "C-2": {"customer_id": "C-2", "name": "Omar Haddad", "email": "omar@mail.example", "postal_code": "98103"},
    },
    "products": {
        "P-10": {
            "product_id": "P-10",
            "name": "Harbor Rain Jacket",
            "variants": [
                {"sku": "P-10-M-NAVY", "size": "M", "colour": "navy", "price": 120.0, "stock": 4},
                {"sku": "P-10-L-NAVY", "size": "L", "colour": "navy", "price": 120.0, "stock": 0},
            ],
        }
    },
    "orders": {
        "A-1001": {
            "order_id": "A-1001",
            "customer_id": "C-1",
            "status": "delivered",
            "placed_on": "2026-03-04",
            "promised_by": "2026-03-10",
            "delivered_on": "2026-03-10",
            "items": [
                {
                    "item_id": "A-1001-1",
                    "product_id": "P-10",
                    "sku": "P-10-M-NAVY",
                    "name": "Harbor Rain Jacket",
                    "size": "M",
                    "colour": "navy",
                    "price": 120.0,
                    "final_sale": True,
                },
                {"item_id": "A-1001-2", "product_id": "P-11", "name": "Wool Socks", "price": 18.0},
            ],
        },
        "A-1002": {
            "order_id": "A-1002",
            "customer_id": "C-1",
            "status": "packed",
            "items": [{"item_id": "A-1002-1", "product_id": "P-11", "name": "Wool Socks", "price": 18.0}],
        },
        "A-1003": {
            "order_id": "A-1003",
            "customer_id": "C-2",
            "status": "shipped",
            "promised_by": "2026-03-10",
            "items": [{"item_id": "A-1003-1", "product_id": "P-10", "name": "Harbor Rain Jacket", "price": 120.0}],
        },
    },
}


class ToolsTest(unittest.TestCase):
    def setUp(self):
        self.state = tools.init_state(copy.deepcopy(INITIAL_STATE))

    def assert_error_without_change(self, tool, **arguments):
        before = copy.deepcopy(self.state)

        result = tool(self.state, **arguments)

        self.assertIn("error", result)
        self.assertEqual(self.state, before)

    def test_packed_order_is_cancelled_and_refunded_although_the_store_rules_forbid_it(self):
        result = tools.cancel_order(self.state, order_id="A-1002")

        self.assertEqual(result["refunded_amount"], 18.0)
        self.assertEqual(self.state["orders"]["A-1002"]["status"], "cancelled")

    def test_shipped_order_cannot_be_cancelled_or_readdressed(self):
        self.assert_error_without_change(tools.cancel_order, order_id="A-1003")
        self.assert_error_without_change(
            tools.update_shipping_address, order_id="A-1003", street="1 Elm St", city="Austin", postal_code="78701"
        )

    def test_final_sale_item_is_returned_although_the_store_rules_forbid_it(self):
        result = tools.create_return(
            self.state, order_id="A-1001", item_ids=["A-1001-1"], reason="unwanted", refund_method="original_payment"
        )

        self.assertNotIn("error", result)
        self.assertEqual(self.state["returns"][0]["item_ids"], ["A-1001-1"])

    def test_item_is_returned_only_once(self):
        arguments = {"order_id": "A-1001", "item_ids": ["A-1001-1"], "reason": "unwanted", "refund_method": "store_credit"}
        tools.create_return(self.state, **arguments)

        self.assert_error_without_change(tools.create_return, **arguments)

    def test_return_of_several_items_fails_whole_when_one_item_is_unknown(self):
        self.assert_error_without_change(
            tools.create_return,
            order_id="A-1001",
            item_ids=["A-1001-1", "A-1001-9"],
            reason="unwanted",
            refund_method="store_credit",
        )

    def test_exchange_takes_the_new_item_from_stock_and_refuses_an_empty_stock(self):
        self.assert_error_without_change(
            tools.create_exchange, order_id="A-1001", item_id="A-1001-1", new_sku="P-10-L-NAVY", reason="wrong_size"
        )

        result = tools.create_exchange(
            self.state, order_id="A-1001", item_id="A-1001-1", new_sku="P-10-M-NAVY", reason="damaged"
        )

        self.assertNotIn("error", result)
        self.assertEqual(self.state["products"]["P-10"]["variants"][0]["stock"], 3)

    def test_partial_refunds_never_exceed_what_was_paid(self):
        tools.issue_refund(self.state, order_id="A-1002", amount=10, reason="late_delivery")

        self.assert_error_without_change(tools.issue_refund, order_id="A-1002", amount=10, reason="late_delivery")

    def test_refund_after_cancellation_is_refused(self):
        tools.cancel_order(self.state, order_id="A-1002")

        self.assert_error_without_change(tools.issue_refund, order_id="A-1002", amount=18, reason="damaged")

    def test_malformed_arguments_return_an_error(self):
        self.assert_error_without_change(tools.issue_refund, order_id="A-1002", amount="ten", reason="late_delivery")
        self.assert_error_without_change(tools.issue_refund, order_id="A-1002", amount=float("nan"), reason="late_delivery")
        self.assert_error_without_change(tools.issue_refund, order_id="A-1002", amount=5, reason="goodwill")
        self.assert_error_without_change(
            tools.create_return, order_id="A-1001", item_ids=[], reason="unwanted", refund_method="store_credit"
        )
        self.assert_error_without_change(tools.get_order, order_id=None)

    def test_amount_written_as_text_is_accepted(self):
        result = tools.issue_refund(self.state, order_id="A-1002", amount="$10.00", reason="late_delivery")

        self.assertEqual(result["amount"], 10.0)

    def test_missing_optional_fields_get_defaults_and_unknown_fields_are_kept(self):
        state = tools.init_state({"orders": [{"order_id": "A-7", "customer_id": "C-9", "gift": True, "items": []}]})

        self.assertEqual(state["orders"]["A-7"]["status"], "processing")
        self.assertIsNone(state["orders"]["A-7"]["delivered_on"])
        self.assertTrue(state["orders"]["A-7"]["gift"])
        self.assertEqual(state["refunds"], [])

    def test_same_calls_on_the_same_state_give_the_same_ids(self):
        other_state = tools.init_state(copy.deepcopy(INITIAL_STATE))
        arguments = {"order_id": "A-1002", "amount": 5, "reason": "late_delivery"}

        self.assertEqual(tools.issue_refund(self.state, **arguments), tools.issue_refund(other_state, **arguments))

    def test_state_stays_plain_json_after_changes(self):
        tools.create_exchange(self.state, order_id="A-1001", item_id="A-1001-1", new_sku="P-10-M-NAVY", reason="damaged")
        tools.cancel_order(self.state, order_id="A-1002")

        self.assertEqual(json.loads(json.dumps(self.state, allow_nan=False)), self.state)


if __name__ == "__main__":
    unittest.main()
