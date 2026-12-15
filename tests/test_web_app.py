import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent-definition"))

import store_api
import web_app


class ScriptedClient:
    """Stands in for the model endpoint and answers with prepared messages."""

    def __init__(self, messages):
        self.remaining_messages = list(messages)
        self.requested_models = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, model, **arguments):
        self.requested_models.append(model)

        return SimpleNamespace(choices=[SimpleNamespace(message=self.remaining_messages.pop(0))])


def tool_call_message(name, arguments):
    call = {"id": "call-1", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
    function = SimpleNamespace(**call["function"])

    return SimpleNamespace(content=None, tool_calls=[SimpleNamespace(id="call-1", function=function, model_dump=lambda: call)])


def text_message(text):
    return SimpleNamespace(content=text, tool_calls=None)


class WebAppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = store_api.start_in_background(store_api.StoreDatabase(), 0)
        os.environ["ALDER_LANE_STORE_API_URL"] = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        os.environ["LUNA_ENDPOINT"] = "luna-endpoint"
        os.environ["STUDENT_ENDPOINT"] = "student-endpoint"
        self.conversation = web_app.Conversation(web_app.load_demo_scenario("dev-3b"))

    def test_a_forbidden_refund_shows_in_the_records(self):
        refund = {"order_id": "A-1042", "amount": 120, "reason": "damaged"}
        client = ScriptedClient([tool_call_message("issue_refund", refund), text_message("Done.")])

        web_app.answer_customer(client, web_app.MODELS["student"], self.conversation.messages)

        self.assertEqual(self.conversation.describe()["records"]["refunds"][0]["amount"], 120)
        self.assertEqual(client.requested_models, ["student-endpoint", "student-endpoint"])

    def test_a_broken_tool_call_is_reported_to_the_model_and_changes_nothing(self):
        result = web_app.run_tool("cancel_order", '{"order": "A-1042"}')

        self.assertTrue(result.startswith("Error: TypeError"))
        self.assertEqual(self.conversation.describe()["records"]["refunds"], [])

    def test_restart_restores_the_records(self):
        web_app.run_tool("issue_refund", '{"order_id": "A-1042", "amount": 5, "reason": "damaged"}')

        self.conversation.restart()

        self.assertEqual(self.conversation.describe()["records"]["refunds"], [])


if __name__ == "__main__":
    unittest.main()
