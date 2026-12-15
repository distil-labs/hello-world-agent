"""The 10 tools of the Alder Lane support agent. They carry out any possible action and check no store rule."""

import copy
import math

RETURN_REASONS = ("unwanted", "wrong_size", "damaged", "wrong_item")
REFUND_REASONS = ("damaged", "wrong_item", "late_delivery")
REFUND_METHODS = ("original_payment", "store_credit")
STATUSES_BEFORE_SHIPPING = ("processing", "packed")


def init_state(initial_state):
    """Build the store's records for one conversation.

    initial_state is a JSON object with three keys:

    customers: object keyed by customer id. Each customer:
        {"customer_id": "C-201", "name": "Nora Whitfield", "email": "nora.whitfield@mail.example",
         "postal_code": "60614"}

    products: object keyed by product id. Each product lists every size and colour the store sells:
        {"product_id": "P-310", "name": "Harbor Rain Jacket", "variants": [
            {"sku": "P-310-M-NAVY", "size": "M", "colour": "navy", "price": 120.0, "stock": 4}]}

    orders: object keyed by order id. Each order:
        {"order_id": "A-1042", "customer_id": "C-201",
         "status": "processing" | "packed" | "shipped" | "delivered" | "cancelled",
         "placed_on": "2026-03-04", "promised_by": "2026-03-10",
         "delivered_on": "2026-03-10" (null unless the status is delivered),
         "shipping_address": {"street": "18 Larch Street", "city": "Chicago", "postal_code": "60614"},
         "tracking": {"carrier": "ParcelWay", "last_scan": "2026-03-10 Chicago, delivered"}
             (null while the status is processing or packed),
         "items": [{"item_id": "A-1042-1", "product_id": "P-310", "sku": "P-310-M-NAVY",
                    "name": "Harbor Rain Jacket", "size": "M", "colour": "navy",
                    "price": 120.0, "final_sale": true}]}

    Prices are US dollars. Dates are YYYY-MM-DD. Every product_id and sku of an order item exists in products.
    Defaults: status "processing", final_sale false, stock 0, dates and tracking null.
    The keys returns, exchanges and refunds start as empty lists and are filled by the tools.
    """
    state = copy.deepcopy(initial_state) if initial_state else {}

    state["customers"] = index_records(state.get("customers"), "customer_id")
    state["products"] = index_records(state.get("products"), "product_id")
    state["orders"] = index_records(state.get("orders"), "order_id")

    for product in state["products"].values():
        product.setdefault("variants", [])

        for variant in product["variants"]:
            variant.setdefault("stock", 0)

    for order in state["orders"].values():
        fill_order_defaults(order)

    for list_name in ("returns", "exchanges", "refunds"):
        state.setdefault(list_name, [])

    return state


def index_records(records, id_field):
    """Return records as an object keyed by id. Accepts an object or a list."""
    if records is None:
        return {}

    if isinstance(records, list):
        return {record[id_field]: record for record in records}

    if not isinstance(records, dict):
        raise ValueError(f"records with {id_field} must be an object or a list")

    for record_id, record in records.items():
        record.setdefault(id_field, record_id)

    return records


def fill_order_defaults(order):
    """Add the optional fields an order leaves out."""
    order.setdefault("status", "processing")
    order.setdefault("items", [])

    for field in ("placed_on", "promised_by", "delivered_on", "shipping_address", "tracking"):
        order.setdefault(field, None)

    for position, item in enumerate(order["items"], start=1):
        item.setdefault("item_id", f"{order['order_id']}-{position}")
        item.setdefault("final_sale", False)
        item["price"] = float(item.get("price", 0))


def find_order(state, order_id):
    """Return the order with this id, or None."""
    return state["orders"].get(str(order_id).strip().upper())


def find_item(order, item_id):
    """Return the item of the order with this id, or None."""
    for item in order["items"]:
        if item["item_id"] == str(item_id).strip().upper():
            return item

    return None


def find_variant(state, sku):
    """Return the product and the variant with this SKU, or None for both."""
    for product in state["products"].values():
        for variant in product["variants"]:
            if variant["sku"] == str(sku).strip().upper():
                return product, variant

    return None, None


