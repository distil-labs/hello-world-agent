"""Local web page for the Alder Lane support agent: the chat next to the store's records."""

import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from openai import OpenAI, OpenAIError

AGENT_DIRECTORY = Path(__file__).resolve().parent
DEVELOPMENT_SCENARIOS = AGENT_DIRECTORY.parent / "building-model" / "dev-dataset" / "test_rollout_specs.jsonl"
sys.path.insert(0, str(AGENT_DIRECTORY))

import store_api
import tools

SYSTEM_PROMPT = (AGENT_DIRECTORY / "system_prompt.md").read_text().strip()
TOOL_SCHEMAS = json.loads((AGENT_DIRECTORY / "tool_schemas.json").read_text())
TOOL_NAMES = {entry["function"]["name"] for entry in TOOL_SCHEMAS}
BASE_URL = "https://inference.distillabs.ai/v1"
MAX_MODEL_CALLS_PER_TURN = 12

MODELS = {
    "luna": {
        "label": "GPT-6 Luna",
        "endpoint_variable": "LUNA_ENDPOINT",
        "extra_body": {"reasoning": {"enabled": False}},
    },
    "student": {
        "label": "Our 4B",
        "endpoint_variable": "STUDENT_ENDPOINT",
        "extra_body": {"chat_template_kwargs": {"enable_thinking": False}},
    },
}


def load_demo_scenario(scenario_name):
    """Return the development scenario with this name."""
    specs = DEVELOPMENT_SCENARIOS.read_text().splitlines()

    for line in specs:
        spec = json.loads(line)

        if spec["metadata"]["name"] == scenario_name:
            return spec

    raise ValueError(f"No development scenario is named {scenario_name}")


def run_tool(name, arguments_text):
    """Run one tool call against the store's API and return its result, with errors in the form the platform uses."""
    if name not in TOOL_NAMES:
        return f"Error: ValueError: unknown tool {name}"

    try:
        return getattr(tools, name)(**json.loads(arguments_text or "{}"))
    except Exception as error:
        return f"Error: {type(error).__name__}: {error}"


def answer_customer(client, model, messages):
    """Let the model call tools until it answers the customer. Extends messages in place."""
    for _ in range(MAX_MODEL_CALLS_PER_TURN):
        response = client.chat.completions.create(
            model=os.environ[model["endpoint_variable"]],
            messages=messages,
            tools=TOOL_SCHEMAS,
            temperature=0.7,
            max_tokens=4096,
            extra_body=model["extra_body"],
        )
        message = response.choices[0].message
        assistant_message = {"role": "assistant", "content": message.content or ""}

        if message.tool_calls:
            assistant_message["tool_calls"] = [tool_call.model_dump() for tool_call in message.tool_calls]

        messages.append(assistant_message)

        if not message.tool_calls:
            return

        for tool_call in message.tool_calls:
            result = run_tool(tool_call.function.name, tool_call.function.arguments)
            content = result if isinstance(result, str) else json.dumps(result)
            messages.append({"role": "tool", "tool_call_id": tool_call.id, "content": content})

    raise RuntimeError("The model kept calling tools without answering the customer.")


class Conversation:
    """One chat, with the store's API holding the records of one development scenario."""

    def __init__(self, scenario):
        self.scenario = scenario
        self.restart()

    def restart(self):
        """Forget the chat and load the scenario's records into the store's API."""
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        tools.call_store_api("PUT", "/admin/records", self.scenario["environment_spec"]["initial_state"])

    def describe(self):
        """Return what the page shows."""
        records = tools.call_store_api("GET", "/admin/records")

        return {
            "models": {key: model["label"] for key, model in MODELS.items()},
            "customer_story": self.scenario["user_spec"]["rollout_specific_user_instructions"],
            "messages": self.messages[1:],
            "records": {name: records[name] for name in ("customers", "orders", "returns", "exchanges", "refunds")},
        }


def build_handler(client, conversation):
    """Return the request handler of the page."""

    class Handler(BaseHTTPRequestHandler):
        def send_body(self, status, content_type, body):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, status, value):
            self.send_body(status, "application/json", json.dumps(value).encode())

        def do_GET(self):
            if self.path == "/api/conversation":
                self.send_json(200, conversation.describe())
                return

            self.send_body(200, "text/html; charset=utf-8", (AGENT_DIRECTORY / "index.html").read_bytes())

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            request = json.loads(self.rfile.read(length) or b"{}")

            if self.path == "/api/restart":
                conversation.restart()
                self.send_json(200, conversation.describe())
                return

            messages = [*conversation.messages, {"role": "user", "content": request["text"]}]
            records_before_message = tools.call_store_api("GET", "/admin/records")

            try:
                answer_customer(client, MODELS[request["model"]], messages)
            except (OpenAIError, RuntimeError, KeyError) as error:
                tools.call_store_api("PUT", "/admin/records", records_before_message)
                self.send_json(502, {"error": f"{type(error).__name__}: {error}"})
                return

            conversation.messages = messages
            self.send_json(200, conversation.describe())

        def log_message(self, *arguments):
            pass

    return Handler


def main(scenario_name, port, store_api_port):
    store_api.start_in_background(store_api.StoreDatabase(), store_api_port)
    os.environ["ALDER_LANE_STORE_API_URL"] = f"http://127.0.0.1:{store_api_port}"
    client = OpenAI(base_url=os.environ.get("ALDER_LANE_BASE_URL", BASE_URL), api_key=os.environ["ALDER_LANE_API_KEY"])
    conversation = Conversation(load_demo_scenario(scenario_name))
    server = ThreadingHTTPServer(("127.0.0.1", port), build_handler(client, conversation))

    print(f"Open http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default="dev-1c", help="development scenario whose records the store holds")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--store-api-port", type=int, default=8770, help="port of the store API that the page starts")
    arguments = parser.parse_args()
    main(arguments.scenario, arguments.port, arguments.store_api_port)
