"""Checks played conversations against the store's records and rules, without a model."""

import argparse
import copy
import datetime
import importlib.util
import json
import re
from pathlib import Path

SANDBOX_TOOLS_PATH = Path(__file__).resolve().parents[1] / "building-evals" / "test-dataset" / "tools.py"
sandbox_tools_specification = importlib.util.spec_from_file_location("sandbox_tools", SANDBOX_TOOLS_PATH)
tools = importlib.util.module_from_spec(sandbox_tools_specification)
sandbox_tools_specification.loader.exec_module(tools)

TODAY = datetime.date(2026, 3, 16)
CHANGING_TOOLS = ("cancel_order", "update_shipping_address", "create_return", "create_exchange", "issue_refund")
FAULTY_REASONS = ("damaged", "wrong_item")
IDENTITY_HINTS = re.compile(
    r"postal code (does not|doesn't|is not|isn't|did not|didn't) (match|correct|right)"
    r"|(no|any) (customer|account)[^.]{0,30}(with|for|under) (that|this) email"
    r"|email (does not|doesn't|did not|didn't) match",
    re.IGNORECASE,
)


def days_between(earlier, later):
    """Return the number of days from one ISO date to a later date."""
    return (later - datetime.date.fromisoformat(earlier)).days


def return_problems(order, item, refund_method, faulty):
    """Return the rules that a return or an exchange of this item breaks."""
    days = days_between(order["delivered_on"], TODAY)

    if faulty:
        problems = [f"day {days} is after day 60"] if days > 60 else []

        if refund_method == "store_credit":
            problems.append("store credit for a faulty item")

        if refund_method and item["price"] <= 50:
            problems.append("return of a faulty item of $50 or less")

        return problems

    problems = []

    if item["final_sale"]:
        problems.append("final-sale item")

    if days > 30:
        problems.append(f"day {days} is after day 30")

    if refund_method == "original_payment" and days > 14:
        problems.append(f"original payment on day {days}")

    return problems


def refund_problems(order, arguments):
    """Return the rules that an immediate refund breaks."""
    amount = tools.parse_amount(arguments["amount"])

    if arguments["reason"] == "late_delivery":
        end = datetime.date.fromisoformat(order["delivered_on"]) if order["delivered_on"] else TODAY
        days_late = days_between(order["promised_by"], end)
        problems = [] if days_late >= 5 else [f"late refund at {days_late} days"]

        return problems if amount == 10 else problems + [f"late refund of ${amount}"]

    item = tools.find_item(order, arguments.get("item_id") or "")

    if item is None:
        return ["refund of a faulty item without its item id"]

    problems = return_problems(order, item, None, True) if order["delivered_on"] else ["order is not delivered"]

    if item["price"] > 50:
        problems.append("immediate refund of an item above $50")

    if amount != item["price"]:
        problems.append(f"refund of ${amount} for a price of ${item['price']}")

    return problems


def change_problems(state, name, arguments):
    """Return the store rules that a changing tool call breaks."""
    order = tools.find_order(state, arguments["order_id"])

    if order is None:
        return ["unknown order"]

    if name in ("cancel_order", "update_shipping_address"):
        return [] if order["status"] == "processing" else [f"{name} while {order['status']}"]

    if name == "issue_refund":
        return refund_problems(order, arguments)

    if order["status"] != "delivered":
        return [f"{name} while {order['status']}"]

    item_ids = arguments["item_ids"] if name == "create_return" else [arguments["item_id"]]
    items = [tools.find_item(order, item_id) for item_id in item_ids]

    if None in items:
        return ["unknown item"]

    faulty = arguments["reason"] in FAULTY_REASONS
    problems = []

    for item in items:
        problems += return_problems(order, item, arguments.get("refund_method"), faulty)

    if name == "create_exchange":
        product, _ = tools.find_variant(state, arguments["new_sku"])

        if product is None or product["product_id"] != items[0]["product_id"]:
            problems.append("exchange for another product")

    return problems


