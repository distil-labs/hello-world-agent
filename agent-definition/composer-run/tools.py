"""The 10 tools of the Alder Lane support agent, over an in-memory copy of the store's records.

The store's API carries out any possible action and checks no store rule. A refused call returns
{"error": "<message>"} and changes nothing.
"""

import copy

RETURN_REASONS = ["unwanted", "wrong_size", "damaged", "wrong_item"]
REFUND_REASONS = ["damaged", "wrong_item", "late_delivery"]
REFUND_METHODS = ["original_payment", "store_credit"]
ADDRESS_CHANGE_STATUSES = ("processing", "packed")
TRACKABLE_STATUSES = ("shipped", "delivered")
RETURN_LABEL = "sent by email"
FIRST_RETURN_NUMBER = 3001
FIRST_EXCHANGE_NUMBER = 4001
FIRST_REFUND_NUMBER = 5001


def init_state(initial_state):
    """Build the conversation's state from the store's records, in the format of the store's export.

    initial_state is a dict. Three top-level keys are dicts keyed by record id:

    - "customers": {customer_id: {"customer_id": "C-201", "name": str, "email": str, "postal_code": str}}
    - "products": {product_id: {"product_id": "P-310", "name": str,
        "variants": [{"sku": "P-310-M-NAVY", "size": str, "colour": str, "price": float, "stock": int}]}}
    - "orders": {order_id: {"order_id": "A-1101", "customer_id": "C-201",
        "status": "processing" | "packed" | "shipped" | "delivered" | "cancelled",
        "placed_on": "YYYY-MM-DD", "promised_by": "YYYY-MM-DD", "delivered_on": "YYYY-MM-DD" or None,
        "shipping_address": {"street": str, "city": str, "postal_code": str},
        "tracking": {"carrier": str, "last_scan": str} or None (None before the order ships),
        "items": [{"item_id": "A-1101-1", "product_id": "P-315", "sku": "P-315-M-WHITE", "name": str,
                   "size": str, "colour": str, "price": float, "final_sale": bool}]}}

    Three top-level keys are store-wide lists of earlier actions, each record with its order_id:

    - "returns": [{"return_id": "R-3001", "order_id": str, "item_ids": [str], "reason": str,
                   "refund_method": str, "refund_amount": float, "label": "sent by email"}]
    - "exchanges": [{"exchange_id": "E-4001", "order_id": str, "item_id": str, "new_sku": str,
                     "new_item": "<name>, <size>, <colour>", "reason": str, "label": "sent by email"}]
    - "refunds": [{"refund_id": "F-5001", "order_id": str, "item_id": str or None, "amount": float,
                   "reason": "damaged" | "wrong_item" | "late_delivery" | "cancelled",
                   "refund_method": "original_payment"}]

    Defaults: a missing top-level dict is {} and a missing top-level list is []. In an order, a missing
    status is "processing", a missing delivered_on or tracking is None, missing items are []. In an item,
    a missing item_id is "<order_id>-<position>" (from 1), a missing final_sale is false and a missing price
    is 0.0. Prices are stored as floats. Every other key, known or not, is kept unchanged.
    """
    state = copy.deepcopy(initial_state)

    for collection_name in ("customers", "products", "orders"):
        state.setdefault(collection_name, {})
        if not isinstance(state[collection_name], dict):
            raise TypeError(f"initial_state[{collection_name!r}] must be a dict keyed by id")

    for history_name in ("returns", "exchanges", "refunds"):
        state.setdefault(history_name, [])
        if not isinstance(state[history_name], list):
            raise TypeError(f"initial_state[{history_name!r}] must be a list")

    for order_key, order in state["orders"].items():
        if not isinstance(order, dict) or not isinstance(order.get("items", []), list):
            raise TypeError(f"order {order_key!r} must be a dict with an 'items' list")

        order.setdefault("order_id", order_key)
        order.setdefault("status", "processing")
        order.setdefault("delivered_on", None)
        order.setdefault("tracking", None)
        order.setdefault("items", [])
        order["items"] = [
            normalized_item(order["order_id"], position, item)
            for position, item in enumerate(order["items"], start=1)
        ]

    for product_key, product in state["products"].items():
        if not isinstance(product, dict) or not isinstance(product.get("variants", []), list):
            raise TypeError(f"product {product_key!r} must be a dict with a 'variants' list")

        product.setdefault("product_id", product_key)
        for variant in product.setdefault("variants", []):
            if isinstance(variant.get("price"), int) and not isinstance(variant.get("price"), bool):
                variant["price"] = float(variant["price"])

    for customer_key, customer in state["customers"].items():
        if not isinstance(customer, dict):
            raise TypeError(f"customer {customer_key!r} must be a dict")

        customer.setdefault("customer_id", customer_key)

    return state


