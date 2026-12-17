"""Measures how long a model behind an inference endpoint takes to answer the agent's recorded requests."""

import argparse
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path

from openai import OpenAI

REPO_DIRECTORY = Path(__file__).resolve().parent.parent
RECORDED_CONVERSATIONS = REPO_DIRECTORY / "agent-definition" / "traces.jsonl"
DEFAULT_BASE_URL = "https://inference.distillabs.ai/v1"
REQUEST_SETTINGS = {
    "luna": {"reasoning": {"enabled": False}},
    "glm-low": {"reasoning": {"effort": "low"}},
    "student": {"chat_template_kwargs": {"enable_thinking": False}},
}


def with_arguments_as_text(message):
    """Return the message with its tool-call arguments as JSON text, the form the chat completions API takes."""
    if "tool_calls" not in message:
        return message

    tool_calls = []

    for tool_call in message["tool_calls"]:
        function = {**tool_call["function"], "arguments": json.dumps(tool_call["function"]["arguments"])}
        tool_calls.append({**tool_call, "function": function})

    return {**message, "tool_calls": tool_calls}


def recorded_requests(conversation_count):
    """Return the request behind every assistant message of the first recorded conversations."""
    requests = []

    for line in RECORDED_CONVERSATIONS.read_text().splitlines()[:conversation_count]:
        conversation = json.loads(line)
        messages = [with_arguments_as_text(message) for message in conversation["messages"]]

        for position, message in enumerate(messages):
            if message["role"] == "assistant":
                requests.append({"messages": messages[:position], "tools": conversation["tools"]})

    return requests


def time_request(client, endpoint, request, extra_body):
    """Send one request and return its duration in seconds and its token counts."""
    start = time.perf_counter()
    response = client.chat.completions.create(
        model=endpoint,
        messages=request["messages"],
        tools=request["tools"],
        temperature=0.7,
        max_tokens=4096,
        extra_body=extra_body,
    )
    seconds = time.perf_counter() - start

    return {
        "seconds": seconds,
        "input_tokens": response.usage.prompt_tokens,
        "output_tokens": response.usage.completion_tokens,
    }


def percentile(values, fraction):
    """Return the smallest value that at least this fraction of the values do not exceed."""
    return sorted(values)[math.ceil(fraction * len(values)) - 1]


def main(endpoint, model, base_url, conversation_count, output_path):
    """Time every recorded request, one at a time, then print the summary and save the timings."""
    client = OpenAI(base_url=base_url, api_key=os.environ["ALDER_LANE_API_KEY"], max_retries=0, timeout=120)
    requests = recorded_requests(conversation_count)
    extra_body = REQUEST_SETTINGS[model]
    time_request(client, endpoint, requests[0], extra_body)
    timings = []

    for number, request in enumerate(requests, start=1):
        timings.append(time_request(client, endpoint, request, extra_body))
        print(f"\r{number}/{len(requests)}", end="", file=sys.stderr)

    seconds = [timing["seconds"] for timing in timings]
    output_tokens = [timing["output_tokens"] for timing in timings]
    output_path.write_text(json.dumps(timings, indent=1))

    print(f"\n{model}: {len(timings)} requests")
    print(f"seconds per request: median {statistics.median(seconds):.2f}, mean {statistics.mean(seconds):.2f}, 90th percentile {percentile(seconds, 0.9):.2f}")
    print(f"output tokens per request: mean {statistics.mean(output_tokens):.0f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("endpoint", help="unique name of the inference endpoint, or the model name on your own server")
    parser.add_argument("--model", choices=REQUEST_SETTINGS, required=True, help="which request settings to use")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="chat completions API to call")
    parser.add_argument("--conversations", type=int, default=30, help="how many recorded conversations to replay")
    parser.add_argument("--output", type=Path, required=True, help="JSON file for the timings")
    arguments = parser.parse_args()
    main(arguments.endpoint, arguments.model, arguments.base_url, arguments.conversations, arguments.output)
