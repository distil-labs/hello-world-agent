"""The 10 tools of the Alder Lane support agent. Each one calls the store's web API and returns its JSON answer.

The API carries out any possible action and checks no store rule. A refused request returns {"error": "..."}.
"""

import json
import os
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

DEFAULT_STORE_API_URL = "http://127.0.0.1:8770"


def call_store_api(method, path, body=None):
    """Send one request to the store's API at ALDER_LANE_STORE_API_URL and return the JSON answer, errors included."""
    base_url = os.environ.get("ALDER_LANE_STORE_API_URL", DEFAULT_STORE_API_URL)
    data = json.dumps(body).encode() if body is not None else None
    request = Request(base_url + path, data=data, method=method, headers={"Content-Type": "application/json"})

    try:
        with urlopen(request, timeout=10) as response:
            return json.loads(response.read())
    except HTTPError as error:
        return json.loads(error.read())


def path_part(value):
    """Return the value as one escaped segment of a URL path."""
    return quote(str(value), safe="")


def find_customer(email):
    """Find a customer by email."""
    return call_store_api("GET", "/customers?" + urlencode({"email": str(email)}))


def list_orders(customer_id):
    """List the orders of a customer."""
    return call_store_api("GET", f"/customers/{path_part(customer_id)}/orders")


def get_order(order_id):
    """Return an order with its items and its earlier returns, exchanges and refunds."""
    return call_store_api("GET", f"/orders/{path_part(order_id)}")


def track_shipment(order_id):
    """Return the shipping progress of an order."""
    return call_store_api("GET", f"/orders/{path_part(order_id)}/tracking")


def check_stock(product_id):
    """List every size and colour of a product with its price and stock."""
    return call_store_api("GET", f"/products/{path_part(product_id)}")


def update_shipping_address(order_id, street, city, postal_code):
    """Change the shipping address of an order that has not shipped."""
    address = {"street": street, "city": city, "postal_code": postal_code}

    return call_store_api("PUT", f"/orders/{path_part(order_id)}/shipping-address", address)


def cancel_order(order_id):
    """Cancel a whole order that has not shipped and refund it in full."""
    return call_store_api("POST", f"/orders/{path_part(order_id)}/cancellation", {})


def create_return(order_id, item_ids, reason, refund_method):
    """Create a return with a label for items of a delivered order."""
    request_body = {"item_ids": item_ids, "reason": reason, "refund_method": refund_method}

    return call_store_api("POST", f"/orders/{path_part(order_id)}/returns", request_body)


def create_exchange(order_id, item_id, new_sku, reason):
    """Send another size or colour for an item of a delivered order and create a return label."""
    request_body = {"item_id": item_id, "new_sku": new_sku, "reason": reason}

    return call_store_api("POST", f"/orders/{path_part(order_id)}/exchanges", request_body)


def issue_refund(order_id, amount, reason, item_id=None):
    """Pay an amount back to the original payment method at once, without a return."""
    request_body = {"amount": amount, "reason": reason, "item_id": item_id}

    return call_store_api("POST", f"/orders/{path_part(order_id)}/refunds", request_body)