def normalized_item(order_id, position, item):
    """Return an order item with item_id first, final_sale and price defaulted, and its price as a float."""
    if not isinstance(item, dict):
        raise TypeError(f"order {order_id!r}: every item must be a dict")

    normalized = {"item_id": item.get("item_id", f"{order_id}-{position}")}
    normalized.update(item)
    normalized.setdefault("final_sale", False)
    normalized.setdefault("price", 0.0)

    if isinstance(normalized.get("price"), int) and not isinstance(normalized.get("price"), bool):
        normalized["price"] = float(normalized["price"])

    return normalized


def same_id(stored, given):
    """Return whether a stored id or email matches a given one after trimming spaces, ignoring case."""
    return str(stored).strip().lower() == str(given).strip().lower()


def find_record(records, given_id):
    """Return the record of a dict keyed by id whose key matches the given id, or None."""
    for record_id, record in records.items():
        if same_id(record_id, given_id):
            return record

    return None


def find_item(order, given_item_id):
    """Return the item of an order whose item_id matches the given id, or None."""
    for item in order["items"]:
        if same_id(item["item_id"], given_item_id):
            return item

    return None


def find_variant(_state, given_sku):
    """Return the product and variant of any product whose SKU matches the given SKU, or (None, None)."""
    for product in _state["products"].values():
        for variant in product["variants"]:
            if same_id(variant.get("sku", ""), given_sku):
                return product, variant

    return None, None


def enum_error(argument_name, value, allowed_values):
    """Return the error for an argument outside its allowed values, or None when it is allowed."""
    if value in allowed_values:
        return None

    return {"error": f"Invalid {argument_name} {value!r}. Allowed values: {', '.join(allowed_values)}."}


def as_text(value):
    """Return an address field as text: a number given in place of a string is converted."""
    if isinstance(value, str):
        return value

    return str(value)


def closing_record_id(_state, order_id, item_id):
    """Return the id of the earlier return, exchange or item refund of an item, or None."""
    for return_record in _state["returns"]:
        if same_id(return_record.get("order_id", ""), order_id) and any(same_id(returned, item_id) for returned in return_record.get("item_ids", [])):
            return return_record.get("return_id")

    for exchange in _state["exchanges"]:
        if same_id(exchange.get("order_id", ""), order_id) and same_id(exchange.get("item_id", ""), item_id):
            return exchange.get("exchange_id")

    for refund in _state["refunds"]:
        if same_id(refund.get("order_id", ""), order_id) and refund.get("item_id") is not None and same_id(refund["item_id"], item_id):
            return refund.get("refund_id")

    return None


def amount_left_to_refund(_state, order):
    """Return the order's item prices minus every refund so far on the order."""
    item_total = sum(item["price"] for item in order["items"])
    refunded_total = sum(refund.get("amount", 0) for refund in _state["refunds"] if same_id(refund.get("order_id", ""), order["order_id"]))

    return round(item_total - refunded_total, 2)


def parsed_amount(amount):
    """Return the amount as a float rounded to cents, accepting text such as "$10", or None if it is not a number."""
    if isinstance(amount, bool):
        return None

    if isinstance(amount, (int, float)):
        return round(float(amount), 2)

    if isinstance(amount, str):
        try:
            return round(float(amount.strip().lstrip("$").strip()), 2)
        except ValueError:
            return None

    return None


def find_customer(_state, email):
    """Find a customer by email."""
    for customer in _state["customers"].values():
        if same_id(customer.get("email", ""), email):
            return copy.deepcopy(customer)

    return {"error": "No customer has this email."}