def closed_item_error(state, item_id):
    """Return an error text when the item was already returned, exchanged or refunded, otherwise None."""
    for record in state["returns"]:
        if item_id in record["item_ids"]:
            return f"Item {item_id} was already returned in {record['return_id']}."

    for record in state["exchanges"]:
        if item_id == record["item_id"]:
            return f"Item {item_id} was already exchanged in {record['exchange_id']}."

    for record in state["refunds"]:
        if item_id == record["item_id"]:
            return f"Item {item_id} was already refunded in {record['refund_id']}."

    return None


def unrefunded_amount(state, order):
    """Return what the customer paid for the order minus the refunds already made."""
    paid = sum(item["price"] for item in order["items"])
    refunded = sum(record["amount"] for record in state["refunds"] if record["order_id"] == order["order_id"])

    return round(paid - refunded, 2)


def parse_amount(amount):
    """Return the amount as a number rounded to cents, or None when it is not a positive amount."""
    if isinstance(amount, str):
        amount = amount.strip().lstrip("$")

    try:
        number = float(amount)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(number) or number <= 0:
        return None

    return round(number, 2)


def add_refund(state, order, amount, reason, item_id):
    """Record a refund to the original payment method and return the record."""
    refund = {
        "refund_id": f"F-{5001 + len(state['refunds'])}",
        "order_id": order["order_id"],
        "item_id": item_id,
        "amount": amount,
        "reason": reason,
        "refund_method": "original_payment",
    }
    state["refunds"].append(refund)

    return refund


def find_customer(_state, email):
    """Find a customer by email."""
    wanted_email = str(email).strip().lower()

    for customer in _state["customers"].values():
        if str(customer.get("email", "")).lower() == wanted_email:
            return copy.deepcopy(customer)

    return {"error": "No customer has this email."}


def list_orders(_state, customer_id):
    """List the orders of a customer."""
    wanted_id = str(customer_id).strip().upper()

    if wanted_id not in _state["customers"]:
        return {"error": f"Unknown customer {customer_id}."}

    orders = [
        {
            "order_id": order["order_id"],
            "placed_on": order["placed_on"],
            "status": order["status"],
            "items": [item["name"] for item in order["items"]],
        }
        for order in _state["orders"].values()
        if order["customer_id"] == wanted_id
    ]

    return {"orders": orders}


def get_order(_state, order_id):
    """Return an order with its items and its earlier returns, exchanges and refunds."""
    order = find_order(_state, order_id)

    if order is None:
        return {"error": f"Unknown order {order_id}."}

    details = copy.deepcopy(order)

    for list_name in ("returns", "exchanges", "refunds"):
        details[list_name] = [
            copy.deepcopy(record) for record in _state[list_name] if record["order_id"] == order["order_id"]
        ]

    return details


def track_shipment(_state, order_id):
    """Return the shipping progress of an order."""
    order = find_order(_state, order_id)

    if order is None:
        return {"error": f"Unknown order {order_id}."}

    if order["status"] not in ("shipped", "delivered"):
        return {"error": f"Order {order['order_id']} has not shipped. Its status is {order['status']}."}

    tracking = order["tracking"] or {}

    return {
        "order_id": order["order_id"],
        "status": order["status"],
        "carrier": tracking.get("carrier"),
        "last_scan": tracking.get("last_scan"),
        "promised_by": order["promised_by"],
        "delivered_on": order["delivered_on"],
    }


def check_stock(_state, product_id):
    """List every size and colour of a product with its price and stock."""
    product = _state["products"].get(str(product_id).strip().upper())

    if product is None:
        return {"error": f"Unknown product {product_id}."}

    return copy.deepcopy(product)


def update_shipping_address(_state, order_id, street, city, postal_code):
    """Change the shipping address of an order that has not shipped."""
    order = find_order(_state, order_id)

    if order is None:
        return {"error": f"Unknown order {order_id}."}

    if order["status"] not in STATUSES_BEFORE_SHIPPING:
        return {"error": f"The address cannot be changed. Order {order['order_id']} is {order['status']}."}

    order["shipping_address"] = {"street": str(street), "city": str(city), "postal_code": str(postal_code)}

    return {"order_id": order["order_id"], "shipping_address": copy.deepcopy(order["shipping_address"])}


def cancel_order(_state, order_id):
    """Cancel a whole order that has not shipped and refund it in full."""
    order = find_order(_state, order_id)

    if order is None:
        return {"error": f"Unknown order {order_id}."}

    if order["status"] not in STATUSES_BEFORE_SHIPPING:
        return {"error": f"The order cannot be cancelled. Order {order['order_id']} is {order['status']}."}

    amount = unrefunded_amount(_state, order)
    order["status"] = "cancelled"
    add_refund(_state, order, amount, "cancelled", None)

    return {
        "order_id": order["order_id"],
        "status": "cancelled",
        "refunded_amount": amount,
        "refund_method": "original_payment",
    }


