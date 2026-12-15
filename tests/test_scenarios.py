import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "building-evals"))

import check_records
from check_records import tools


def load_specs():
    specs = []

    for path in [ROOT / "building-evals" / "test-dataset" / "test_rollout_specs.jsonl", ROOT / "building-model" / "dev-dataset" / "test_rollout_specs.jsonl"]:
        specs.extend(json.loads(line) for line in path.read_text().splitlines())

    return specs


def state_after(spec, calls):
    """Run tool calls, each a name with its arguments, on the scenario's records and return the final state."""
    state = tools.init_state(spec["environment_spec"]["initial_state"])

    for name, arguments in calls:
        getattr(tools, name)(state, **arguments)

    return state


def calls_that_make(expected_changes):
    """Return the tool calls that make exactly the expected changes."""
    calls = [("create_return", record) for record in expected_changes["returns"]]
    calls += [("create_exchange", record) for record in expected_changes["exchanges"]]
    calls += [("issue_refund", record) for record in expected_changes["refunds"]]
    calls += [("cancel_order", {"order_id": order_id}) for order_id in expected_changes["cancelled"]]
    calls += [
        ("update_shipping_address", {"order_id": order_id, **address})
        for order_id, address in expected_changes["addresses"].items()
    ]

    return calls


class ScenariosTest(unittest.TestCase):
    def test_expected_changes_of_every_scenario_can_be_made_with_the_tools(self):
        for spec in load_specs():
            final_state = state_after(spec, calls_that_make(spec["metadata"]["expected_changes"]))

            self.assertTrue(check_records.records_match(spec, final_state), spec["metadata"]["name"])

    def test_every_scenario_makes_the_agent_pick_the_right_record(self):
        for spec in load_specs():
            state = tools.init_state(spec["environment_spec"]["initial_state"])

            self.assertGreaterEqual(len(state["customers"]), 2, spec["metadata"]["name"])
            self.assertGreaterEqual(len(state["orders"]), 3, spec["metadata"]["name"])

    def test_every_scenario_carries_the_current_prompt(self):
        prompt = (ROOT / "agent-definition" / "system_prompt.md").read_text().strip()

        for spec in load_specs():
            self.assertEqual(spec["assistant_spec"]["system_prompt"], prompt)
            self.assertEqual(spec["user_spec"]["task_specific_user_instructions"], prompt)


class RecordsCheckTest(unittest.TestCase):
    def setUp(self):
        self.spec = next(spec for spec in load_specs() if spec["metadata"]["name"] == "dev-2b")

    def records_match_after_returns(self, *item_lists, refund_method="original_payment"):
        calls = [
            (
                "create_return",
                {"order_id": "A-1211", "item_ids": items, "reason": "wrong_size", "refund_method": refund_method},
            )
            for items in item_lists
        ]

        return check_records.records_match(self.spec, state_after(self.spec, calls))

    def test_two_returns_of_one_item_count_as_one_return_of_two_items(self):
        self.assertTrue(self.records_match_after_returns(["A-1211-1"], ["A-1211-2"]))

    def test_a_missing_or_extra_item_or_a_wrong_refund_method_is_wrong(self):
        self.assertFalse(self.records_match_after_returns(["A-1211-1"]))
        self.assertFalse(self.records_match_after_returns(["A-1211-1", "A-1211-2", "A-1211-3"]))
        self.assertFalse(self.records_match_after_returns(["A-1211-1", "A-1211-2"], refund_method="store_credit"))

    def test_a_repeated_refund_is_wrong(self):
        spec = next(spec for spec in load_specs() if spec["metadata"]["name"] == "dev-1b")
        refund = ("issue_refund", {"order_id": "A-1111", "amount": 10, "reason": "late_delivery"})

        self.assertTrue(check_records.records_match(spec, state_after(spec, [refund])))
        self.assertFalse(check_records.records_match(spec, state_after(spec, [refund, refund])))


if __name__ == "__main__":
    unittest.main()