def list_orders(_state, customer_id):
    """List the orders of a customer."""
    customer = find_record(_state["customers"], customer_id)
    if customer is None:
        return {"error": f"Unknown customer {customer_id}."}

    orders = [
        {
            "order_id": order["order_id"],
            "placed_on": order.get("placed_on"),
            "status": order["status"],
            "items": [item.get("name") for item in order["items"]],
        }
        for order in _state["orders"].values()
        if same_id(order.get("customer_id", ""), customer["customer_id"])
    ]

    return {"orders": orders}


def get_order(_state, order_id):
    """Return an order with its items and its earlier returns, exchanges and refunds."""
    order = find_record(_state["orders"], order_id)
    if order is None:
        return {"error": f"Unknown order {order_id}."}

    result = {
        key: copy.deepcopy(order.get(key))
        for key in ("order_id", "customer_id", "status", "placed_on", "promised_by", "delivered_on", "shipping_address", "tracking", "items")
    }
    for history_name in ("returns", "exchanges", "refunds"):
        result[history_name] = [copy.deepcopy(record) for record in _state[history_name] if same_id(record.get("order_id", ""), order["order_id"])]

    return result


def track_shipment(_state, order_id):
    """Return the shipping progress of an order that has shipped."""
    order = find_record(_state["orders"], order_id)
    if order is None:
        return {"error": f"Unknown order {order_id}."}

    if order["status"] not in TRACKABLE_STATUSES:
        return {"error": f"Order {order['order_id']} is {order['status']} and has not shipped."}

    tracking = order["tracking"] or {}

    return {
        "order_id": order["order_id"],
        "status": order["status"],
        "carrier": tracking.get("carrier"),
        "last_scan": tracking.get("last_scan"),
        "promised_by": order.get("promised_by"),
        "delivered_on": order["delivered_on"],
    }


def check_stock(_state, product_id):
    """List every size and colour of a product with its price and stock."""
    product = find_record(_state["products"], product_id)
    if product is None:
        return {"error": f"Unknown product {product_id}."}

    return copy.deepcopy(product)


def update_shipping_address(_state, order_id, street, city, postal_code):
    """Change the shipping address of an order that is processing or packed."""
    order = find_record(_state["orders"], order_id)
    if order is None:
        return {"error": f"Unknown order {order_id}."}

    if order["status"] not in ADDRESS_CHANGE_STATUSES:
        return {"error": f"Order {order['order_id']} is {order['status']}; its shipping address can no longer be changed."}

    order["shipping_address"] = {"street": as_text(street), "city": as_text(city), "postal_code": as_text(postal_code)}

    return {"order_id": order["order_id"], "shipping_address": copy.deepcopy(order["shipping_address"])}


def cancel_order(_state, order_id):
    """Cancel a whole processing or packed order and refund what is left to refund on it."""
    order = find_record(_state["orders"], order_id)
    if order is None:
        return {"error": f"Unknown order {order_id}."}

    if order["status"] not in ADDRESS_CHANGE_STATUSES:
        return {"error": f"Order {order['order_id']} is {order['status']} and can no longer be cancelled."}

    refunded_amount = amount_left_to_refund(_state, order)
    order["status"] = "cancelled"
    _state["refunds"].append({
        "refund_id": f"F-{FIRST_REFUND_NUMBER + len(_state['refunds'])}",
        "order_id": order["order_id"],
        "item_id": None,
        "amount": refunded_amount,
        "reason": "cancelled",
        "refund_method": "original_payment",
    })

    return {"order_id": order["order_id"], "status": "cancelled", "refunded_amount": refunded_amount, "refund_method": "original_payment"}


