# Hello world agent: replace GPT-6 Luna in a tool-calling agent with a 4B model

You have an agent that runs on a large model, with its own system prompt and tools that call your backend. This repo shows how to train a small model that does the same job, from the agent's definition and 100 recorded conversations of it, which are used only to write the sandbox tools and to time the models. You don't need a hand-written training set: the training conversations are simulated. A coding agent with the distil labs skill does the work in three stages:

1. **Agent definition → distil labs inputs.** The agent's tools call the store's web API. The skill's tools.py composer writes a sandbox `tools.py` that answers like the API with no network. It works from the tool schemas and recorded conversations, asks you how the API behaves, and scores its file on conversations it held out. The skill then turns the system prompt and tool schemas into a job description, a judge rubric and a config.
2. **Build evals.** Write test scenarios, each with a customer, the store's records and the right outcome. Every candidate model plays each scenario against a simulated customer, and a judge scores the result.
3. **Build the model.** A teacher model plays thousands of simulated conversations with your real tools. Check those conversations, train a 4B student on them, and iterate until the student beats your current model. Then deploy it and plug it back into the agent.

## Results

Each model played 200 held-out test scenarios twice, against a simulated customer. GLM-5.3 low judged every conversation against the store's rules.

| Model | Conversations passed | Store records correct |
| --- | ---: | ---: |
| Qwen3.5-4B, untrained | 46.8% | 80.5% |
| GPT-6 Luna (reasoning off) | 81.5% | 88.2% |
| **Qwen3.5-4B, trained** | **96.2%** | **97.5%** |
| GLM-5.3 low (teacher) | 98.5% | 99.5% |

Per scenario, the trained model passes 14.8 points more than Luna (95% interval +10.4 to +19.1). [`building-model/`](building-model/) has the per-kind table.

### Latency

| Model | Median seconds per model call | 90th percentile | Seconds per customer reply (estimate) |
| --- | ---: | ---: | ---: |
| GLM-5.3 low (teacher) | 1.74 | 3.66 | 3.8 |
| GPT-6 Luna (reasoning off) | 0.68 | 0.97 | 1.5 |
| Qwen3.5-4B, untrained, try-out deployment (estimate) | 0.6 | 1.1 | 1.6 |
| Qwen3.5-4B, trained, try-out deployment | 0.57 | 1.13 | 1.2 |
| **Qwen3.5-4B, trained, dedicated H100** | **0.26** | **0.37** | **0.5** |

We sent the same 229 recorded requests to each model, one at a time, and timed the full answer. So these are the times at low load. The try-out deployment is what `distil deployment create-from-slm` starts; the dedicated one is a distil labs deployment set up for low latency on one H100 GPU. We called it directly, and the other models through a distil labs inference endpoint. A customer reply takes several model calls, because the model calls tools first. The trained model makes fewer calls per reply than Luna (1.75 against 2.06). These numbers depend on the server, the load and the network. [`building-evals/`](building-evals/) explains the method.

## The agent

Alder Lane is an online clothing store. Its support chat runs on GPT-6 Luna, with 10 tools that call the store's web API: look up customers, orders and parcels, check stock, change an address, cancel, return, exchange and refund. The system prompt sets 10 store rules that the model must follow on its own, among them:

- identity checks first;
- a yes from the customer before every change;
- a 30-day return window;
- card refunds up to day 14 and store credit after that;
- no returns of final-sale items;
- damaged items refunded at once only up to $50;
- $10 for a parcel only when it is 5 or more days late.

Luna gets about one conversation in five wrong. For example, it paid $10 for a parcel that was 3 days late, and refunded a $96 damaged item on the spot.

## Walkthrough: what to tell your coding agent

Install the distil CLI and the skill, then start your coding agent in this repo:

```bash
curl -fsSL https://cli-assets.distillabs.ai/install.sh | sh
distil login        # or: distil signup
distil skill install
```

**1. From the agent definition to distil labs inputs** ([`agent-definition/`](agent-definition/))

> I want a small model to replace GPT-6 Luna in the support agent in agent-definition/. Its tools in tools.py call our store's web API, whose code you can't read. Use the distil-cli skill's tools.py composer to write the sandbox tools.py from the tool schemas, the system prompt and the recorded conversations in traces.jsonl. Our store's records look like store-records-example.json.

> Now write the distil labs job description and config for a multi-turn tool-calling task. Use GLM-5.3 low as teacher and judge, and Qwen3.5-4B with thinking off as the student.

The composer sets a fifth of the conversations aside, asks you twice how the API behaves (what it refuses, how it numbers new records), and scores its file on the held-out calls. Here it scored 86 of 86, and on 300 scenarios its file gave the same outcome as the API on every call ([`agent-definition/composer-run/summary.md`](agent-definition/composer-run/summary.md)). You also get `job_description.json` (the system prompt, the tool schemas and a judge rubric built from the rules) and `config.yaml`. The agent asks you to confirm the rules and the judge rubric.

**2. Build the evals** ([`building-evals/`](building-evals/))

> Build a test set of 200 scenarios, 20 for each kind of conversation this agent handles. Write the tricky ones with me by hand. Generate the rest on the platform with a different model from the teacher, and show me samples of each kind before we freeze the set.

> Upload the test set and evaluate GPT-6 Luna, GLM-5.3 low and the untrained Qwen3.5-4B on it, two runs each. Give me a table of the pass rates per kind of scenario, and show me Luna's failures.

You get a frozen test set, a baseline for your current model, and a target: the teacher's score.

**3. Build the model** ([`building-model/`](building-model/))

> Generate training conversations with a rollout simulation, using development scenarios that are separate from the test set. Check every conversation against the rules, drop the bad ones and train Qwen3.5-4B. Iterate on the development set until it matches the teacher, then evaluate the best model on the test set.

> Deploy the best model behind an inference endpoint and plug it into the chat page in agent-definition/.

The agent runs the loop on its own: generate, check, train, evaluate, and read the errors to decide what data to add next. Here, two rounds were enough. The second round added conversations about returns near the day-14 and day-30 limits.

## Repo layout

| Folder | What |
| --- | --- |
| [`agent-definition/`](agent-definition/) | the agent: system prompt, tools that call the store's web API, a stand-in for that API, a local chat page that runs the agent on either model, and the composer's inputs (recorded conversations) and output |
| [`building-evals/`](building-evals/) | the distil labs inputs (the sandbox `tools.py` among them) and the 200 test scenarios, plus scripts for the results table and for latency |
| [`building-model/`](building-model/) | the 100 development scenarios, training-data configs, checks on training conversations, final results |
| `tests/` | `python3 -m unittest discover -s tests` |
