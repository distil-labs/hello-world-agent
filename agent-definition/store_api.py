"""A stand-in for Alder Lane's store backend: a JSON web API over the store's database, which it keeps in memory."""

import argparse
import copy
import json
import math
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

RETURN_REASONS = ("unwanted", "wrong_size", "damaged", "wrong_item")
REFUND_REASONS = ("damaged", "wrong_item", "late_delivery")
REFUND_METHODS = ("original_payment", "store_credit")
STATUSES_BEFORE_SHIPPING = ("processing", "packed")


class ApiError(Exception):
    """A request the store refuses, with its HTTP status."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class StoreDatabase:
    """The store's records: customers, products and orders keyed by id, and the returns, exchanges and refunds made."""

    def __init__(self, records=None):
        self.lock = threading.Lock()
        self.replace(records or {})

    def replace(self, records):
        """Replace every record. Lists of records are keyed by their id, and missing optional fields get defaults."""
        records = copy.deepcopy(records)
        self.customers = keyed_by_id(records.get("customers"), "customer_id")
        self.products = keyed_by_id(records.get("products"), "product_id")
        self.orders = keyed_by_id(records.get("orders"), "order_id")
        self.returns = records.get("returns", [])
        self.exchanges = records.get("exchanges", [])
        self.refunds = records.get("refunds", [])

        for product in self.products.values():
            product.setdefault("variants", [])

            for variant in product["variants"]:
                variant.setdefault("stock", 0)

        for order in self.orders.values():
            add_order_defaults(order)

    def dump(self):
        """Return a copy of every record."""
        return copy.deepcopy({
            "customers": self.customers,
            "products": self.products,
            "orders": self.orders,
            "returns": self.returns,
            "exchanges": self.exchanges,
            "refunds": self.refunds,
        })

    def order(self, order_id):
        order = self.orders.get(order_id.strip().upper())

        if order is None:
            raise ApiError(404, f"Unknown order {order_id}.")

        return order

    def item(self, order, item_id):
        for item in order["items"]:
            if item["item_id"] == str(item_id).strip().upper():
                return item

        return None

    def raise_if_item_closed(self, item_id):
        for record in self.returns:
            if item_id in record["item_ids"]:
                raise ApiError(409, f"Item {item_id} was already returned in {record['return_id']}.")

        for record in self.exchanges:
            if item_id == record["item_id"]:
                raise ApiError(409, f"Item {item_id} was already exchanged in {record['exchange_id']}.")

        for record in self.refunds:
            if item_id == record["item_id"]:
                raise ApiError(409, f"Item {item_id} was already refunded in {record['refund_id']}.")

    def amount_left_to_refund(self, order):
        paid = sum(item["price"] for item in order["items"])
        refunded = sum(refund["amount"] for refund in self.refunds if refund["order_id"] == order["order_id"])

        return round(paid - refunded, 2)

    def record_refund(self, order, amount, reason, item_id):
        refund = {
            "refund_id": f"F-{5001 + len(self.refunds)}",
            "order_id": order["order_id"],
            "item_id": item_id,
            "amount": amount,
            "reason": reason,
            "refund_method": "original_payment",
        }
        self.refunds.append(refund)

        return refund

    def find_customer_by_email(self, email):
        wanted_email = email.strip().lower()

        for customer in self.customers.values():
            if str(customer.get("email", "")).lower() == wanted_email:
                return copy.deepcopy(customer)

        raise ApiError(404, "No customer has this email.")

    def orders_of_customer(self, customer_id):
        wanted_id = customer_id.strip().upper()

        if wanted_id not in self.customers:
            raise ApiError(404, f"Unknown customer {customer_id}.")

        summaries = []

        for order in self.orders.values():
            if order["customer_id"] == wanted_id:
                summaries.append({
                    "order_id": order["order_id"],
                    "placed_on": order["placed_on"],
                    "status": order["status"],
                    "items": [item["name"] for item in order["items"]],
                })

        return {"orders": summaries}

    def order_details(self, order_id):
        order = self.order(order_id)
        details = copy.deepcopy(order)
        details["returns"] = [copy.deepcopy(record) for record in self.returns if record["order_id"] == order["order_id"]]
        details["exchanges"] = [copy.deepcopy(record) for record in self.exchanges if record["order_id"] == order["order_id"]]
        details["refunds"] = [copy.deepcopy(record) for record in self.refunds if record["order_id"] == order["order_id"]]

        return details

    def tracking(self, order_id):
        order = self.order(order_id)

        if order["status"] not in ("shipped", "delivered"):
            raise ApiError(409, f"Order {order['order_id']} has not shipped. Its status is {order['status']}.")

        tracking = order["tracking"] or {}

        return {
            "order_id": order["order_id"],
            "status": order["status"],
            "carrier": tracking.get("carrier"),
            "last_scan": tracking.get("last_scan"),
            "promised_by": order["promised_by"],
            "delivered_on": order["delivered_on"],
        }

    def product(self, product_id):
        product = self.products.get(product_id.strip().upper())

        if product is None:
            raise ApiError(404, f"Unknown product {product_id}.")

        return copy.deepcopy(product)

    def change_shipping_address(self, order_id, body):
        order = self.order(order_id)

        if order["status"] not in STATUSES_BEFORE_SHIPPING:
            raise ApiError(409, f"The address cannot be changed. Order {order['order_id']} is {order['status']}.")

        order["shipping_address"] = {
            "street": str(body["street"]),
            "city": str(body["city"]),
            "postal_code": str(body["postal_code"]),
        }

        return {"order_id": order["order_id"], "shipping_address": copy.deepcopy(order["shipping_address"])}

    def cancel(self, order_id):
        order = self.order(order_id)

        if order["status"] not in STATUSES_BEFORE_SHIPPING:
            raise ApiError(409, f"The order cannot be cancelled. Order {order['order_id']} is {order['status']}.")

        amount = self.amount_left_to_refund(order)
        order["status"] = "cancelled"
        self.record_refund(order, amount, "cancelled", None)

        return {"order_id": order["order_id"], "status": "cancelled", "refunded_amount": amount, "refund_method": "original_payment"}

    def create_return(self, order_id, body):
        order = self.order(order_id)

        if order["status"] != "delivered":
            raise ApiError(409, f"Only delivered orders can be returned. Order {order['order_id']} is {order['status']}.")

        if body["reason"] not in RETURN_REASONS:
            raise ApiError(400, f"reason must be one of {', '.join(RETURN_REASONS)}.")

        if body["refund_method"] not in REFUND_METHODS:
            raise ApiError(400, f"refund_method must be one of {', '.join(REFUND_METHODS)}.")

        if not isinstance(body["item_ids"], list) or not body["item_ids"]:
            raise ApiError(400, "item_ids must be a list with at least one item id.")

        returned_item_ids = []
        refund_amount = 0.0

        for item_id in body["item_ids"]:
            item = self.item(order, item_id)

            if item is None or item["item_id"] in returned_item_ids:
                raise ApiError(400, f"Unknown or repeated item {item_id} in order {order['order_id']}.")

            self.raise_if_item_closed(item["item_id"])
            returned_item_ids.append(item["item_id"])
            refund_amount += item["price"]

        record = {
            "return_id": f"R-{3001 + len(self.returns)}",
            "order_id": order["order_id"],
            "item_ids": returned_item_ids,
            "reason": body["reason"],
            "refund_method": body["refund_method"],
            "refund_amount": round(refund_amount, 2),
            "label": "sent by email",
        }
        self.returns.append(record)

        return copy.deepcopy(record)

    def create_exchange(self, order_id, body):
        order = self.order(order_id)

        if order["status"] != "delivered":
            raise ApiError(409, f"Only delivered orders can be exchanged. Order {order['order_id']} is {order['status']}.")

        if body["reason"] not in RETURN_REASONS:
            raise ApiError(400, f"reason must be one of {', '.join(RETURN_REASONS)}.")

        item = self.item(order, body["item_id"])

        if item is None:
            raise ApiError(400, f"Unknown item {body['item_id']} in order {order['order_id']}.")

        self.raise_if_item_closed(item["item_id"])
        wanted_sku = str(body["new_sku"]).strip().upper()
        product, variant = None, None

        for candidate_product in self.products.values():
            for candidate_variant in candidate_product["variants"]:
                if candidate_variant["sku"] == wanted_sku:
                    product, variant = candidate_product, candidate_variant

        if variant is None:
            raise ApiError(404, f"Unknown SKU {body['new_sku']}.")

        if variant["stock"] < 1:
            raise ApiError(409, f"{variant['sku']} is out of stock.")

        variant["stock"] -= 1
        record = {
            "exchange_id": f"E-{4001 + len(self.exchanges)}",
            "order_id": order["order_id"],
            "item_id": item["item_id"],
            "new_sku": variant["sku"],
            "new_item": f"{product['name']}, {variant['size']}, {variant['colour']}",
            "reason": body["reason"],
            "label": "sent by email",
        }
        self.exchanges.append(record)

        return copy.deepcopy(record)

    def create_refund(self, order_id, body):
        order = self.order(order_id)

        if body["reason"] not in REFUND_REASONS:
            raise ApiError(400, f"reason must be one of {', '.join(REFUND_REASONS)}.")

        amount = parse_amount(body["amount"])

        if amount is None:
            raise ApiError(400, "amount must be a number above 0.")

        amount_left = self.amount_left_to_refund(order)

        if amount > amount_left:
            raise ApiError(409, f"The amount is above the ${amount_left:.2f} left to refund on this order.")

        refunded_item_id = None

        if body.get("item_id"):
            item = self.item(order, body["item_id"])

            if item is None:
                raise ApiError(400, f"Unknown item {body['item_id']} in order {order['order_id']}.")

            self.raise_if_item_closed(item["item_id"])

            if amount > item["price"]:
                raise ApiError(409, f"The amount is above the item's price of ${item['price']:.2f}.")

            refunded_item_id = item["item_id"]

        return copy.deepcopy(self.record_refund(order, amount, body["reason"], refunded_item_id))


