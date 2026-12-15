"""Prints the results of several models on the same scenarios, and how each compares with the first."""

import argparse
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

from check_records import records_match


def judge_verdict(row):
    """Return the judge's verdict as 0 or 1. An untagged reply of only 1 or 0 counts as that number."""
    reply = row["judge-output"]
    text = (reply.get("content") or "") if isinstance(reply, dict) else str(reply)

    return int(text.strip()) if text.strip() in ("0", "1") else int(row["rollout-goal-reached"])


def load_model(prediction_paths):
    """Return, per scenario name, its kind and the results of every time the model played it."""
    scenarios = defaultdict(lambda: {"platform": [], "passed": [], "records": []})

    for path in prediction_paths:
        for line in path.read_text().splitlines():
            row = json.loads(line)
            spec = row["rollout"]["spec"]
            scenario = scenarios[spec["metadata"]["name"]]
            scenario["kind"] = spec["metadata"]["kind"]
            scenario["platform"].append(int(row["rollout-goal-reached"]))
            scenario["passed"].append(judge_verdict(row))
            scenario["records"].append(int(records_match(spec, row["rollout"]["final_tool_state"])))

    return dict(scenarios)


def mean_and_error(values):
    """Return the mean of the values and its standard error."""
    return statistics.mean(values), statistics.stdev(values) / math.sqrt(len(values))


def scenario_means(scenarios, field, names):
    """Return the mean result of each named scenario over the times it was played."""
    return [statistics.mean(scenarios[name][field]) for name in names]


def main(models, output_path):
    """Print the table, the rates per kind, and the difference of each model from the first."""
    results = {name: load_model(paths) for name, paths in models.items()}
    names = sorted(set.intersection(*(set(scenarios) for scenarios in results.values())))
    first_name = next(iter(results))
    kinds = sorted({results[first_name][name]["kind"] for name in names})
    lines = [
        f"Scenarios that every model played: {len(names)}",
        "",
        "| Model | Conversations passed | Standard error | Platform's own number | Store records correct |",
        "|---|---|---|---|---|",
    ]

    for model, scenarios in results.items():
        passed, error = mean_and_error(scenario_means(scenarios, "passed", names))
        platform = statistics.mean(scenario_means(scenarios, "platform", names))
        records = statistics.mean(scenario_means(scenarios, "records", names))
        lines.append(f"| {model} | {passed:.1%} | {error:.1%} | {platform:.1%} | {records:.1%} |")

    lines += ["", "| Kind | " + " | ".join(results) + " |", "|---|" + "---|" * len(results)]

    for kind in kinds:
        kind_names = [name for name in names if results[first_name][name]["kind"] == kind]
        rates = [statistics.mean(scenario_means(scenarios, "passed", kind_names)) for scenarios in results.values()]
        lines.append(f"| {kind} ({len(kind_names)}) | " + " | ".join(f"{rate:.0%}" for rate in rates) + " |")

    lines += ["", f"Difference from {first_name} per scenario, with the 95% interval:"]

    for model, scenarios in list(results.items())[1:]:
        pairs = zip(scenario_means(scenarios, "passed", names), scenario_means(results[first_name], "passed", names))
        difference, error = mean_and_error([own - first for own, first in pairs])
        lines.append(f"- {model}: {difference:+.1%} ({difference - 1.96 * error:+.1%} to {difference + 1.96 * error:+.1%})")

    text = "\n".join(lines)
    print(text)

    if output_path:
        output_path.write_text(text + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("models", nargs="+", help="name=predictions.jsonl[,predictions.jsonl]")
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    named_paths = (entry.split("=", 1) for entry in arguments.models)
    main({name: [Path(path) for path in paths.split(",")] for name, paths in named_paths}, arguments.output)
