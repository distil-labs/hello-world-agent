# Agent definition

**TL;DR** This is the agent you start from, as it runs in production. It has a system prompt with the store's 10 rules, and 10 tools in `tools.py` that call the store's web API. distil labs can't call your API while it trains, so step 1 is a sandbox `tools.py`: the same 10 tools over the store's records in memory, answering every call the way the API does. The skill's tools.py composer writes it from what you have: the tool schemas, the system prompt and recorded conversations (`traces.jsonl`). It never reads the API's code. It asks you twice how the API behaves, then scores its file on conversations it held out. Here it scored 86 of 86 held-out calls ([`composer-run/summary.md`](composer-run/summary.md)), and on 300 scenarios it gave the same outcome as the API on every call.

```bash
pip install -r ../requirements.txt
export ALDER_LANE_API_KEY=<distil labs inference API key>
export LUNA_ENDPOINT=<endpoint with openai/gpt-6-luna as its model>
export STUDENT_ENDPOINT=<endpoint of the trained 4B model>
python3 web_app.py --scenario dev-1c      # chat on http://127.0.0.1:8766, store API on http://127.0.0.1:8770
```

The chat page starts the store API, loads the records of one development scenario into it, and shows the orders and every change next to the chat. You can switch between the two models.

| File | What |
| --- | --- |
| `system_prompt.md` | the agent's system prompt: tone, and the 10 store rules |
| `tools.py` | the agent's 10 tools: each sends one request to the store's web API (`ALDER_LANE_STORE_API_URL`) and returns its JSON answer |
| `tool_schemas.json` | the OpenAI-style schemas of the 10 tools, as the model sees them |
| `store_api.py` | a stand-in for the store's backend: a JSON web API over the store's records, which it holds in memory. The composer does not read it |
| `traces.jsonl` | 100 recorded conversations of the agent on Luna (its run on the development scenarios), with every tool call and result, in `openai_messages` format |
| `store-records-example.json` | one store's records, in the format every scenario's `initial_state` uses |
| `composer-run/` | the composer's output: `tools.py` and `summary.md` (the two rounds of questions with the answers, the assumptions, the held-out score) |
| `web_app.py`, `index.html` | the local chat page |

---

## For the coding agent

**Compose the sandbox tools.py.** The rollout track runs a `tools.py` in a sandbox with no network, so the agent's tools cannot reach the store's API there. Follow the skill's playbook `playbooks/compose-tools-py.md`, which writes the file without reading the API's code:

- Inputs: the tool schemas, the system prompt, `tools.py` (the routes, not the server), `traces.jsonl` and `store-records-example.json`. Never read `store_api.py`: it stands for a backend you cannot see.
- The playbook sets a fifth of the conversations aside unread (20 here), writes the file from the other 80, and replays their 321 tool calls against it.
- It stops twice for the user. At the plan, the user corrected three guesses: the API refuses a refund above what is left on the order, refuses an item that already has a return, exchange or refund, and records a refund when it cancels an order. At the gaps, the user decided the order of the checks, prices that are missing, and the error texts that no conversation shows.
- It scores the held-out calls: 86 of 86 matched. The held-out conversations hold no exchange and no refusal except an unknown email, so those parts rest on the user's answers.
- The rules of the contract hold as in any port: `init_state(initial_state)` with every field documented, each tool takes `_state` first, refused calls return `{"error": "..."}` and change nothing, the standard library only. The API carries out any request the store's rules forbid, so the file must too. Only the model enforces the rules, so the evaluations measure the model, not the tools.

**Check it against the API.** The composed file (`composer-run/tools.py`) was compared with the store's API on the calls of `tests/test_sandbox_port.py`, on all 300 scenarios: 18,656 calls. 9,057 answers were identical. On the other 9,599 calls both refused, with different wording, because the composer wrote its own error texts. No call had a different outcome, and the final records were equal in all 300 scenarios.

**The file used in this project.** Every evaluation and training here ran with `../building-evals/test-dataset/tools.py`, written by hand before the composer existed. `tests/test_sandbox_port.py` proves it answers exactly like the API, error texts included. The composer's file differs from it only in the wording of refusals.

**From this folder to the rest of the distil labs inputs** (in `../building-evals/test-dataset/`):

- `job_description.json` → `task_description` is `system_prompt.md` without its final newline, and `tools` is `tool_schemas.json`. `tests/test_agent_definition.py` checks both, and that the agent's tools and the port take the arguments the schemas name.
- `llm_as_a_judge_instructions` restates the 10 rules as checks on a finished conversation. The checks look at the tool calls and the final records as well as the text, for example a yes before every change, the identity check, and the day counts.
- `config.yaml` sets `chat-completion`, with GLM-5.3 low as teacher, judge and simulated customer. The student is Qwen3.5-4B with `enable_thinking: false`, and a conversation has at most 40 messages.

**Facts every scenario depends on.** Today is Monday 2026-03-16, and the delivery date is day 0. A scenario's `metadata.expected_changes` lists the returns, refunds, exchanges, cancellations and new addresses of the right outcome. `../building-evals/check_records.py` compares them with the final records.

**The chat page.**

- `web_app.py` starts `store_api.py` on port 8770 and loads the scenario's records into it through `PUT /admin/records`, a demo-only route. Restart loads them again.
- It calls models at `https://inference.distillabs.ai/v1` (OpenAI-compatible) and runs the tool loop with `tools.py`, at most 12 model calls per customer message. If a model call fails, the page puts back the records from before the message.
- Luna is called with `reasoning.enabled: false` and the student with `chat_template_kwargs.enable_thinking: false`, as in training.
- Demo endpoints:
  - `rollout-demo-luna-fwFdXZ`: a collecting endpoint with fallback `openai/gpt-6-luna`.
  - `rollout-demo-4b-wy4hze`: serves the trained model, with no fallback, so Luna can never answer in its place. It needs a running deployment; see `../building-model/README.md`.
