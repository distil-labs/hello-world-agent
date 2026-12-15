import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENARIO_FILES = [
    ROOT / "building-evals" / "test-dataset" / "test_rollout_specs.jsonl",
    ROOT / "building-model" / "dev-dataset" / "test_rollout_specs.jsonl",
]
sys.path.insert(0, str(ROOT / "agent-definition"))

import store_api
import tools as agent_tools

specification = importlib.util.spec_from_file_location("sandbox_tools", ROOT / "building-evals" / "test-dataset" / "tools.py")
sandbox_tools = importlib.util.module_from_spec(specification)
specification.loader.exec_module(sandbox_tools)


def load_scenarios():
    scenarios = []

    for path in SCENARIO_FILES:
        scenarios.extend(json.loads(line) for line in path.read_text().splitlines())

    return scenarios


def calls_for(records):
    """Return tool calls that reach every record of the store, every change, and the errors of each tool."""
    calls = [
        ("find_customer", {"email": "nobody@mail.example"}),
        ("list_orders", {"customer_id": "C-0"}),
        ("get_order", {"order_id": "A-0"}),
        ("track_shipment", {"order_id": "A-0"}),
        ("check_stock", {"product_id": "P-0"}),
    ]

    for customer in records["customers"].values():
        calls.append(("find_customer", {"email": f" {customer['email'].upper()} "}))
        calls.append(("list_orders", {"customer_id": customer["customer_id"].lower()}))

    for product_id in records["products"]:
        calls.append(("check_stock", {"product_id": product_id}))

    for order_id, order in records["orders"].items():
        calls.append(("get_order", {"order_id": order_id.lower()}))
        calls.append(("track_shipment", {"order_id": order_id}))

    for order_id, order in records["orders"].items():
        first_item_id = order["items"][0]["item_id"]
        last_item_id = order["items"][-1]["item_id"]
        product = records["products"].get(order["items"][-1]["product_id"], {"variants": [{"sku": "P-0-X", "stock": 0}]})
        out_of_stock_skus = [variant["sku"] for variant in product["variants"] if variant["stock"] < 1]
        out_of_stock_sku = out_of_stock_skus[0] if out_of_stock_skus else "P-0-X"
        order_total = sum(item["price"] for item in order["items"])
        calls.extend([
            ("update_shipping_address", {"order_id": order_id, "street": "1 Test Street", "city": "Testville", "postal_code": 12345}),
            ("create_return", {"order_id": order_id, "item_ids": "not a list", "reason": "unwanted", "refund_method": "store_credit"}),
            ("create_return", {"order_id": order_id, "item_ids": [first_item_id], "reason": "bored", "refund_method": "store_credit"}),
            ("create_return", {"order_id": order_id, "item_ids": [first_item_id.lower(), first_item_id], "reason": "unwanted", "refund_method": "store_credit"}),
            ("create_return", {"order_id": order_id, "item_ids": [first_item_id], "reason": "unwanted", "refund_method": "original_payment"}),
            ("create_exchange", {"order_id": order_id, "item_id": last_item_id, "new_sku": "P-0-X", "reason": "wrong_size"}),
            ("create_exchange", {"order_id": order_id, "item_id": last_item_id, "new_sku": out_of_stock_sku, "reason": "wrong_size"}),
            ("create_exchange", {"order_id": order_id, "item_id": last_item_id, "new_sku": product["variants"][0]["sku"].lower(), "reason": "wrong_size"}),
            ("issue_refund", {"order_id": order_id, "amount": "abc", "reason": "damaged"}),
            ("issue_refund", {"order_id": order_id, "amount": order_total + 0.5, "reason": "damaged"}),
            ("issue_refund", {"order_id": order_id, "amount": 5, "reason": "damaged", "item_id": last_item_id}),
            ("issue_refund", {"order_id": order_id, "amount": "$10", "reason": "late_delivery"}),
            ("cancel_order", {"order_id": order_id}),
            ("get_order", {"order_id": order_id}),
        ])

    return calls


class SandboxPortTest(unittest.TestCase):
    """The sandbox tools.py that distil labs runs must answer every call as the agent's tools do through the store's API."""

    @classmethod
    def setUpClass(cls):
        cls.server = store_api.start_in_background(store_api.StoreDatabase(), 0)
        os.environ["ALDER_LANE_STORE_API_URL"] = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_every_call_on_every_scenario_gives_the_same_answer_and_the_same_records(self):
        for scenario in load_scenarios():
            initial_state = scenario["environment_spec"]["initial_state"]
            sandbox_state = sandbox_tools.init_state(initial_state)
            agent_tools.call_store_api("PUT", "/admin/records", initial_state)

            for name, arguments in calls_for(sandbox_tools.init_state(initial_state)):
                sandbox_answer = getattr(sandbox_tools, name)(sandbox_state, **arguments)
                agent_answer = getattr(agent_tools, name)(**arguments)

                self.assertEqual(agent_answer, sandbox_answer, f"{scenario['metadata']['name']} {name} {arguments}")

            agent_records = agent_tools.call_store_api("GET", "/admin/records")

            self.assertEqual(agent_records, {name: sandbox_state[name] for name in agent_records}, scenario["metadata"]["name"])


if __name__ == "__main__":
    unittest.main()