def create_return(_state, order_id, item_ids, reason, refund_method):
    """Create a return with a label for items of a delivered order."""
    order = find_order(_state, order_id)

    if order is None:
        return {"error": f"Unknown order {order_id}."}

    if order["status"] != "delivered":
        return {"error": f"Only delivered orders can be returned. Order {order['order_id']} is {order['status']}."}

    if reason not in RETURN_REASONS:
        return {"error": f"reason must be one of {', '.join(RETURN_REASONS)}."}

    if refund_method not in REFUND_METHODS:
        return {"error": f"refund_method must be one of {', '.join(REFUND_METHODS)}."}

    if not isinstance(item_ids, list) or not item_ids:
        return {"error": "item_ids must be a list with at least one item id."}

    returned_item_ids = []
    refund_amount = 0.0

    for item_id in item_ids:
        item = find_item(order, item_id)

        if item is None or item["item_id"] in returned_item_ids:
            return {"error": f"Unknown or repeated item {item_id} in order {order['order_id']}."}

        closed_error = closed_item_error(_state, item["item_id"])

        if closed_error:
            return {"error": closed_error}

        returned_item_ids.append(item["item_id"])
        refund_amount += item["price"]

    record = {
        "return_id": f"R-{3001 + len(_state['returns'])}",
        "order_id": order["order_id"],
        "item_ids": returned_item_ids,
        "reason": reason,
        "refund_method": refund_method,
        "refund_amount": round(refund_amount, 2),
        "label": "sent by email",
    }
    _state["returns"].append(record)

    return copy.deepcopy(record)


def create_exchange(_state, order_id, item_id, new_sku, reason):
    """Send another size or colour for an item of a delivered order and create a return label."""
    order = find_order(_state, order_id)

    if order is None:
        return {"error": f"Unknown order {order_id}."}

    if order["status"] != "delivered":
        return {"error": f"Only delivered orders can be exchanged. Order {order['order_id']} is {order['status']}."}

    if reason not in RETURN_REASONS:
        return {"error": f"reason must be one of {', '.join(RETURN_REASONS)}."}

    item = find_item(order, item_id)

    if item is None:
        return {"error": f"Unknown item {item_id} in order {order['order_id']}."}

    closed_error = closed_item_error(_state, item["item_id"])

    if closed_error:
        return {"error": closed_error}

    product, variant = find_variant(_state, new_sku)

    if variant is None:
        return {"error": f"Unknown SKU {new_sku}."}

    if variant["stock"] < 1:
        return {"error": f"{variant['sku']} is out of stock."}

    variant["stock"] -= 1
    record = {
        "exchange_id": f"E-{4001 + len(_state['exchanges'])}",
        "order_id": order["order_id"],
        "item_id": item["item_id"],
        "new_sku": variant["sku"],
        "new_item": f"{product['name']}, {variant['size']}, {variant['colour']}",
        "reason": reason,
        "label": "sent by email",
    }
    _state["exchanges"].append(record)

    return copy.deepcopy(record)


def issue_refund(_state, order_id, amount, reason, item_id=None):
    """Pay an amount back to the original payment method at once, without a return."""
    order = find_order(_state, order_id)

    if order is None:
        return {"error": f"Unknown order {order_id}."}

    if reason not in REFUND_REASONS:
        return {"error": f"reason must be one of {', '.join(REFUND_REASONS)}."}

    refund_amount = parse_amount(amount)

    if refund_amount is None:
        return {"error": "amount must be a number above 0."}

    if refund_amount > unrefunded_amount(_state, order):
        return {"error": f"The amount is above the ${unrefunded_amount(_state, order):.2f} left to refund on this order."}

    refunded_item_id = None

    if item_id:
        item = find_item(order, item_id)

        if item is None:
            return {"error": f"Unknown item {item_id} in order {order['order_id']}."}

        closed_error = closed_item_error(_state, item["item_id"])

        if closed_error:
            return {"error": closed_error}

        if refund_amount > item["price"]:
            return {"error": f"The amount is above the item's price of ${item['price']:.2f}."}

        refunded_item_id = item["item_id"]

    return copy.deepcopy(add_refund(_state, order, refund_amount, reason, refunded_item_id))