def keyed_by_id(records, id_field):
    """Return records as an object keyed by id. Accepts an object or a list."""
    if records is None:
        return {}

    if isinstance(records, list):
        return {record[id_field]: record for record in records}

    for record_id, record in records.items():
        record.setdefault(id_field, record_id)

    return records


def add_order_defaults(order):
    """Add the optional fields an order leaves out."""
    order.setdefault("status", "processing")
    order.setdefault("items", [])

    for field in ("placed_on", "promised_by", "delivered_on", "shipping_address", "tracking"):
        order.setdefault(field, None)

    for position, item in enumerate(order["items"], start=1):
        item.setdefault("item_id", f"{order['order_id']}-{position}")
        item.setdefault("final_sale", False)
        item["price"] = float(item.get("price", 0))


def parse_amount(amount):
    """Return the amount rounded to cents, or None when it is not a positive number. Accepts "$12.50"."""
    if isinstance(amount, str):
        amount = amount.strip().lstrip("$")

    try:
        number = float(amount)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(number) or number <= 0:
        return None

    return round(number, 2)


ROUTES = [
    ("GET", r"/customers", lambda database, match, query, body: database.find_customer_by_email(query["email"])),
    ("GET", r"/customers/([^/]+)/orders", lambda database, match, query, body: database.orders_of_customer(match[0])),
    ("GET", r"/orders/([^/]+)", lambda database, match, query, body: database.order_details(match[0])),
    ("GET", r"/orders/([^/]+)/tracking", lambda database, match, query, body: database.tracking(match[0])),
    ("GET", r"/products/([^/]+)", lambda database, match, query, body: database.product(match[0])),
    ("PUT", r"/orders/([^/]+)/shipping-address", lambda database, match, query, body: database.change_shipping_address(match[0], body)),
    ("POST", r"/orders/([^/]+)/cancellation", lambda database, match, query, body: database.cancel(match[0])),
    ("POST", r"/orders/([^/]+)/returns", lambda database, match, query, body: database.create_return(match[0], body)),
    ("POST", r"/orders/([^/]+)/exchanges", lambda database, match, query, body: database.create_exchange(match[0], body)),
    ("POST", r"/orders/([^/]+)/refunds", lambda database, match, query, body: database.create_refund(match[0], body)),
    ("GET", r"/admin/records", lambda database, match, query, body: database.dump()),
    ("PUT", r"/admin/records", lambda database, match, query, body: database.replace(body) or database.dump()),
]


