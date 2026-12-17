# This repo

The Alder Lane support agent, an online clothing store's chat agent with 10 tools, and the distil labs project that trains a 4B model to replace GPT-6 Luna in it. Use the distil-cli skill and the `distil` CLI for all distil labs work. Each folder's README starts with a summary for people and ends with details for a coding agent.

- `agent-definition/`: the agent. `system_prompt.md` (the store's 10 rules), `tools.py` (the 10 tools; each calls the store's web API), `store_api.py` (a stand-in for that API, records in memory), `tool_schemas.json`, the chat page `web_app.py` with `index.html`, and the inputs and output of the skill's tools.py composer: `traces.jsonl` (100 recorded Luna conversations), `store-records-example.json` and `composer-run/` (its `tools.py` and `summary.md`).
- `building-evals/test-dataset/`: the Dataset to upload for evaluations: `job_description.json` (the system prompt, the tool schemas and the judge's instructions), `config.yaml` (teacher and judge GLM-5.3 low, student Qwen3.5-4B, thinking off), `test_rollout_specs.jsonl` (the 200 test scenarios, 20 for each of 10 kinds in `metadata.kind`, with the changes of the right outcome in `metadata.expected_changes`), and `tools.py`, the sandbox version of the agent's tools that distil labs runs, used for every job here (`tests/test_sandbox_port.py` checks it answers like the API). `check_records.py` and `results_table.py` score evaluation predictions; `measure_latency.py` (in `building-evals/`) times a model on the recorded requests.
- `building-model/`: `dev-dataset/` (the 100 development scenarios), the training-data configs, and `validate_conversations.py` and `check_scenarios.py` (checks on training conversations).
- `tests/`: `python3 -m unittest discover -s tests`.

Evaluation predictions (`distil teacher-evaluation download-predictions` or `distil student-evaluation download-predictions`) hold one line per scenario: the scenario is `.rollout.spec` (its name is `.rollout.spec.metadata.name`), the conversation is `.rollout.conversation_history.messages`, the final records are `.rollout.final_tool_state`, and the judge's pass is `."rollout-goal-reached"`. Score them with `building-evals/results_table.py`.

A downloaded training Dataset (`distil dataset download`) holds `train.jsonl`, one whole conversation per line as `{"messages": [...], "tools": [...]}` (roles system, user, assistant with `tool_calls`, tool), `turn_by_turn_train.jsonl`, one training row per assistant turn in the same format, and `train_rollout_specs.jsonl`, the scenario behind each conversation.

Today in every scenario is Monday 2026-03-16. To show a scenario, print only its story and kind: `jq -c '{kind: .metadata.kind, story: .user_spec.rollout_specific_user_instructions}' <specs file>`.