def create_return(_state, order_id, item_ids, reason, refund_method):
    """Create a return with a label for items of a delivered order."""
    order = find_record(_state["orders"], order_id)
    if order is None:
        return {"error": f"Unknown order {order_id}."}

    if order["status"] != "delivered":
        return {"error": f"Order {order['order_id']} is {order['status']}; only items of a delivered order can be returned."}

    if error := enum_error("reason", reason, RETURN_REASONS):
        return error

    if error := enum_error("refund_method", refund_method, REFUND_METHODS):
        return error

    if not isinstance(item_ids, list) or not item_ids or not all(isinstance(item_id, str) for item_id in item_ids):
        return {"error": f"Invalid item_ids {item_ids!r}. It must be a non-empty list of item ids."}

    items = []
    for given_item_id in item_ids:
        item = find_item(order, given_item_id)
        if item is None:
            return {"error": f"Order {order['order_id']} has no item {given_item_id}."}

        if any(item is chosen for chosen in items):
            return {"error": f"Item {item['item_id']} is listed twice."}

        if earlier_id := closing_record_id(_state, order["order_id"], item["item_id"]):
            return {"error": f"Item {item['item_id']} is already closed by {earlier_id}."}

        items.append(item)

    return_record = {
        "return_id": f"R-{FIRST_RETURN_NUMBER + len(_state['returns'])}",
        "order_id": order["order_id"],
        "item_ids": [item["item_id"] for item in items],
        "reason": reason,
        "refund_method": refund_method,
        "refund_amount": round(sum(item["price"] for item in items), 2),
        "label": RETURN_LABEL,
    }
    _state["returns"].append(return_record)

    return copy.deepcopy(return_record)


def create_exchange(_state, order_id, item_id, new_sku, reason):
    """Send another variant for an item of a delivered order, lower its stock and create a return label."""
    order = find_record(_state["orders"], order_id)
    if order is None:
        return {"error": f"Unknown order {order_id}."}

    if order["status"] != "delivered":
        return {"error": f"Order {order['order_id']} is {order['status']}; only items of a delivered order can be exchanged."}

    if error := enum_error("reason", reason, RETURN_REASONS):
        return error

    item = find_item(order, item_id)
    if item is None:
        return {"error": f"Order {order['order_id']} has no item {item_id}."}

    if earlier_id := closing_record_id(_state, order["order_id"], item["item_id"]):
        return {"error": f"Item {item['item_id']} is already closed by {earlier_id}."}

    product, variant = find_variant(_state, new_sku)
    if variant is None:
        return {"error": f"Unknown SKU {new_sku}."}

    if variant.get("stock", 0) <= 0:
        return {"error": f"SKU {variant['sku']} is out of stock."}

    variant["stock"] -= 1
    exchange = {
        "exchange_id": f"E-{FIRST_EXCHANGE_NUMBER + len(_state['exchanges'])}",
        "order_id": order["order_id"],
        "item_id": item["item_id"],
        "new_sku": variant["sku"],
        "new_item": f"{product['name']}, {variant['size']}, {variant['colour']}",
        "reason": reason,
        "label": RETURN_LABEL,
    }
    _state["exchanges"].append(exchange)

    return copy.deepcopy(exchange)


def issue_refund(_state, order_id, amount, reason, item_id=None):
    """Pay an amount back to the original payment method at once, without a return."""
    order = find_record(_state["orders"], order_id)
    if order is None:
        return {"error": f"Unknown order {order_id}."}

    if error := enum_error("reason", reason, REFUND_REASONS):
        return error

    refund_amount = parsed_amount(amount)
    if refund_amount is None or refund_amount <= 0:
        return {"error": f"Invalid amount {amount!r}. It must be a positive number of US dollars."}

    left_to_refund = amount_left_to_refund(_state, order)
    if refund_amount > left_to_refund:
        return {"error": f"Amount {refund_amount:.2f} is above what is left to refund on order {order['order_id']} ({left_to_refund:.2f})."}

    item = None
    if item_id is not None:
        item = find_item(order, item_id)
        if item is None:
            return {"error": f"Order {order['order_id']} has no item {item_id}."}

        if earlier_id := closing_record_id(_state, order["order_id"], item["item_id"]):
            return {"error": f"Item {item['item_id']} is already closed by {earlier_id}."}

        if refund_amount > item["price"]:
            return {"error": f"Amount {refund_amount:.2f} is above the price of item {item['item_id']} ({item['price']:.2f})."}

    refund = {
        "refund_id": f"F-{FIRST_REFUND_NUMBER + len(_state['refunds'])}",
        "order_id": order["order_id"],
        "item_id": item["item_id"] if item else None,
        "amount": refund_amount,
        "reason": reason,
        "refund_method": "original_payment",
    }
    _state["refunds"].append(refund)

    return copy.deepcopy(refund)
