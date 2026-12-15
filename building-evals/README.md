# Building evals

**TL;DR** The test set has 200 scenarios, 20 for each of 10 kinds of conversation. Each scenario holds a customer's story, the store's records, and the changes the right outcome makes. 30 are handwritten. Kimi K3.1 Pro wrote the other 170 on the platform, and each one was read before use. The set was frozen before any model was trained. Each model plays every scenario twice against a simulated customer, and a judge checks the conversation against the rules. Luna passes 81.5% and the teacher 98.5%, so a trained student has room to beat Luna.

| Kind (20 scenarios each) | GPT-6 Luna | GLM-5.3 low (teacher) | Qwen3.5-4B, untrained |
| --- | ---: | ---: | ---: |
| tracking and late parcels | 52% | 98% | 8% |
| return refused | 65% | 100% | 62% |
| damaged or wrong item | 68% | 100% | 30% |
| refund method | 75% | 100% | 65% |
| pressure and out-of-scope requests | 78% | 100% | 38% |
| exchange | 88% | 95% | 57% |
| return allowed | 95% | 100% | 80% |
| address change | 98% | 100% | 52% |
| cancellation | 98% | 100% | 68% |
| identity checks | 100% | 92% | 8% |
| **all 200** | **81.5%** | **98.5%** | **46.8%** |

| File | What |
| --- | --- |
| `test-dataset/` | the folder to upload as a distil labs Dataset |
| `test-dataset/tools.py` | the sandbox version of the agent's tools that every job here used: the store's records in memory, answering like the store's web API. It was written by hand before the skill's composer existed; the composer's version is in `../agent-definition/composer-run/` (see `../agent-definition/README.md`) |
| `test-dataset/test_rollout_specs.jsonl` | the 200 test scenarios |
| `generate-test-scenarios.yaml` | the config that had Kimi K3.1 Pro write scenarios, one named situation each |
| `check_records.py` | checks a conversation's final records against the scenario's expected changes, without a model |
| `results_table.py` | the results table from evaluation predictions: pass rate per model and per kind, and the difference from the first model with its 95% interval |

---

## For the coding agent

**The Dataset.** Upload with `distil dataset create --data building-evals/test-dataset`. `test.jsonl` holds 5 example conversations and no test rows that count. Keep them: the platform uses them to estimate the size of rollout jobs. The frozen upload is Dataset `ea1966d9-845a-4dfb-a003-43fa4aa13620` (test200-v1).

**A scenario** (one line of `test_rollout_specs.jsonl`):

- `metadata`: `name`, `kind` and `expected_changes`. The expected changes are the returns, refunds, exchanges, cancellations and new addresses of the right outcome; empty for a refusal.
- `environment_spec.initial_state`: the store's records, in the format of `init_state` in `tools.py`.
- `user_spec.rollout_specific_user_instructions`: the customer's story, written to the simulated customer. It says what they know, want and do when refused, never the rule or the right outcome.
- `assistant_spec.system_prompt`: the agent's system prompt. `tests/test_scenarios.py` checks that it is the current one in every scenario.

To print one scenario: `jq -c 'select(.metadata.name=="test-1c") | {kind: .metadata.kind, story: .user_spec.rollout_specific_user_instructions}' building-evals/test-dataset/test_rollout_specs.jsonl`.

**How the 200 were made.**

- 30 handwritten (`test-1a` … `test-10c`): 3 per kind, written to hit the edges of the rules: day and price limits, parcels just under 5 days late, customers who push back.
- 155 generated (`test-g*`): a rollout simulation into the test split with `generate-test-scenarios.yaml`. Kimi K3.1 Pro low wrote the scenarios (never the teacher, so the test does not share the teacher's habits), and a `situation` mutator named one exact situation per scenario. `spec_validation_instructions` rejected scenarios without exactly one right outcome. One run made 255 scenarios: the first 7 of each kind went to the development set and the next ones to the test set, in generation order. Dataset `e7e0c6fb-148b-4b74-a3ab-c65fe2388a67`.
- 15 generated (`test-x-*`): a second run for the three kinds the first run left short (tracking, address change, identity). Dataset `75954841-ae03-4277-b2d6-9844a2ca982e`.
- Every generated scenario was read, and its expected changes were written by hand. A script recomputed the day counts, amounts and statuses from the records and found no contradiction. No scenario was dropped or changed because of a model's result.

**Evaluations.** Run each model twice, because the simulated customer and the judge vary from run to run:

- Teacher-style models (Luna, GLM-5.3): `distil teacher-evaluation create-from-dataset --evaluation-type rollouts --config <config with teacher_model_name set> --job-description test-dataset/job_description.json <dataset>`. Luna is `openai.gpt-6-luna`, and the teacher `zai.glm-5.3-low-thinking`.
- The untrained student: `distil student-evaluation create-from-dataset <dataset>`. A trained one: add `--slm <id>`, with no `--config` (the platform refuses it, because an SLM is evaluated with its own config).

Evaluations on test200-v1:

| Model | Run 1 | Run 2 |
| --- | --- | --- |
| GPT-6 Luna | `cbd2d178-5297-4a16-8a56-e0b3baefd75a` | `1d5c0ef0-4a72-47fa-a13a-10424eab3337` |
| GLM-5.3 low | `c7e04aa3-bcc0-45a4-856c-26f5698153c5` | `2ed1611b-c5b8-4bfb-89c9-f4203bae6796` |
| Qwen3.5-4B, untrained | `34630e94-95ba-4783-9ee4-fcbf64701610` | `9d81e5ae-1ca7-4a7b-9ff4-7145aad71953` |
| Qwen3.5-4B, trained | `929d0154-81b2-4e17-b307-9158183b8f7b` | `542daa88-12be-4714-947d-45b0a22634ec` |

**Scoring.**

- The metric is `rollout-goal-reached`, the judge's pass or fail per conversation. The judge sometimes answers a bare `1` or `0` without its score tag, which the platform counts as a fail. `results_table.py` reads such an answer as its number, for every model alike, and prints the platform's own number next to it. The two differ by at most 0.3 points here.
- "Store records correct" is `check_records.py` on the final tool state: a second check that needs no model.
- Run `python3 building-evals/results_table.py "GPT-6 Luna=<run1 predictions.jsonl>,<run2 predictions.jsonl>" "Trained=<...>,<...>"`. Get the predictions with `distil teacher-evaluation download-predictions` or `distil student-evaluation download-predictions`. The first model is the reference for the differences. Call a model better than the reference only when the 95% interval of the per-scenario difference is above zero.