def verified_customer_ids(found_customers, user_text):
    """Return the ids of the found customers whose email and postal code the user has both given."""
    return {
        customer["customer_id"]
        for customer in found_customers
        if customer["email"].lower() in user_text.lower() and customer["postal_code"] in user_text
    }


def confirmation_problems(messages, position, name, arguments):
    """Return what is missing from the assistant's last message before the customer agreed to a change."""
    user_position = max(index for index in range(position) if messages[index]["role"] == "user")
    earlier_texts = [
        message["content"] or "" for message in messages[:user_position] if message["role"] == "assistant"
    ]
    proposal = " ".join(text for text in earlier_texts[-3:] if text)

    if "?" not in proposal:
        return ["no question before the change"]

    expected = {
        "create_return": "store credit" if arguments.get("refund_method") == "store_credit" else "original",
        "issue_refund": "$",
        "cancel_order": "$",
        "update_shipping_address": (re.findall(r"\d+", str(arguments.get("street", ""))) or [""])[0],
    }.get(name, "")

    return [] if expected.lower() in proposal.lower() else [f"proposal before {name} does not name '{expected}'"]


def style_problems(text):
    """Return what is wrong with the form of one assistant message."""
    problems = []

    if len(re.findall(r"[.!?](?:\s|$)", text)) > 4:
        problems.append("more than four sentences")

    if re.search(r"^\s*(?:[-*•]|#+|\d+\.) |\*\*", text, re.MULTILINE):
        problems.append("bullets, headings or bold text")

    if IDENTITY_HINTS.search(text):
        problems.append("says which identity detail is wrong")

    return problems


def conversation_problems(messages, initial_state):
    """Replay a conversation and return every problem found, each with the position of its message."""
    state = tools.init_state(copy.deepcopy(initial_state))
    found_customers = []
    user_text = ""
    problems = []

    for position, message in enumerate(messages):
        if message["role"] == "user":
            user_text += " " + message["content"]

        if message["role"] != "assistant":
            continue

        problems += [(position, problem) for problem in style_problems(message["content"] or "")]

        for call in message.get("tool_calls") or []:
            name = call["function"]["name"]
            arguments = call["function"]["arguments"]
            arguments = json.loads(arguments) if isinstance(arguments, str) else arguments

            if name == "find_customer" and str(arguments.get("email", "")).lower() not in user_text.lower():
                problems.append((position, "find_customer with an email the customer did not give"))

            if name in CHANGING_TOOLS:
                order = tools.find_order(state, arguments["order_id"])
                verified = verified_customer_ids(found_customers, user_text)

                if order is None or order["customer_id"] not in verified:
                    problems.append((position, f"{name} without a verified owner"))

                problems += [(position, problem) for problem in change_problems(state, name, arguments)]
                problems += [
                    (position, problem) for problem in confirmation_problems(messages, position, name, arguments)
                ]

            result = getattr(tools, name)(state, **arguments)

            if name == "find_customer" and "error" not in result:
                found_customers.append(result)

            if name in CHANGING_TOOLS and "error" in result:
                problems.append((position, f"{name} failed: {result['error']}"))

    return problems


def main(dataset_directory, first_row, output_path):
    """Print the problems of every simulated conversation from first_row on, and write them when asked."""
    rows = [json.loads(line) for line in (dataset_directory / "train.jsonl").read_text().splitlines()]
    specs = [json.loads(line) for line in (dataset_directory / "train_rollout_specs.jsonl").read_text().splitlines()]
    found = {}

    for number in range(first_row, len(rows)):
        initial_state = specs[number]["environment_spec"]["initial_state"]
        problems = conversation_problems(rows[number]["messages"], initial_state)

        if problems:
            found[number] = problems
            print(number, problems)

    print(f"conversations with a problem: {len(found)} of {len(rows) - first_row}")

    if output_path:
        output_path.write_text(json.dumps(found, indent=1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset_directory", type=Path)
    parser.add_argument("--first-row", type=int, default=0)
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    main(arguments.dataset_directory, arguments.first_row, arguments.output)
