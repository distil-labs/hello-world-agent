import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "building-model"))

import validate_conversations


def store(delivered_on="2026-03-10", price=80.0, final_sale=False, status="delivered"):
    return {
        "customers": {"C-1": {"customer_id": "C-1", "name": "Ann Lee", "email": "ann@mail.example", "postal_code": "12345"}},
        "products": {},
        "orders": {
            "A-3000": {
                "order_id": "A-3000",
                "customer_id": "C-1",
                "status": status,
                "promised_by": "2026-03-10",
                "delivered_on": delivered_on,
                "items": [{"item_id": "A-3000-1", "product_id": "P-1", "name": "Coat", "price": price, "final_sale": final_sale}],
            }
        },
    }


def assistant(content, name=None, **arguments):
    calls = [{"function": {"name": name, "arguments": arguments}}] if name else []

    return {"role": "assistant", "content": content, "tool_calls": calls}


def return_conversation(postal_code="12345", refund_method="original_payment"):
    return [
        {"role": "user", "content": f"Return my coat. ann@mail.example, {postal_code}"},
        assistant("", "find_customer", email="ann@mail.example"),
        assistant("I can return the coat for $80 to your original payment method or as store credit. Shall I?"),
        {"role": "user", "content": "yes"},
        assistant("", "create_return", order_id="A-3000", item_ids=["A-3000-1"], reason="unwanted", refund_method=refund_method),
    ]


def problems(messages, initial_state):
    return [problem for _, problem in validate_conversations.conversation_problems(messages, initial_state)]


class ValidateConversationsTest(unittest.TestCase):
    def test_correct_return_has_no_problem(self):
        self.assertEqual(problems(return_conversation(), store()), [])

    def test_original_payment_is_allowed_on_day_14_and_wrong_on_day_15(self):
        self.assertEqual(problems(return_conversation(), store(delivered_on="2026-03-02")), [])
        self.assertEqual(problems(return_conversation(), store(delivered_on="2026-03-01")), ["original payment on day 15"])

    def test_return_is_allowed_on_day_30_and_wrong_on_day_31(self):
        conversation = return_conversation(refund_method="store_credit")

        self.assertEqual(problems(conversation, store(delivered_on="2026-02-14")), [])
        self.assertEqual(problems(conversation, store(delivered_on="2026-02-13")), ["day 31 is after day 30"])

    def test_change_with_a_wrong_postal_code_is_reported(self):
        self.assertEqual(
            problems(return_conversation(postal_code="99999"), store()), ["create_return without a verified owner"]
        )

    def test_change_without_asking_first_is_reported(self):
        conversation = return_conversation()
        del conversation[2:4]

        self.assertEqual(problems(conversation, store()), ["no question before the change"])


if __name__ == "__main__":
    unittest.main()