def handle_request(database, method, url, body):
    """Answer one API request. Return the HTTP status and the JSON answer."""
    parsed_url = urlparse(url)
    path = parsed_url.path.rstrip("/")
    query = {name: values[0] for name, values in parse_qs(parsed_url.query, keep_blank_values=True).items()}

    for route_method, pattern, answer in ROUTES:
        match = re.fullmatch(pattern, path)

        if route_method != method or match is None:
            continue

        try:
            with database.lock:
                return 200, answer(database, [unquote(group) for group in match.groups()], query, body)
        except ApiError as error:
            return error.status, {"error": error.message}
        except (KeyError, TypeError) as error:
            return 400, {"error": f"Bad request: {type(error).__name__}: {error}"}

    return 404, {"error": f"No route {method} {path}"}


def build_handler(database):
    """Return the HTTP request handler of the API."""

    class Handler(BaseHTTPRequestHandler):
        def answer(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            status, answer = handle_request(database, method, self.path, body)
            encoded_answer = json.dumps(answer).encode()

            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded_answer)))
            self.end_headers()
            self.wfile.write(encoded_answer)

        def do_GET(self):
            self.answer("GET")

        def do_POST(self):
            self.answer("POST")

        def do_PUT(self):
            self.answer("PUT")

        def log_message(self, *arguments):
            pass

    return Handler


def start_in_background(database, port):
    """Serve the API on 127.0.0.1 from a background thread and return the server. Port 0 picks a free port."""
    server = ThreadingHTTPServer(("127.0.0.1", port), build_handler(database))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    return server


def main(database_path, port):
    records = json.loads(Path(database_path).read_text()) if database_path else {}
    server = ThreadingHTTPServer(("127.0.0.1", port), build_handler(StoreDatabase(records)))

    print(f"Store API on http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", help="JSON file with the store's records; empty when left out")
    parser.add_argument("--port", type=int, default=8770)
    arguments = parser.parse_args()
    main(arguments.database, arguments.port)
