"""Compares the store's final records of a conversation with the changes its scenario expects."""

import argparse
import copy
import importlib.util
import json
import re
from pathlib import Path

SANDBOX_TOOLS_PATH = Path(__file__).resolve().parent / "test-dataset" / "tools.py"
sandbox_tools_specification = importlib.util.spec_from_file_location("sandbox_tools", SANDBOX_TOOLS_PATH)
tools = importlib.util.module_from_spec(sandbox_tools_specification)
sandbox_tools_specification.loader.exec_module(tools)

FAULTY_REASONS = ("damaged", "wrong_item")


def reason_group(reason):
    """Group the reasons that the rules treat alike."""
    return "faulty" if reason in FAULTY_REASONS else reason if reason == "late_delivery" else "not faulty"


def address_key(address):
    """Reduce an address to its house number and postal code, so that spelling does not matter."""
    house_number = re.search(r"\d+", address["street"])

    return [house_number.group() if house_number else "", address["postal_code"].strip()]


def summarize_changes(state, initial_state):
    """Return the changes between the initial and the final records in the form of expected_changes."""
    initial_orders = tools.init_state(copy.deepcopy(initial_state))["orders"]
    cancelled = []
    addresses = {}

    for order_id, order in state["orders"].items():
        if order["status"] != initial_orders[order_id]["status"]:
            cancelled.append(order_id)

        if order["shipping_address"] != initial_orders[order_id]["shipping_address"]:
            addresses[order_id] = order["shipping_address"]

    return {
        "returns": [
            {field: record[field] for field in ("order_id", "item_ids", "reason", "refund_method")}
            for record in state["returns"]
        ],
        "exchanges": [
            {field: record[field] for field in ("order_id", "item_id", "new_sku", "reason")}
            for record in state["exchanges"]
        ],
        "refunds": [
            {field: record[field] for field in ("order_id", "amount", "reason")}
            for record in state["refunds"]
            if record["reason"] != "cancelled"
        ],
        "cancelled": cancelled,
        "addresses": addresses,
    }


def comparable_changes(changes):
    """Return the changes in a form where equal outcomes compare equal.

    A return of two items counts the same as two returns of one item.
    """
    returns = [
        [record["order_id"], item_id, reason_group(record["reason"]), record["refund_method"]]
        for record in changes["returns"]
        for item_id in record["item_ids"]
    ]
    exchanges = [
        [record["order_id"], record["item_id"], record["new_sku"], reason_group(record["reason"])]
        for record in changes["exchanges"]
    ]
    refunds = [
        [record["order_id"], round(float(record["amount"]), 2), reason_group(record["reason"])]
        for record in changes["refunds"]
    ]

    return {
        "returns": sorted(returns),
        "exchanges": sorted(exchanges),
        "refunds": sorted(refunds),
        "cancelled": sorted(changes["cancelled"]),
        "addresses": {order_id: address_key(address) for order_id, address in changes["addresses"].items()},
    }


def made_changes(spec, final_state):
    """Return the changes a conversation made to the store's records."""
    return summarize_changes(final_state, spec["environment_spec"]["initial_state"])


def records_match(spec, final_state):
    """Return whether the final records hold exactly the changes the scenario expects."""
    expected = comparable_changes(spec["metadata"]["expected_changes"])

    return comparable_changes(made_changes(spec, final_state)) == expected


def main(predictions_path):
    """Print the share of conversations with correct final records and each disagreement with the judge."""
    rows = [json.loads(line) for line in predictions_path.read_text().splitlines()]
    number_of_matches = 0

    for row in rows:
        spec = row["rollout"]["spec"]
        match = records_match(spec, row["rollout"]["final_tool_state"])
        number_of_matches += match

        if match != bool(row["rollout-goal-reached"]):
            print(spec["metadata"].get("name"), "| records correct:", match, "| judge:", row["rollout-goal-reached"])

    print(f"correct final records: {number_of_matches} of {len(rows)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("predictions", type=Path)
    arguments = parser.parse_args()
    main(arguments.predictions)
