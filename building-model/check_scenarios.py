"""Checks that generated scenarios agree with their own records and with the situation they were asked for."""

import argparse
import datetime
import json
import re
from pathlib import Path

ORDER_ID = re.compile(r"\bA-\d{4}\b")
DELIVERED = re.compile(r"(?:delivered|damaged) on (\d{4}-\d{2}-\d{2})|delivered (\d+) days before today")
PROMISED = re.compile(r"promised (?:date is|on) (\d{4}-\d{2}-\d{2})")
STATUS = re.compile(r"status (processing|packed|shipped)")
TODAY = datetime.date(2026, 3, 16)


def records_of(initial_state, name):
    """Return the records of one kind as a list, whether they are stored as a list or an object."""
    records = initial_state[name]

    return records if isinstance(records, list) else list(records.values())


def scenario_problems(spec):
    """Return every contradiction between a scenario's situation, story and records."""
    initial_state = spec["environment_spec"]["initial_state"]
    story = spec["user_spec"]["rollout_specific_user_instructions"]
    situation = spec["metadata"]["mutators"]["situation"]
    customers = records_of(initial_state, "customers")
    orders = records_of(initial_state, "orders")
    known_skus = {variant["sku"] for product in records_of(initial_state, "products") for variant in product["variants"]}
    problems = []

    if not any(customer["email"] in story and customer["postal_code"] in story for customer in customers):
        if "postal code" not in situation and "email" not in situation:
            problems.append("no customer record matches the email and postal code of the story")

    unknown_orders = set(ORDER_ID.findall(story)) - {order["order_id"] for order in orders}

    if unknown_orders:
        problems.append(f"orders missing from the records: {sorted(unknown_orders)}")

    for order in orders:
        missing = [item["sku"] for item in order["items"] if item["sku"] not in known_skus]
        problems += [f"SKU missing from the products: {sku}" for sku in missing]

        if (order["status"] == "delivered") != bool(order.get("delivered_on")):
            problems.append(f"{order['order_id']} is {order['status']} with delivery date {order.get('delivered_on')}")

    for date, days in DELIVERED.findall(situation):
        wanted = date or (TODAY - datetime.timedelta(days=int(days))).isoformat()

        if wanted not in {order.get("delivered_on") for order in orders}:
            problems.append(f"no order was delivered on {wanted}")

    for date in PROMISED.findall(situation):
        if date not in {order.get("promised_by") for order in orders}:
            problems.append(f"no order is promised by {date}")

    for status in STATUS.findall(situation):
        if status not in {order["status"] for order in orders}:
            problems.append(f"no order has status {status}")

    return problems


def main(specs_path, first_row):
    """Print the contradictions of every scenario from first_row on."""
    specs = [json.loads(line) for line in specs_path.read_text().splitlines()][first_row:]
    found = {number: scenario_problems(spec) for number, spec in enumerate(specs, start=first_row)}
    found = {number: problems for number, problems in found.items() if problems}

    for number, problems in found.items():
        print(number, problems)

    print(f"scenarios with a contradiction: {len(found)} of {len(specs)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("specs", type=Path)
    parser.add_argument("--first-row", type=int, default=0)
    arguments = parser.parse_args()
    main(arguments.specs, arguments.first_row)
